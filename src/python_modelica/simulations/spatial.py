"""World-resolved frame kinematics. Quaternions rotate local to world, scalar first."""

from dataclasses import dataclass
from math import cos, hypot, isfinite, sin
import os

import numpy as np

from ..i18n import tr


# Keep the default simulator and viewer independent of the optional JIT.
NUMBA_ENABLED = os.environ.get("PYTHON_MODELICA_NUMBA") == "1"
if NUMBA_ENABLED:
    try:
        from numba import njit
    except ImportError as error:
        raise ValueError(tr("server.numbaMissing")) from error

    _kernel = njit(cache=True)
else:
    def _kernel(function):
        return function


def _unit(vector, name):
    length = hypot(*vector)
    if not length or not isfinite(length):
        raise ValueError(tr("server.multibodyDirection", name=name))
    return vector / length


@_kernel
def _skew(v):
    """Matrix form of v × u, also acting on all columns of a Jacobian."""
    x, y, z = v
    return np.array(((0., -z, y), (z, 0., -x), (-y, x, 0.)))


@_kernel
def _product(a, b):
    w, x, y, z = a
    s, i, j, k = b
    return np.array([w*s - x*i - y*j - z*k, w*i + x*s + y*k - z*j,
                     w*j - x*k + y*s + z*i, w*k + x*j - y*i + z*s])


@_kernel
def _rotation(q):
    w, x, y, z = q
    return np.array((
        (1 - 2*(y*y + z*z), 2*(x*y - w*z), 2*(x*z + w*y)),
        (2*(x*y + w*z), 1 - 2*(x*x + z*z), 2*(y*z - w*x)),
        (2*(x*z - w*y), 2*(y*z + w*x), 1 - 2*(x*x + y*y)),
    ))


@_kernel
def _conjugate(q):
    return q * np.array([1., -1., -1., -1.])


@_kernel
def _axis_angle(axis, angle):
    delta = np.empty(4)
    delta[0] = cos(angle / 2)
    delta[1:] = sin(angle / 2) * axis
    return delta


def _basis(n):
    """Stable pair of in-plane directions, X then Y when n is +Z."""
    e = np.eye(3)[np.argmin(np.abs(n))]
    u = e - n * (n @ e)
    u /= np.linalg.norm(u)
    return np.array([u, np.cross(n, u)])


@_kernel
def _translate(position, quaternion, linear, angular, omega, acceleration, alpha,
               offset, indices, axes, speeds):
    rotation = _rotation(quaternion)
    displacement = rotation @ offset
    spin = _skew(omega)
    arm = _skew(displacement)
    translated = linear - arm @ angular
    bias = acceleration - arm @ alpha + spin @ (spin @ displacement)
    if indices is not None:
        directions = rotation @ axes.T
        translated[:, indices] += directions
        bias += 2 * spin @ (directions @ speeds)
    return position + displacement, translated, bias


@_kernel
def _body_frame(quaternion, linear, angular, omega, acceleration, alpha, gravity):
    local = _rotation(quaternion).T
    jac = np.concatenate((local @ linear, local @ angular))
    bias = np.concatenate((local @ acceleration, local @ alpha))
    return jac, bias, local @ np.ascontiguousarray(omega), local @ gravity


@_kernel
def _project_inertia(matrix, rhs, inertia, jac, bias, load):
    matrix += jac.T @ inertia @ jac
    rhs += jac.T @ (load - inertia @ bias)


def generated_load(force):
    """Cache a generated Newton-Euler load independently of the model loader."""
    if NUMBA_ENABLED:
        # run_path has no importable module when Numba restores the cache.
        # These pure generated functions only use NumPy from this namespace.
        force.__module__ = __name__
        return _kernel(force)
    return force


