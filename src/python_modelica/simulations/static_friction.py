"""Tangential reactions for sticking contact, local to one dynamics evaluation."""

from math import hypot

import numpy as np

from .spatial import _basis, _skew


def _point_motion(pose, point):
    """Velocity Jacobian and acceleration at zero generalized acceleration."""
    arm = point - pose.position
    skew = _skew(arm)
    bias = pose.acceleration - skew @ pose.alpha - _skew(pose.omega) @ (skew @ pose.omega)
    return pose.linear - skew @ pose.angular, bias


def _reactions(mobility, demand, limits):
    """Solve for simultaneous reactions with one Coulomb disk per contact point."""
    # A flat patch has redundant sticking directions. Weight the minimum-norm
    # solution by normal load so lightly loaded corners carry less force.
    scale = np.sqrt(limits)
    weights = np.repeat(scale, 2)
    matrix = weights[:, None] * mobility * weights
    target = weights * demand
    force, _, _, singular = np.linalg.lstsq(matrix, target, rcond=1.e-9)
    if not singular[0]:
        # A prescribed motion cannot be changed by applying more force.
        # Oppose that slip at the limit and let the actuator take the reaction.
        speed = np.hypot(demand[::2], demand[1::2])
        return demand * np.repeat(np.divide(limits, speed, out=np.zeros_like(speed), where=speed > 0), 2)
    magnitude = np.hypot(force[::2], force[1::2])
    if np.any(magnitude > scale):
        # Saturation at one corner redistributes load to the other points.
        # Project the coupled least-work solution, never each axis separately.
        step = 1. / singular[0]
        for _ in range(40):
            trial = force + step * (target - matrix @ force)
            norm = np.hypot(trial[::2], trial[1::2])
            trial *= np.repeat(scale / np.maximum(scale, norm), 2)
            change = np.max(np.abs(trial - force))
            force = trial
            if change < 1.e-10:
                break
    return weights * force


class StaticFriction:
    """Collect low-speed contact points until all external loads are assembled."""

    def __init__(self, step, output=None, on_pair=None):
        self.step = step
        self.output = output
        self.on_pair = on_pair
        self.sliding = {}
        self.points = []
        self.rows = []
        self.targets = []
        self.limits = []

    def add(self, contact, pair, a, b, point, normal, fn, slip):
        tangent = _basis(normal)
        ja, ba = _point_motion(a, point)
        jb, bb = _point_motion(b, point)
        self.rows.append(tangent @ (ja - jb))
        # Cancel free tangential acceleration even at zero speed. Decay any
        # residual slip on the spatial time grid, independent of RK stage time.
        self.targets.append(tangent @ (bb - ba - slip / self.step))
        self.limits.append(contact.parameters.get("mu_static", .5) * fn)
        if self.output is not None:
            self.points.append((contact.name, pair, point, tangent))

    def solve(self, matrix, rhs):
        # Eliminate inertia, loop constraints and 1D interface unknowns in one
        # factorization. Contact reactions only act on the mechanical rows.
        rows = np.vstack(self.rows)
        n = rows.shape[1]
        loads = np.zeros((len(rhs), 1 + len(rows)))
        loads[:, 0] = rhs
        loads[:n, 1:] = rows.T
        response = np.linalg.solve(matrix, loads)
        free, influence = response[:, 0], response[:, 1:]
        demand = np.concatenate(self.targets) - rows @ free[:n]
        forces = _reactions(rows @ influence[:n], demand, self.limits)
        if self.output is not None:
            self._record(forces.reshape(-1, 2))
            # The fast side may reuse this solve for a later drive estimate.
            # Only the first solve belongs to the accepted spatial sample.
            self.output = None
        return free + influence @ forces

    def _record(self, forces):
        # The normal load and any sliding points have already been recorded.
        totals = {}
        for (name, (a, b, sign), point, tangent), force in zip(self.points, forces, strict=True):
            world = sign * (force @ tangent)
            if self.on_pair is not None:
                shapes = (a, b) if sign > 0 else (b, a)
                self.on_pair(name, point, world, *shapes)
            # The sensor keeps each individual point force for its moment.
            totals[name] = totals.get(name, 0.) + world
        for name, total in totals.items():
            self.output[name + "_ft"] = hypot(*(self.sliding[name] + total))
            for axis, value in zip("xyz", total, strict=True):
                self.output[name + "_f" + axis] += float(value)
