"""Structural dependencies of the spatial and coupled Radau right-hand sides."""

from itertools import pairwise

import numpy as np

from .spatial import _rotation
from .svd_structure import blocks, paths


def _kinematics(state, columns):
    """Coordinate rates and the state columns belonging to each speed."""
    rows = [set() for _ in columns]
    for q, u in state.scalars:
        for i, j in zip(range(q.start, q.stop), range(u.start, u.stop), strict=True):
            j += state.split
            rows[i] = columns[j]
            rows[j] = columns[i] | columns[j]
    for q, u, _ in state.quaternions:
        # A quaternion and its three angular speeds form one coordinate block.
        spin = slice(state.split + u.start, state.split + u.stop)
        group = set().union(*columns[q], *columns[spin])
        rows[q], rows[spin] = [group] * 4, [group] * 3
    return rows


def _acceleration_rows(system, coupling, active, rows):
    """Mass, constraints and reflected 1D inertia couple entire speed blocks."""
    nodes = list(active)
    masks = list(active.values())
    # Sticking couples accelerations across the interface, even when only
    # one side receives an external load. Include every possible active pair.
    for contact in system.contacts:
        if contact.stick_speed:
            masks.extend(active[a.node] | active[b.node]
                         for a, b, _ in contact.pairs)
    if system.cuts:
        # The SVD can combine rows from multiple cuts into one constraint.
        masks.append(np.logical_or.reduce(
            [active[j.a] | active[j.b] for j in system.cuts]))
    if coupling is not None and coupling.u:
        # Includes constraints on shared shafts and sampled drive inertia.
        shared = np.zeros(system.n, dtype=bool)
        shared[coupling.u] = True
        # Gas inputs are evaluated in the same table as interface transfers.
        for mount in system.gas_mounts:
            shared |= active[mount["pins"]["frame_b"]]
        masks.append(shared)

    writes = {node: set() for node in nodes}
    split = system.state.split
    for frames, speeds, _ in blocks(np.asarray(masks)):
        # All these accelerations (and interface reactions) read the same
        # union of inputs after the inverse mass/constraint solve.
        inputs = set().union(*(rows[split + j] for j in speeds))
        for j in speeds:
            rows[split + j] = inputs
        for i in frames:
            if i < len(nodes):
                writes[nodes[i]] = inputs
    return writes


def _fixed_pivots(system, active):
    """World pivots of solids that can only rotate about a fixed point."""
    poses = system.motions(system.state.y)
    pivots = {}
    for joint in system.order:
        if not joint.ukeys and joint.parent in pivots:
            pivots[joint.child] = pivots[joint.parent]
        elif joint.kind in ("Revolute", "Spherical", "Universal") and not active[joint.parent].any():
            # Joint.follow translates in A before rotating into frame B.
            pivots[joint.child] = poses[joint.b].position

    bounds = {}
    for contact in system.contacts:
        for a, b, _ in contact.pairs:
            for shape in (a, b):
                if shape.node not in pivots or shape.kind not in ("cylinder", "box", "sphere"):
                    continue
                if shape.surface is not None or id(shape) in bounds:
                    continue
                pivot = pivots[shape.node]
                pose = poses[shape.node]
                center = pose.position + \
                    _rotation(pose.quaternion) @ shape.center
                # The bounding sphere covers every angle, including when the
                # 1D solver owns the angle and it is absent from the state.
                half = shape.half
                reach = (np.hypot(max(half[:2]), half[2]) if shape.kind == "cylinder"
                         else np.linalg.norm(half))
                radius = np.linalg.norm(center - pivot) + reach
                bounds[id(shape)] = tuple(map(float, pivot)), float(radius)
    return bounds


def motion_dependencies(system, coupling=None, scalar_count=0, *, gates=None):
    """Return possible input columns per rate in the integrated state order.

    For direct coupling, scalar_count is the number of scalar states advanced
    with motion. Sampled, separate motion integrates the full spatial state.

    An optional list receives (x_index, center, radius, rows, cols) gates for
    finite differences. A gated entry can only be skipped when *all* its
    spheres remain outside contact, including the perturbation. The structural
    rows always contain all contacts so symbolic LU stays valid as bodies move.
    """
    state = system.state
    coupled = coupling is not None and not coupling.separate
    scalar = set(range(scalar_count)) if coupled else set()
    if not system.n:
        return [scalar] * len(scalar)
    keep = np.flatnonzero(coupling.keep).tolist(
    ) if coupled else range(len(state.y))
    # An eliminated interface position or velocity comes from the scalar table.
    columns = [scalar] * len(state.y)
    for i, j in enumerate(keep, start=len(scalar)):
        columns[j] = {i}
    rows = _kinematics(state, columns)
    active = paths(system)
    writes = _acceleration_rows(system, coupling, active, rows)
    # Loads depend on poses and speeds, never on neighbouring accelerations.
    # Snapshot before adding force edges so a beam stays block tridiagonal.
    reads = {node: inputs.copy() for node, inputs in writes.items()}
    for beam in system.beams:
        for a, b in pairwise(beam.nodes):
            writes[a].update(reads[b])
            writes[b].update(reads[a])
    for tire in system.tires:
        inputs = reads[tire.hub].copy()
        if tire.ground is not None:
            inputs.update(reads[tire.ground], reads[tire.surface])
        for i in (tire.slip_state, tire.angle_state):
            if i is not None:
                rows[i] = inputs | columns[i]
                inputs.update(columns[i])
        writes[tire.hub].update(inputs)
        if tire.ground is not None:
            writes[tire.ground].update(inputs)
    for mount in system.gas_mounts:
        writes[mount["pins"]["frame_b"]].update(scalar)

    # The scalar rates can read any transfer from the coupled solve.
    transfer = rows[state.split + coupling.u[0]
                    ] if coupled and coupling.u else scalar
    result = [transfer] * len(scalar) + [rows[i] for i in keep]

    bounds = _fixed_pivots(
        system, active) if gates is not None and system.beams and system.contacts else {}
    pending = []
    for contact in system.contacts:
        for a, b, _ in contact.pairs:
            for source, target in ((a, b), (b, a)):
                inputs, output = reads[source.node], writes[target.node]
                if id(target) in bounds and source.beam_port and source.node in state.bases:
                    # Beam section spheres are centered on free frame origins.
                    q, _ = state.bases[source.node]
                    x, = columns[q.start]
                    center, radius = bounds[id(target)]
                    pending.append(
                        (x, center, radius + float(source.half[0]), output, inputs))
                else:
                    output.update(inputs)

    # Defer gated entries until all unconditional dependencies are known.
    # Multiple contacts can contribute to the same reaction.
    for x, center, radius, output, inputs in pending:
        cols = tuple(sorted(inputs - output))
        indices = tuple(i for i, row in enumerate(result) if row is output)
        if cols and indices:
            gates.append((x, center, radius, indices, cols))
    for *_, output, inputs in pending:
        output.update(inputs)
    return result
