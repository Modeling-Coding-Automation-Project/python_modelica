"""Compliant contact forces between the shapes belonging to two rigid frames."""

from collections import defaultdict
from dataclasses import dataclass, field
from itertools import product
from math import e, exp, hypot, sqrt, tanh

import numpy as np

from ..blocks.multibody import RIGID_LINKS, SHAPES
from ..i18n import tr
from .acceleration import NUMBA_ENABLED, _kernel
from .contact_geometry import Shape, _cylinder_face, _length, contact_points
from .mesh_contact import Surface
from .spatial import _skew


@dataclass
class Contact:
    name: str
    parameters: dict
    # Geometry uses a canonical order. The sign maps its force back to terminal A.
    pairs: list[tuple[Shape, Shape, int]]

    stick_speed: float = field(init=False)
    stribeck: float = field(init=False)
    viscous: float = field(init=False)
    combined: bool = field(init=False)

    def __post_init__(self):
        p = self.parameters
        static = p.get("mu_static", .5)
        self.stick_speed = p.get("v_static", 0.) if static > 0 else 0.
        # A sliding peak can be specified independently of the sticking limit.
        self.stribeck = p.get("mu_stribeck", 0.)
        if self.stick_speed and not self.stribeck:
            self.stribeck = max(static - p["mu"], 0.)
        self.viscous = p.get("viscous", 0.)
        self.combined = bool(self.stick_speed or self.stribeck or self.viscous)


def contact_shapes(parts, *, beams=()):
    """Resolve the same geometry for the solver and the mechanism viewer.

    A rigid transform can carry a contact connection to another frame of
    the body. Never traverse a joint or move the shape to the attachment.
    A fixed frame without a body supplies its own local XY plane.
    """
    bodies = defaultdict(list)
    links = defaultdict(set)
    fixed = set()
    for part in parts:
        kind, pins = part["type"], part["pins"]
        if kind == "Body":
            node, p = pins["frame_a"], part["parameters"]
            geometry = SHAPES[p["shape"]]
            if geometry == "import":
                shape = Shape.imported(node, part["name"], part["mesh_points"])
            else:
                half = np.array([p["length" + axis] for axis in "XYZ"]) / 2
                shape = Shape(node, part["name"], geometry, half)
            bodies[node].append(shape)
        elif kind == "Fixed":
            fixed.add(pins["frame_b"])
        elif kind in RIGID_LINKS:
            a, b = pins["frame_a"], pins["frame_b"]
            links[a].add(b)
            links[b].add(a)

    # Either end can expose the entire flexible centerline to a ContactForce.
    # A nodal sphere follows its own frame, not the attachment's rigid motion.
    for beam in beams:
        half = np.full(3, beam.parameters["radius"], dtype=float)
        for pin, end in (("frame_a", beam.nodes[0]), ("frame_b", beam.nodes[-1])):
            if pin == "frame_b" and end == beam.nodes[0]:
                continue
            bodies[end].extend(Shape(node, name, "sphere", half, offset=np.zeros(3), beam_port=(beam.name, pin))
                               for node, name in zip(beam.nodes, beam.names, strict=True))

    result = {}
    remaining = set(bodies) | fixed | set(links)
    while remaining:
        component = set()
        pending = [remaining.pop()]
        while pending:
            node = pending.pop()
            component.add(node)
            pending.extend(links[node] & remaining)
            remaining.difference_update(links[node])
        solids = [shape for node in sorted(component)
                  for shape in bodies.get(node, ())]
        for node in component:
            if solids:
                result[node] = bodies.get(node, solids)
            elif component & fixed:
                result[node] = [Shape(node, None, "plane", np.zeros(3))]
    return result


def contact_pairs(parts, *, beams=()):
    blocks = [part for part in parts if part["type"] == "ContactForce"]
    if not blocks:
        return []
    shapes = contact_shapes(parts, beams=beams)
    imported = {p["name"]: p for p in parts if p["type"]
                == "Body" and p["parameters"].get("contactShape")}
    surfaces = {}

    def bind_surface(shape):
        if shape.body not in imported or shape.surface is not None:
            return
        body = imported[shape.body]
        data = body.get("contact_surface")
        if data is None:
            raise ValueError(tr("server.noContactSurface", name=shape.body))
        # Separate generated parameter classes may contain the same local
        # geometry. Its hierarchy is independent of the poses of the copies.
        road = body["parameters"]["contactShape"] == 1
        key = data["vertices"], data["indices"], road
        if key not in surfaces:
            surfaces[key] = Surface(data, road)
        shape.surface = surfaces[key]

    contacts = []
    for part in blocks:
        name, pins = part["name"], part["pins"]
        a, b = pins["frame_a"], pins["frame_b"]
        if a == b:
            raise ValueError(tr("server.contactFrames", name=name))
        pairs = []
        for first, second in product(shapes.get(a, ()), shapes.get(b, ())):
            if first.node == second.node or first.body == second.body:
                continue
            bind_surface(first)
            bind_surface(second)
            pairs.append((first, second, 1) if first.order <
                         second.order else (second, first, -1))
        if not pairs:
            raise ValueError(tr("server.contactGeometry", name=name))
        contacts.append(Contact(name, part["parameters"], pairs))
    return contacts


