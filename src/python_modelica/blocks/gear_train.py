"""Eliminate rigid gear constraints before the 1D force balance is assembled."""

import math

import sympy as sp

from . import gears, linear_drives, tire
from .gear_losses import thread_efficiency


def _paths(part):
    kind = part["type"]
    if kind in tire.ROTATIONAL or kind in ("Synchronizer", "GenericEngine", "ForceActuatedFrictionClutch"):
        return []  # These flanges exchange loads without a fixed speed ratio.
    params = {key: sp.Rational(str(value)) for key, value in part["parameters"].items()
              if not isinstance(value, (list, tuple))}
    if kind in linear_drives.MODELS:
        if kind == "HelicalGear":
            # Positive axial travel advances B relative to the geared F.
            # The transpose of this same row supplies the signed thrust.
            ratio = (1 - 2 * params["reverse"]) * params["ratio"]
            slope = sp.Rational(
                str(math.tan(params["helixAngle"]))) / params["pitchRadius"]
            return [((sp.S.One, -ratio, -slope), (), "B", None)]
        # A signed travel in metres per radian converts both the motion
        # and its dual force. Keep the same rational full turn in cascades.
        turn = sp.Rational(str(math.tau))
        if kind == "Leadscrew":
            travel = params["lead"] / turn
            if params["losses"] == 1 and not params["frictionModel"]:
                forward, back = thread_efficiency(part["parameters"])
                if back <= 0:
                    # Friction relative to the ideal torque referred from the nut.
                    part["locking_thread"] = (1 / forward - 1, back - 1)
        elif params["parameterization"]:
            travel = params["teeth"] * params["pitch"] / turn
        else:
            travel = params["radius"]
        ratio = (1 - 2 * params["reverse"]) / travel
        return [((sp.S.One, -ratio), (sp.S.One, ratio), linear_drives.PINS[kind][0], None)]
    pins = gears.PINS[kind]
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
        paths.append((tuple(map(sp.Rational, row)), tuple(
            sp.Rational(2 * x - y) for x, y in zip(b, row)), shaft, case))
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
        terms = [(order[j], -a)
                 for (_, j), a in matrix.row(i).todok().items() if j != col]
        order[col]["gear_relation"] = terms
