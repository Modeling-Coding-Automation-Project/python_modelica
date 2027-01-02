"""Two-node Cosserat elements, integrated once at each geodesic midpoint."""

import numpy as np


def _midpoints(quaternions):
    """Midpoint directors and principal log of the relative rotations, in batches."""
    q = quaternions / np.linalg.norm(quaternions, axis=1, keepdims=True)
    a, b = q[:-1], q[1:]
    # conj(a) * b = (cos(theta/2), axis * sin(theta/2)). Pick the same
    # representative under q -> -q, including a deterministic tie at pi.
    c = np.einsum("ij,ij->i", a, b)[:, None]
    v = a[:, :1] * b[:, 1:] - b[:, :1] * \
        a[:, 1:] - np.cross(a[:, 1:], b[:, 1:])
    sign = np.where(c < 0, -1., 1.)
    for i in np.flatnonzero(c == 0):
        sign[i] = np.sign(v[i, np.argmax(abs(v[i]))])
    v *= sign
    c = abs(c)
    s = np.linalg.norm(v, axis=1, keepdims=True)
    half_angle = np.arctan2(s, c)
    axis = v / np.where(s == 0, 1., s)
    stretch = np.divide(half_angle, s, out=np.ones_like(s), where=s != 0)
    # The spin of the normalized quaternion sum differs from the mean
    # end spin by -shift x (omega_b - omega_a), shift = axis * tan(theta/4)/2.
    shift = v / (2 * (1 + c))

    # The normalized quaternion sum is exactly halfway along the shortest arc.
    w, x, y, z = ((a + sign * b) / np.sqrt(2 * (1 + c))).T
    frames = np.array((
        (1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)),
        (2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)),
        (2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)),
    )).transpose(2, 0, 1)
    return frames, 2 * half_angle * axis, axis, stretch, shift


def _dlog(vector, axis, stretch):
    # In midpoint coordinates the inverse SO(3) Jacobian is symmetric.
    # It scales vectors normal to the axis by (theta/2) / sin(theta/2).
    axial = axis * np.einsum("ij,ij->i", axis, vector)[:, None]
    return vector + (stretch - 1) * (vector - axial)


class BeamElement:
    """Material law and restoring wrenches for one uniformly subdivided rod."""

    def __init__(self, parameters):
        p = parameters
        self.h = p["length"] / p["elements"]
        self.linear = np.array([p["GA1"], p["GA2"], p["EA"]])
        self.angular = np.array([p["EI1"], p["EI2"], p["GJ"]])
        self.natural = np.array([p["kappa1"], p["kappa2"], p["kappa3"]])
        self.damping = p["damping"]
        self.tension_only = bool(p["tensionOnly"])

    def evaluate(self, positions, quaternions, velocities, omegas):
        """Return nodal world forces, nodal world torques and stored elastic energy."""
        frames, log, axis, stretch, shift = _midpoints(quaternions)

        def local(vectors):
            return np.einsum("eji,ej->ei", frames, vectors)

        def world(vectors):
            return np.einsum("eij,ej->ei", frames, vectors)

        chord = local(positions[1:] - positions[:-1])
        strain = chord / self.h
        strain[:, 2] -= 1.
        curvature = log / self.h - self.natural
        if self.tension_only:
            slack = strain[:, 2] < 0
            strain[slack, 2] = 0.
        force = self.linear * strain
        moment = self.angular * curvature
        energy = .5 * self.h * (np.sum(strain * force) +
                                np.sum(curvature * moment))

        if self.damping:
            # Differentiate the midpoint frame, including its motion relative
            # to the mean angular velocity for a finitely bent element.
            jump = local(omegas[1:] - omegas[:-1])
            spin = .5 * local(omegas[1:] + omegas[:-1]) - np.cross(shift, jump)
            speed = local(velocities[1:] -
                          velocities[:-1]) - np.cross(spin, chord)
            force += self.linear * (self.damping / self.h) * speed
            moment += self.angular * \
                (self.damping / self.h) * _dlog(jump, axis, stretch)
            if self.tension_only:
                force[:, 2] = np.where(slack, 0., np.maximum(force[:, 2], 0.))

        # Virtual work applies the transpose of the two rate maps above.
        # The end torques sum to chord x force, balancing the force pair.
        couple = np.cross(chord, force)
        transfer = _dlog(moment, axis, stretch) - np.cross(shift, couple)
        n, half, m = world(force), .5 * world(couple), world(transfer)
        forces = np.zeros_like(positions, dtype=float)
        torques = np.zeros_like(forces)
        forces[:-1] += n
        forces[1:] -= n
        torques[:-1] += half + m
        torques[1:] += half - m
        return forces, torques, float(energy)