def _point_jacobian(pose, point):
    """Map generalized speeds to world velocity at the common contact point."""
    return pose.linear - _skew(point - pose.position) @ pose.angular


@_kernel
def _sliding_factor(v, fn, mu, regularization, stribeck, viscous):
    """Tangential resistance per unit slip speed, with no holding force at rest."""
    if v == 0.:
        return 0.
    # The Stribeck contribution peaks at v_brk = 10 v_Coul.
    u = v / regularization
    x = u / (10 * sqrt(2))
    dry = sqrt(2 * e) * stribeck * x * exp(-x * x) + mu * tanh(u)
    return dry * fn / v + viscous


def _point_force(contact, normal, gap, relative):
    """Return a pending slip vector if the tangential reaction needs a dynamics solve."""
    p = contact.parameters
    speed = relative @ normal
    fn = -p["k"] * gap + p["c"] * max(-speed, 0.)
    slip = relative - speed * normal
    if contact.combined:
        v = hypot(*slip)
        if contact.stick_speed and v <= contact.stick_speed:
            return fn, np.zeros(3), fn * normal, slip
        tangential = - \
            _sliding_factor(v, fn, p["mu"], p["v_small"],
                            contact.stribeck, contact.viscous) * slip
    else:
        tangential = -(p["mu"] * fn / hypot(*slip, p["v_small"])) * slip
    return fn, tangential, fn * normal + tangential, None


@_kernel
def _cylinder_contact(half, pa, qa, la, wa, box, pb, qb, lb, wb,
                      velocities, rhs, k, c, mu, regularization, stribeck, viscous):
    """Resolve the eight rim points on one box face, or defer to convex contact."""
    face = _cylinder_face(half, pa, qa, box, pb, qb)
    if face is None:
        return None
    points, surface, normal = face
    minimum, load = np.inf, 0.
    friction, resultant = np.zeros(3), np.zeros(3)
    for point in points:
        gap = (point - surface) @ normal
        minimum = min(minimum, gap)
        if gap >= 0:
            continue
        common = point - .5 * gap * normal
        ja = la - _skew(common - pa) @ wa
        jb = lb - _skew(common - pb) @ wb
        relative = (ja - jb) @ velocities
        speed = relative @ normal
        fn = -k * gap + c * max(-speed, 0.)
        slip = relative - speed * normal
        if stribeck or viscous:
            v = _length(slip[0], slip[1], slip[2], 0.)
            tangent = -_sliding_factor(v, fn, mu,
                                       regularization, stribeck, viscous) * slip
        else:
            tangent = - \
                (mu * fn / _length(slip[0], slip[1],
                 slip[2], regularization)) * slip
        force = fn * normal + tangent
        if rhs.size:
            rhs += ja.T @ force - jb.T @ force
        load += fn
        friction += tangent
        resultant += force
    return minimum, load, friction, resultant


def pack_contacts(contacts, cpp):
    """Bind fixed geometry and coefficients to this simulator's C++ kernel."""
    indices, blocks, columns = {}, [], []

    def shape(item, partner):
        surface = item.surface
        native = None
        if surface is not None and ((surface.road and partner.kind == "sphere") or surface.uses_disk(partner)):
            native = surface.native
        # Never substitute a convex hull for an explicitly triangulated surface.
        points = item.points if surface is None and item.points is not None else ()
        return indices.setdefault(item.node, len(indices)), item.kind, item.half, item.center, native, points

    for contact in contacts:
        p = contact.parameters
        parameters = (p["k"], p["c"], p["mu"], p["v_small"], contact.stick_speed,
                      contact.stribeck, contact.viscous, p.get("mu_static", .5))
        pairs = [(shape(a, b), shape(b, a), sign)
                 for a, b, sign in contact.pairs]
        blocks.append((parameters, pairs))
        columns.append(tuple(contact.name + "_" +
                       key for key in ("gap", "fn", "ft", "fx", "fy", "fz")))
    evaluate = cpp.prepare_contacts(blocks)
    return (tuple(indices), columns, evaluate) if evaluate is not None else None


