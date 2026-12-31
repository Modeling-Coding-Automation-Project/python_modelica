"""Lumped section inertia and frame coupling for geometrically exact beams."""

import numpy as np

from ..blocks.multibody import BODY_UNITS, VARIABLES, beam_node_names
from .beam_element import BeamElement
from .joints import _rotation_vector
from .spatial import _axis_angle, _conjugate, _product, _rotation


def _exp(vector):
    angle = np.linalg.norm(vector)
    return _axis_angle(vector / angle, angle) if angle else np.array([1., 0., 0., 0.])


def _section(name, node, mass, radius):
    # Circular cross section. Bending and torsional stiffnesses are independent
    # inputs so a stranded cable need not behave like a homogeneous cylinder.
    inertia = mass * radius**2 / 4
    params = dict(m=mass, r_CM_x=0., r_CM_y=0., r_CM_z=0., I_11=inertia, I_22=inertia,
                  I_33=2*inertia, I_21=0., I_31=0., I_32=0.)
    return dict(name=name, type="Body", pins={"frame_a": node}, parameters=params,
                initial=dict.fromkeys(BODY_UNITS, 0.) | {"qw": 1.}, section=True)


def expand_beams(parts):
    """Share section masses between symbolic generation and runtime assembly."""
    # Internal nodes are distinct from every user wire, including open ports.
    rods = [p for p in parts if p["type"] == "FlexibleBeam"]
    if not rods:
        return parts, []
    start = max(node for part in parts for node in part["pins"].values()) + 1
    # Real bodies take precedence when initializing the pose of a shared frame.
    rigid = [p for p in parts if p["type"] != "FlexibleBeam"]
    beams = []
    for part in rods:
        beam = FlexibleBeam(part, start)
        rigid.extend(beam.bodies)
        beams.append(beam)
        start += len(beam.nodes) - 2
    return rigid, beams


class FlexibleBeam:
    def __init__(self, part, start):
        self.name = part["name"]
        self.parameters = p = part["parameters"]
        self.material = BeamElement(p)
        count = int(p["elements"])
        self.nodes = (part["pins"]["frame_a"], *range(start, start + count - 1), part["pins"]["frame_b"])
        self.names = beam_node_names(self.name, count)
        mass = p["massPerLength"] * self.material.h
        self.bodies = [_section(name, node, mass/2 if i in (0, count) else mass, p["radius"])
                       for i, (name, node) in enumerate(zip(self.names, self.nodes, strict=True))]

    def rest_curve(self, pose, reverse=False):
        h = self.material.h * (-1 if reverse else 1)
        return self._curve(pose, h, h * self.material.natural, 0, len(self.nodes) - 1)

    def initial_curve(self, a, b):
        """Distribute the prescribed end rotation over the initially bent span."""
        start = int(self.parameters.get("initialStraightA", 0))
        end = len(self.nodes) - 1 - int(self.parameters.get("initialStraightB", 0))
        if start == 0 and end == len(self.nodes) - 1:
            return self.rest_curve(a)
        relative = _product(_conjugate(a.quaternion), b.quaternion)
        turn = _rotation_vector(relative)
        # At a half turn either sense is equally short. Bend toward the other
        # attachment, independent of quaternion sign or angle roundoff.
        if abs(relative[0]) < 1e-9:
            offset = _rotation(a.quaternion).T @ (b.position - a.position)
            if np.cross(turn, [0., 0., 1.]) @ offset < 0:
                turn = -turn
        curve = self._curve(a, self.material.h, turn / (end - start), start, end)
        # Fit a uniform initial stretch before distributing any residual offset.
        # This lets both legs carry tension even when they point in opposite directions.
        span = np.linalg.norm(curve[-1][0] - a.position)
        distance = np.linalg.norm(b.position - a.position)
        if span > 0 and distance > 0:
            scale = distance / span
            curve = [(a.position + scale * (p - a.position), q) for p, q in curve]
        return curve

    def _curve(self, pose, h, increment, start, end):
        """Integrate the same midpoint directors used by the strain operator."""
        half = _exp(.5 * increment)
        position, q = pose.position.copy(), pose.quaternion.copy()
        points = [(position, q)]
        for i in range(len(self.nodes) - 1):
            mid = q
            if start <= i < end:
                mid = _product(q, half)
                q = _product(mid, half)
            position = position + h * _rotation(mid)[:, 2]
            points.append((position, q))
        return points

    def evaluate(self, poses, u):
        frames = [poses[node] for node in self.nodes]
        positions = np.array([frame.position for frame in frames])
        force, torque, energy = self.material.evaluate(
            positions, np.array([frame.quaternion for frame in frames]),
            np.array([frame.linear @ u for frame in frames]), np.array([frame.omega for frame in frames]))
        return force, torque, energy, positions

    def apply(self, poses, u, rhs):
        forces, torques, _, _ = self.evaluate(poses, u)
        for node, force, torque in zip(self.nodes, forces, torques, strict=True):
            frame = poses[node]
            rhs += frame.linear.T @ force + frame.angular.T @ torque

    def observe(self, poses, u, record, names_only):
        fields = VARIABLES["FlexibleBeam"]
        if names_only:
            record(self.name, fields, (0.,) * len(fields))
            return
        forces, torques, energy, positions = self.evaluate(poses, u)
        length = np.linalg.norm(np.diff(positions, axis=0), axis=1).sum()
        record(self.name, fields, (length, energy, *forces[0], *torques[0]))


