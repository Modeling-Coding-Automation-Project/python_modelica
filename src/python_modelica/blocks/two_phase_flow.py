"""Pressure balance and upwind energy transport for equilibrium two-phase networks."""

from functools import partial

import numpy as np

from ..i18n import tr


def _flows(nodes, rows, default_pressure, solve):
    """Solve node pressures and the unknown mass flows through ideal chambers."""
    boundaries = {}
    chamber_count = 0
    neighbors = [set() for _ in range(nodes)]
    for a, b, k, source, pressure, h in rows:
        if b < 0:
            if a in boundaries:
                raise ValueError(tr("server.liquidPressureConflict"))
            boundaries[a] = pressure
        else:
            chamber_count += int(h is not None)
            if k or h is not None:
                neighbors[a].add(b)
                neighbors[b].add(a)

    # A closed valve or a prescribed flow can separate pressure islands.
    # Use the working fluid's datum only for islands with no pressure boundary.
    known = boundaries.copy()
    reference = np.empty(nodes)
    visited = set()
    for root in range(nodes):
        if root in visited:
            continue
        island = {root}
        pending = [root]
        while pending:
            adjacent = neighbors[pending.pop()] - island
            island.update(adjacent)
            pending.extend(adjacent)
        visited.update(island)
        if island.isdisjoint(known):
            known[root] = default_pressure
        datum = known[min(island.intersection(known))]
        for node in island:
            reference[node] = datum

    # Solve relative to each island's datum to avoid a spurious
    # flow in a branch whose two ends are at the same pressure.
    size = nodes + chamber_count
    matrix = np.zeros((size, size))
    rhs = np.zeros(size)
    index = nodes
    for a, b, k, source, _, h in rows:
        if b < 0:
            continue
        if h is not None:  # Chamber: pA = pB, mA unknown.
            matrix[a, index] += 1
            matrix[b, index] -= 1
            matrix[index, a] += 1
            matrix[index, b] -= 1
            index += 1
        else:
            matrix[a, a] += k
            matrix[b, b] += k
            matrix[a, b] -= k
            matrix[b, a] -= k
            rhs[a] -= source
            rhs[b] += source
    for node, p in known.items():
        matrix[node] = 0
        matrix[node, node] = 1
        rhs[node] = p - reference[node]
    try:
        solution = solve(matrix, rhs)
    except np.linalg.LinAlgError as error:
        raise ValueError(tr("server.twoPhaseBalance")) from error

    net = np.zeros(nodes)
    flows = []
    index = nodes
    for a, b, k, source, _, h in rows:
        if b < 0:
            flows.append(None)
            continue
        if h is not None:
            m = solution[index]
            index += 1
        else:
            m = k*(solution[a]-solution[b]) + source
        net[a] += m
        net[b] -= m
        flows.append(m)
    # Never turn a pressure datum into a fictitious mass source.
    if any(abs(net[i]) > 1e-12 for i in known.keys() - boundaries.keys()):
        raise ValueError(tr("server.twoPhaseBalance"))
    p = solution[:nodes] + reference
    for node, value in known.items():
        p[node] = value
    return p, [-net[row[0]] if m is None else m for row, m in zip(rows, flows)]


def _mix(nodes, rows, flows, default_enthalpy, solve):
    """Conserve enthalpy at branches. A reversed flow reverses the upstream end."""
    matrix = np.zeros((nodes, nodes))
    rhs = np.zeros(nodes)
    idle_h = np.full(nodes, default_enthalpy, dtype=float)
    supplied = set()
    downstream = [[] for _ in range(nodes)]
    for (a, b, _, _, _, h), m in zip(rows, flows):
        if b < 0:
            idle_h[a] = h
        if not m:
            continue
        start, end = (a, b) if m > 0 else (b, a)
        if end < 0:
            continue
        matrix[end, end] += abs(m)
        if h is not None:
            supplied.add(end)
            rhs[end] += abs(m)*h
        else:
            downstream[start].append(end)
            matrix[end, start] -= abs(m)
    for a, b, _, _, _, h in rows:
        if b >= 0 and h is not None:
            idle_h[a] = idle_h[b] = h
    # Pure recirculation without storage and stagnant nodes have no upstream
    # enthalpy datum. Resolve them explicitly, even for near-singular loops.
    pending = list(supplied)
    while pending:
        for node in downstream[pending.pop()]:
            if node not in supplied:
                supplied.add(node)
                pending.append(node)
    if not supplied:
        return idle_h
    for node in set(range(nodes)) - supplied:
        matrix[node] = 0
        matrix[node, node] = 1
        rhs[node] = idle_h[node]
    return solve(matrix, rhs)


def _network(fluid, nodes, *fields, solve=np.linalg.solve):
    nodes = int(nodes)
    rows = []
    for i in range(0, len(fields), 7):
        a, b, k, source, pressure, storage, h = fields[i:i+7]
        if storage and h < 0:
            raise ValueError(tr("server.waterState"))
        rows.append((int(a), int(b), k, source, pressure, h if storage else None))
    pressures, flows = _flows(nodes, rows, fluid.pressure, solve)
    mixed = _mix(nodes, rows, flows, fluid.h, solve)
    states = [fluid.properties(p, h) for p, h in zip(pressures, mixed)]
    result = []
    for (a, b, _, _, _, h), m in zip(rows, flows):
        for node, flow in ((a, m), (b, -m)):
            if node < 0:
                continue
            p = pressures[node]
            T, x, v = states[node]
            # All ports see the same mixed internal energy. The stream leaving
            # a storage supplies its own enthalpy before junction mixing.
            upstream = h if h is not None else mixed[a if m > 0 else b]
            H = flow * (mixed[node] if flow > 0 else upstream)
            result.extend((p, mixed[node]-p*v, flow, H, T, x))
        if b >= 0 and h is not None:
            result.extend(fluid.properties(pressures[a], h)[:2])
    return result


def _vectorized(function):
    # The generated integrator uses scalar stages. The direct SymPy path can
    # reconstruct a whole vector of observations in a single call.
    def evaluate(*args, **kwargs):
        if not any(np.ndim(x) for x in args):
            return function(*args, **kwargs)
        return np.asarray([function(*row, **kwargs) for row in zip(*np.broadcast_arrays(*args))]).T
    return evaluate


def two_phase_functions(name):
    """Bind both numerical operators to this project's working fluid."""
    from .refrigerants import get_fluid

    fluid = get_fluid(name)
    return _vectorized(partial(_network, fluid)), _vectorized(fluid.receiver_state)