def evaluate_contacts(contacts, poses, velocities, rhs, output=None, *, cpp=None, on_force=None, on_pair=None,
                      sticking=None):
    """Apply opposite world forces at each contact and report the resultant on A."""
    batch = getattr(cpp, "contact_batch", None)
    # Sensors need individual application points to translate each moment to
    # their own connector. Preserve that path even when there is no RHS.
    if on_force is not None:
        def on_pair(name, point, force, a, b):
            on_force(name, point, force)
    native = getattr(sticking, "native", None)
    if batch is None or (sticking is not None and native is None):
        return _evaluate_contacts(contacts, poses, velocities, rhs, output, cpp, on_pair, sticking)

    nodes, columns, evaluate = batch
    frames = []
    for node in nodes:
        p = poses[node]
        frame = p.position, p.quaternion, p.linear, p.angular
        if sticking is not None:
            frame += p.omega, p.acceleration, p.alpha
        frames.append(frame)

    def fallback(i):
        # Called before the next block so that neither projected forces nor
        # observations change order on a Python-only surface.
        row = {} if output is not None else None
        _evaluate_contacts(
            (contacts[i],), poses, velocities, rhs, row, cpp, on_pair, sticking)
        if row is not None:
            return tuple(row[key] for key in columns[i])

    def report(i, j, point, force):
        first, second, sign = contacts[i].pairs[j]
        shapes = (first, second) if sign > 0 else (second, first)
        on_pair(contacts[i].name, np.asarray(
            point), np.asarray(force), *shapes)

    rows = evaluate(frames, velocities, rhs, output is not None, fallback,
                    report if on_pair is not None else None, native)
    if output is not None:
        for contact, keys, row in zip(contacts, columns, rows, strict=True):
            if len(row) > len(keys):
                sticking.sliding[contact.name] = np.asarray(row[-1])
                row = row[:-1]
            output.update(zip(keys, row, strict=True))


def _evaluate_contacts(contacts, poses, velocities, rhs, output, cpp, on_pair, sticking):
    for contact in contacts:
        threshold = contact.stick_speed
        min_gap, normal_load = np.inf, 0.
        friction, resultant = np.zeros(3), np.zeros(3)
        for first, second, sign in contact.pairs:
            a, b = poses[first.node], poses[second.node]
            if NUMBA_ENABLED and not threshold and on_pair is None and first.kind == "cylinder" and second.kind == "box":
                # Keep one compiled signature for integer and real JSON values,
                # and pass an empty RHS for observation-only calls.
                p = contact.parameters
                patch = _cylinder_contact(
                    first.half, a.position, a.quaternion, a.linear, a.angular,
                    second.half, b.position, b.quaternion, b.linear, b.angular,
                    velocities, velocities[:0] if rhs is None else rhs,
                    float(p["k"]), float(p["c"]), float(
                        p["mu"]), float(p["v_small"]),
                    float(contact.stribeck), float(contact.viscous))
                if patch is not None:
                    gap, load, tangent, force = patch
                    min_gap = min(min_gap, gap)
                    if output is not None:
                        normal_load += load
                        friction += sign * tangent
                        resultant += sign * force
                    continue
            points = contact_points(first, a, second, b, contact.name, forces_only=output is None,
                                    solve=getattr(cpp, "ellipsoid", np.linalg.solve))
            for point, normal, gap in points:
                min_gap = min(min_gap, gap)
                if gap >= 0:
                    continue
                if cpp is None:
                    ja, jb = _point_jacobian(
                        a, point), _point_jacobian(b, point)
                    relative = (ja - jb) @ velocities
                else:
                    ja, jb, relative = cpp.contact_speed(
                        a.linear, a.angular, _skew(point - a.position),
                        b.linear, b.angular, _skew(point - b.position), velocities)
                fn, tangent, force, slip = _point_force(
                    contact, normal, gap, relative)
                if slip is not None and fn > 0 and sticking is not None:
                    sticking.add(contact, (first, second, sign),
                                 a, b, point, normal, fn, slip)
                if on_pair is not None:
                    shapes = (first, second) if sign > 0 else (second, first)
                    on_pair(contact.name, point, sign * force, *shapes)
                if rhs is not None:
                    # Each transpose maps F to both translation and r × F.
                    # Apply before summing so different lever arms are retained.
                    if cpp is None:
                        rhs += ja.T @ force - jb.T @ force
                    else:
                        rhs[:] = cpp.contact_force(rhs, ja, jb, force)
                if output is not None:
                    normal_load += fn
                    friction += sign * tangent
                    resultant += sign * force
        if output is not None:
            if threshold and sticking is not None:
                sticking.sliding[contact.name] = friction
            prefix = contact.name + "_"
            output[prefix + "gap"] = float(min_gap)
            output[prefix + "fn"] = float(normal_load)
            output[prefix + "ft"] = hypot(*friction)
            for axis, value in zip("xyz", resultant):
                output[prefix + "f" + axis] = float(value)


def step_limit(contacts, poses, velocities, h):
    """Limit adaptive trials that could cross a finite body in one step."""
    for contact in contacts:
        for first, second, _ in contact.pairs:
            a, b = poses[first.node], poses[second.node]
            spin = max(hypot(*a.omega), hypot(*b.omega))
            if spin * h > .25:
                h = .25 / spin
            if second.kind == "plane":
                continue
            speed = (hypot(*((a.linear - b.linear) @ velocities))
                     + hypot(*a.omega) *
                     (hypot(*first.center) + hypot(*first.half))
                     + hypot(*b.omega) * (hypot(*second.center) + hypot(*second.half)))
            # A flat import's artificial convex skin has no role in a surface
            # contact. Limit the step by the size of the moving solid instead.
            solids = [min(s.half)
                      for s in (first, second) if s.surface is None]
            margin = min(solids or [min(first.half), min(second.half)]) / 2
            if speed * h > margin:
                points = contact_points(first, a, second, b, contact.name)
                gap = min(gap for _, _, gap in points)
                h = min(h, (max(0., gap) + margin) / speed)
    return h
