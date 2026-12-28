"""Eliminate rigid gear constraints before the 1D force balance is assembled."""

import sympy as sp

from . import gears


def _paths(part):
    kind = part["type"]
    pins = gears.PINS[kind]
    params = {key: sp.Rational(str(value)) for key, value in part["parameters"].items()
              if key not in gears.VECTORS}
    # Each row is input relative to case minus transformed output relative
    # to case. The differential transforms the average of the wheel speeds.
    if kind in ("CycloidalDrive", "HarmonicDrive"):
        inputs, case = ("B",), pins[-1]
    elif "C" in pins:
        inputs, case = pins[2:], "C"
    else:
        inputs, case = pins[:1], None
    if params.get("JPlanet"):
        part["spin"] = tuple(map(sp.Rational, gears.planet_speed(params)))
    paths = []
    for row, shaft in zip(gears.constraints(kind, params), inputs, strict=True):
        # Dissipation opposes motion on both sides. If b is the input
        # relative to its support and A the constraint, the output is b-A.
        b = tuple(int(p == shaft) - int(p == case) for p in pins)
        paths.append((tuple(map(sp.Rational, row)), tuple(sp.Rational(2*x - y) for x, y in zip(b, row)), shaft, case))
    return paths


def plan_gears(trains, motions, selected):
    """Express dependent angles and speeds in independent tree coordinates.

    Eliminate auxiliary/low-priority coordinates first, retaining imposed
    speeds and the initial conditions of the first independent inertias.
    Exact arithmetic keeps long cascades and compound planet ratios consistent.
    """
    columns = {id(part): i for i, part in enumerate(reversed(selected))}
    nodes = {None: {}}
    for node, base, part, sign in motions:
        nodes[node] = nodes[base].copy()
        if part:
            nodes[node][columns[id(part)]] = sign

    rows = {}
    count = 0
    for part in trains:
        part["paths"] = _paths(part)
        if part["parameters"].get("backlash"):
            continue  # Tooth contact replaces this rigid constraint.
        for row, *_ in part["paths"]:
            for a, node in zip(row, part["pins"].values()):
                for col, sign in nodes[node].items():
                    # Accumulate repeated terminals before row reduction.
                    rows[count, col] = rows.get((count, col), 0) + a * sign
            count += 1
    matrix, pivots = sp.SparseMatrix(count, len(selected), rows).rref()
    order = selected[::-1]
    if len(pivots) < count or any(order[j]["type"].endswith("VelocitySource") for j in pivots):
        # Keep incomplete diagrams editable, but do not assign arbitrary
        # reactions to redundant, or conflicting, rigid constraints.
        trains[0]["overconstrained"] = True
        return
    for i, col in enumerate(pivots):
        terms = [(order[j], -a) for (_, j), a in matrix.row(i).todok().items() if j != col]
        order[col]["gear_relation"] = terms
