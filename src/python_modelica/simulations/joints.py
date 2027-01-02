"""Generalized coordinates for the spanning forest and observation of cut joints."""

from math import atan2, hypot, tau

import numpy as np

from ..blocks.gas import FRAME_INPUTS
from ..blocks.multibody import JOINT_COEFFICIENTS, QUATERNION
from .spatial import _axis_angle, _basis, _conjugate, _rotation, _unit

# Coordinates and speeds are stored separately. The joint's positive sense
# always goes from frame_a to frame_b, even when traversing an edge in reverse.
ANGULAR = ("wx", "wy", "wz")
FIELDS = {
    "Prismatic": (("s",), ("v",)),
    "Revolute": (("phi",), ("w",)),
    "Cylindrical": (("s", "phi"), ("v", "w")),
    "Universal": (("phi1", "phi2"), ("w1", "w2")),
    "Planar": (("s1", "s2", "phi"), ("v1", "v2", "w")),
    "Spherical": (QUATERNION, ANGULAR),
    "FixedTranslation": ((), ()),
    **dict.fromkeys(FRAME_INPUTS, ((), ())),
    "FixedRotation": ((), ()),
}


def _signed_angle(axis, source, target):
    return atan2(axis @ np.cross(source, target),
                 source @ target - (source @ axis) * (target @ axis))


def _rotation_vector(q):
    """Shortest rotation from identity, in frame_a, for an isotropic spring."""
    vector = q[1:]
    length = hypot(*vector)
    if not length:
        return np.zeros(3)
    # q and -q represent the same pose. Break the tie at exactly half a turn.
    if q[0] < 0 or (q[0] == 0 and vector[np.argmax(abs(vector))] < 0):
        vector = -vector
    return vector * (2 * atan2(length, abs(q[0])) / length)


class Joint:
    def __init__(self, part):
        self.name, self.kind = part["name"], part["type"]
        if self.kind in FRAME_INPUTS:
            # Gas momentum changes apply an external force at rigid frame B.
            self.kind = "FixedTranslation"
        self.interface = part.get("interface")
        self.a, self.b = part["pins"]["frame_a"], part["pins"]["frame_b"]
        self.qkeys, self.ukeys = FIELDS[self.kind]
        self.initial = part["initial"]
        p = part["parameters"]
        suffixes = JOINT_COEFFICIENTS.get(self.kind, ())
        self.stiffness = np.array([p["k" + suffix] for suffix in suffixes])
        self.damping = np.array([p["d" + suffix] for suffix in suffixes])
        self.has_spring_damper = self.stiffness.any() or self.damping.any()
        self.offset = np.array([p.get("offset_" + a, 0.)
                               for a in "xyz"], dtype=float)
        self.slides = self.axes = np.empty((0, 3))
        if self.kind in ("FixedTranslation", "Spherical"):
            return
        self.n = _unit(np.array([p["n" + a] for a in "xyz"]), self.name)
        self.basis = _basis(self.n)
        if self.interface == "PropellerForce":
            # Convert joint speed (rad/s) to revolutions per second in both laws.
            self.diameter = p["D"]
            scale = p["rho"] * self.diameter**4 / tau**2
            self.thrust_gain = p["CT"] * scale
            self.drag_gain = p["CQ"] * scale * self.diameter
        if self.kind == "FixedRotation":
            self.fixed = _axis_angle(self.n, p["angle"])
            return
        if self.kind in ("Prismatic", "Cylindrical"):
            self.slides = self.n[None, :]
        if self.kind == "Planar":
            self.slides = self.basis
        if self.kind == "Universal":
            other = _unit(np.array([p["n2" + a] for a in "xyz"]), self.name)
            self.axes = np.array([self.n, other])
        elif self.kind != "Prismatic":
            self.axes = self.n[None, :]

    def follow(self, parent, q, u):
        sign = -1 if self.reverse else 1
        motion = parent
        count = len(self.slides)
        if not self.reverse:
            motion = self._translate(motion, q, u, count, sign)
        if self.kind == "Spherical":
            rotation = _unit(q[self.coordinates], self.name)
            # u is the angular velocity of B relative to A expressed in A.
            axes = -_rotation(rotation) if self.reverse else np.eye(3)
            delta = _conjugate(rotation) if self.reverse else rotation
            motion = motion.rotate(delta, self.speeds, axes, u[self.speeds])
        elif self.kind == "FixedRotation":
            motion = motion.rotate(_conjugate(
                self.fixed) if self.reverse else self.fixed)
        else:
            for i in (reversed(range(len(self.axes))) if self.reverse else range(len(self.axes))):
                axis = self.axes[i]
                angle = sign * q[self.coordinates.start + count + i]
                j = self.speeds.start + count + i
                motion = motion.rotate(_axis_angle(axis, angle), slice(j, j + 1),
                                       sign * axis[None, :], u[j:j + 1])
        if self.reverse:
            motion = self._translate(motion, q, u, count, sign)
        return motion

    def _translate(self, motion, q, u, count, sign):
        if count:
            j, k = self.coordinates.start, self.speeds.start
            offset = self.offset + q[j:j + count] @ self.slides
            return motion.translate(sign * offset, slice(k, k + count), sign * self.slides, u[k:k + count])
        if self.offset.any():
            return motion.translate(sign * self.offset)
        return motion

    def effort(self, q, speed):
        """Force or torque along each free axis, conjugate to the joint speed."""
        displacement = _rotation_vector(q) if self.kind == "Spherical" else q
        return -self.stiffness * displacement - self.damping * speed

    def propeller_load(self, speed):
        """Thrust along the joint axis and the magnitude of aerodynamic drag torque."""
        squared = speed * speed
        return self.thrust_gain * squared, self.drag_gain * squared

    def cut_motion(self, relative, dt):
        """Recover coordinates and the Jacobian mapping tree speeds to cut speeds."""
        if self.kind == "Spherical":
            sign = -1 if self.previous @ relative.quaternion < 0 else 1
            return sign * relative.quaternion, relative.angular
        rotation = _rotation(relative.quaternion)
        q = list(self.slides @ (relative.displacement - self.offset))
        jac = self.slides @ relative.linear
        if self.kind == "Universal":
            a, b = self.axes
            q.extend((_signed_angle(a, b, rotation @ b), -
                     _signed_angle(b, a, rotation.T @ a)))
            jac = np.linalg.lstsq(np.column_stack(
                (a, rotation @ b)), relative.angular, rcond=None)[0]
        elif len(self.axes):
            x, y = self.basis
            q.append(atan2(y @ rotation @ x, x @ rotation @ x))
            jac = np.vstack((jac, self.n @ relative.angular))
        # Predict the turn count from the last accepted state. Trial stages
        # must not change the winding stored in a torsional spring.
        previous = self.previous + dt * self.velocity if dt else self.previous
        for i in range(len(self.slides), len(q)):
            q[i] += tau * round((previous[i] - q[i]) / tau)
        return np.array(q), jac