@dataclass
class Motion:
    position: np.ndarray
    quaternion: np.ndarray
    linear: np.ndarray       # Origin velocity Jacobian
    angular: np.ndarray      # Angular velocity Jacobian
    omega: np.ndarray
    acceleration: np.ndarray  # Origin acceleration at zero generalized acceleration
    alpha: np.ndarray         # Angular acceleration at zero generalized acceleration

    def translate(self, offset, indices=None, axes=None, speeds=None):
        """Translate in this frame, optionally along moving prismatic axes."""
        position, linear, bias = _translate(
            self.position, self.quaternion, self.linear, self.angular, self.omega,
            self.acceleration, self.alpha, offset, indices, axes, speeds,
        )
        return Motion(position, self.quaternion, linear,
                      self.angular, self.omega, bias, self.alpha)

    def rotate(self, delta, indices=None, axes=None, speeds=None):
        """Axes and relative angular velocity are resolved in the preceding frame."""
        angular, omega, alpha = self.angular, self.omega, self.alpha
        if indices is not None:
            directions = _rotation(self.quaternion) @ axes.T
            angular = angular.copy()
            angular[:, indices] += directions
            relative = directions @ speeds
            alpha = alpha + _skew(omega) @ relative
            omega = omega + relative
        return Motion(self.position, _product(self.quaternion, delta), self.linear,
                      angular, omega, self.acceleration, alpha)

    def add_inertia(self, matrix, rhs, bodies, gravity):
        # Transform the velocity Jacobian and bias to the local frame of the
        # Newton-Euler equations. The accelerations are inertial derivatives.
        jac, bias, w, g = _body_frame(self.quaternion, self.linear, self.angular, self.omega,
                                     self.acceleration, self.alpha, gravity)
        for inertia, force in bodies:
            load = force(w[0], w[1], w[2], g[0], g[1], g[2])
            _project_inertia(matrix, rhs, inertia, jac, bias, np.asarray(load))


@_kernel
def _relative(pos_a, q_a, linear_a, angular_a, omega_a, acc_a, alpha_a,
              pos_b, q_b, linear_b, angular_b, omega_b, acc_b, alpha_b, u):
    local = _rotation(q_a).T
    r = pos_b - pos_a
    dq = _product(_conjugate(q_a), q_b)
    spin = _skew(omega_a)
    velocity = linear_b - linear_a
    linear = local @ (velocity + _skew(r) @ angular_a)
    angular = local @ (angular_b - angular_a)
    acceleration = local @ (acc_b - acc_a - 2 * spin @ (velocity @ u)
                            + (spin @ spin - _skew(alpha_a)) @ r)
    alpha = local @ (alpha_b - alpha_a - spin @ (omega_b - omega_a))
    return local @ r, dq, linear, angular, acceleration, alpha


@_kernel
def _coordinates(displacement, quaternion, linear, angular, acceleration, alpha, u):
    rotation = _rotation(quaternion)
    spin = _skew(angular @ u)
    # Differentiate each column of R via dR/dt = skew(omega) R.
    orient = np.empty((3, 3, len(u)))
    for i in range(3):
        orient[:, i, :] = -_skew(rotation[:, i]) @ angular
    second = (_skew(alpha) + spin @ spin) @ rotation
    return (np.concatenate((displacement, rotation.ravel())),
            np.vstack((linear, orient.reshape(9, len(u)))),
            np.concatenate((acceleration, second.ravel())))


@dataclass
class Relative:
    """B relative to A, expressed in A. Biases hold all generalized speeds constant."""
    displacement: np.ndarray
    quaternion: np.ndarray
    linear: np.ndarray
    angular: np.ndarray
    acceleration: np.ndarray
    alpha: np.ndarray

    @classmethod
    def between(cls, a, b, u):
        return cls(*_relative(a.position, a.quaternion, a.linear, a.angular, a.omega, a.acceleration, a.alpha,
                              b.position, b.quaternion, b.linear, b.angular, b.omega, b.acceleration, b.alpha, u))

    def coordinates(self, u):
        """Relative translation and rotation entries, their Jacobian and bias."""
        return _coordinates(self.displacement, self.quaternion, self.linear, self.angular,
                            self.acceleration, self.alpha, u)