def _place_tree(system, root, end, reference, target):
    """Move a free attachment tree as a whole, preserving its joint coordinates."""
    state = system.state
    q, v = state.bases[root]
    base = state.y[q]
    u = state.y[state.split:]
    position, orientation = target
    change = _product(orientation, _conjugate(end.quaternion))
    rotation = _rotation(change)
    offset = rotation @ (base[:3] - end.position)
    base[:3] = position + offset
    base[3:] = _product(change, base[3:])
    if not u[v].any():
        # Transport the base twist so a moving support starts the undeformed
        # beam in rigid motion, even across an offset at the other end.
        spin = reference.omega - rotation @ end.omega
        velocity = reference.linear @ u + np.cross(reference.omega, position - reference.position)
        u[v] = np.r_[velocity - rotation @ (end.linear @ u) + np.cross(spin, offset), spin]


def initialize_beams(system):
    """Propagate rest poses along chains, then interpolate any prescribed end mismatch."""
    state = system.state
    u = state.y[state.split:]
    roots = {node: node for node in system.roots}
    for joint in system.order:
        roots[joint.child] = roots[joint.parent]
    # Fixed supports and explicitly positioned floating bodies define the
    # initial boundary conditions. A default body at the tip follows the beam.
    placed = set(system.roots) - state.bases.keys()
    for root, (q, _) in state.bases.items():
        pose = state.y[q]
        # Both signs of the unit quaternion represent the default orientation.
        if pose[:3].any() or pose[4:].any():
            placed.add(root)
    pending = list(system.beams)
    while pending:
        beam = next((b for b in pending if roots[b.nodes[0]] in placed or roots[b.nodes[-1]] in placed), None)
        if beam is None:
            # A floating chain starts at its upstream frame, independent of
            # block ordering. A closed chain has no preferred starting frame.
            tips = {roots[b.nodes[-1]] for b in pending}
            beam = next((b for b in pending if roots[b.nodes[0]] not in tips), pending[0])
            placed.add(roots[beam.nodes[0]])
        pending.remove(beam)
        a, b = beam.nodes[0], beam.nodes[-1]
        poses = system.motions(state.y)
        if roots[a] not in placed or roots[b] not in placed:
            reverse = roots[b] in placed
            free, known = (a, b) if reverse else (b, a)
            target = beam.rest_curve(poses[known], reverse)[-1]
            _place_tree(system, roots[free], poses[free], poses[known], target)
            placed.add(roots[free])

    poses = system.motions(state.y)
    for beam in system.beams:
        a, b = poses[beam.nodes[0]], poses[beam.nodes[-1]]
        curve = beam.initial_curve(a, b)
        delta = b.position - curve[-1][0]
        twist = _rotation_vector(_product(b.quaternion, _conjugate(curve[-1][1])))
        for i, node in enumerate(beam.nodes[1:-1], 1):
            fraction = i / (len(beam.nodes) - 1)
            q, v = state.bases[node]
            position = curve[i][0] + fraction * delta
            state.y[q] = np.r_[position, _product(_exp(fraction * twist), curve[i][1])]
            va = a.linear @ u + np.cross(a.omega, position - a.position)
            vb = b.linear @ u + np.cross(b.omega, position - b.position)
            u[v] = (1 - fraction)*np.r_[va, a.omega] + fraction*np.r_[vb, b.omega]
    state.normalize(state.y)
