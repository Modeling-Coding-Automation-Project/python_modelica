"""Rotational gear geometry, physical parameters and tabulated loss characteristics."""

import math

import numpy as np

from ..i18n import tr
from ..validation import check_number
from .nonlinear_mechanics import table_curve


# The pin order is shared by the constraint rows, shaft reactions and measurements.
_SPECS = {
    "SimpleGear": ("Gear", ("B", "F")),
    "SimpleGearWithVariableEfficiency": ("VariableEffGear", ("B", "F")),
    "WormGear": ("WormGear", ("W", "G")),
    "CycloidalDrive": ("Cycloidal", ("B", "F", "R")),
    "HarmonicDrive": ("Harmonic", ("B", "F", "C")),
    "PlanetaryGear": ("Planetary", ("C", "R", "S")),
    "CompoundPlanetaryGear": ("Compound", ("C", "R", "S")),
    "DoublePinionPlanetaryGear": ("DoublePinion", ("C", "R", "S")),
    "RavigneauxGear": ("Ravigneaux", ("C", "R", "SL", "SS")),
    "Differential": ("Diff", ("D", "S1", "S2")),
    "LimitedSlipDifferential": ("LSD", ("D", "S1", "S2")),
}
MODELS = tuple(_SPECS)
PINS = {key: pins for key, (_, pins) in _SPECS.items()}
PREFIXES = {key: prefix for key, (prefix, _) in _SPECS.items()}
_VARIABLE = "SimpleGearWithVariableEfficiency"
_DIFFERENTIALS = ("Differential", "LimitedSlipDifferential")
_REDUCERS = ("CycloidalDrive", "HarmonicDrive")
_LOAD_TABLE = ("SimpleGear", "HarmonicDrive")
WRITABLE = {kind: {"efficiency"} if kind == _VARIABLE else set()
            for kind in MODELS}
VECTORS = ("speedTable", "frictionTable", "torqueTable", "efficiencyTable")


def constraints(kind, params):
    """Rows A of A·ω = 0. Each row is normalized to unit effort at its input shaft.

    Independent reaction torques are given by Aᵀ·λ in the lossless mechanism.
    Keep these expressions algebraic for both numeric and symbolic parameters.
    """
    if kind in ("SimpleGear", _VARIABLE, "WormGear", *_DIFFERENTIALS):
        ratio = (1 - 2 * params["reverse"]) * params["ratio"]
        if kind in _DIFFERENTIALS:
            return ((1, -ratio / 2, -ratio / 2),)
        return ((1, -ratio),)
    if kind in _REDUCERS:
        ratio = params["teeth"] / (params["ringTeeth"] - params["teeth"])
        return ((1, ratio, -1 - ratio),)
    if kind == "RavigneauxGear":
        large, small = params["largeRatio"], params["smallRatio"]
        return ((-1 - large, large, 1, 0), (small - 1, -small, 0, 1))
    ratio = params["ratio"]
    if kind == "CompoundPlanetaryGear":
        ratio *= params["planetRatio"]
    elif kind == "DoublePinionPlanetaryGear":
        # The additional external mesh reverses relative sun/ring direction.
        ratio = -ratio
    return ((-1 - ratio, ratio, 1),)


def planet_speed(params):
    """Inner pinion spin relative to the carrier in the double-pinion train."""
    # R = S + 2(Pi + Po) and (ωPi - ωC) = -(S / Pi) (ωS - ωC).
    leverage = 2 * (1 + params["planetRatio"]) / (params["ratio"] - 1)
    return (leverage, 0, -leverage)


def components(component):
    for kind in MODELS:
        pins = PINS[kind]
        measurements = {prefix + pin: unit for pin in pins
                        for prefix, unit in (("phi", "rad"), ("w", "rad/s"), ("tau", "N·m"))}
        if kind == "SimpleGear":
            measurements["backlashPosition"] = "m"
        if kind == "LimitedSlipDifferential":
            measurements.update(slip="rad/s", clutchTorque="N·m")
        measurements["lossPower"] = "W"
        yield component("Mechanics.Rotational.Driveline", kind, PREFIXES[kind], *parameters(kind),
                        pins=pins, measurements=measurements)


def parameters(kind):
    if kind in _REDUCERS:
        teeth, ring = (20, 24) if kind == "CycloidalDrive" else (100, 102)
        yield "teeth", "", teeth, "positiveInteger"
        yield "ringTeeth", "", ring, "positiveInteger"
    elif kind == "RavigneauxGear":
        yield "largeRatio", "", 2, "positive"
        yield "smallRatio", "", 3, "positive"
    else:
        ratio = 4 if kind in _DIFFERENTIALS else 25 if kind == "WormGear" else 2
        yield "ratio", "", ratio, "positive"
        if kind in ("SimpleGear", _VARIABLE, "WormGear", *_DIFFERENTIALS):
            yield "reverse", "", int(kind in ("SimpleGear", _VARIABLE)), "reverse"
        if kind in ("CompoundPlanetaryGear", "DoublePinionPlanetaryGear"):
            yield "planetRatio", "", 1, "positive"
    if kind == _VARIABLE:
        yield "efficiency", "", 1
        yield "minEfficiency", "", .01, "fraction"
    else:
        yield "losses", "", 0, "gearLosses" if kind in _LOAD_TABLE else "losses"
        if kind == "WormGear":
            yield "frictionModel", "", 0, "gearFriction"
            yield "pressureAngle", "rad", math.radians(17.5), "positive"
            yield "leadAngle", "rad", math.radians(20), "positive"
            yield "friction", "", .08, "nonnegative"
        yield "efficiency", "", _EFFICIENCIES[kind], "fraction"
        if kind in ("WormGear", "CycloidalDrive"):
            yield "backEfficiency", "", .65 if kind == "WormGear" else .05, "fraction"
        if kind == "RavigneauxGear":
            yield "smallEfficiency", "", .98 * .99 * .98, "fraction"
    yield "powerThreshold", "W", .001, "positive"
    if kind in _LOAD_TABLE:
        yield "velocityThreshold", "rad/s", .01, "positive"
        yield "torqueTable", "N·m", [1, 5, 10], "gearTable"
        yield "efficiencyTable", "", [.85, .95, .85], "gearTable"
    if kind == "LimitedSlipDifferential":
        yield "surfaces", "", 4, "positiveInteger"
        yield "radius", "m", .13, "positive"
        yield "preloadForce", "N", 300, "nonnegative"
        yield "staticFriction", "", .35, "positive"
        yield "frictionModel", "", 0, "gearFriction"
        yield "friction", "", .3, "positive"
        yield "speedTable", "rad/s", [0, 100, 1000], "gearTable"
        yield "frictionTable", "", [.3, .22, .19], "gearTable"
        yield "wTol", "rad/s", .001, "positive"
        yield "initialLocked", "", 0, "initialLock"
    if kind in _LOAD_TABLE or kind == "LimitedSlipDifferential":
        yield "interpolation", "", 0, "gearInterpolation"
        # Extending the descending end tangent of a load curve may drive
        # efficiency to zero at high torque. Hold the measured endpoint by default.
        yield "extrapolation", "", int(kind in _LOAD_TABLE), "gearExtrapolation"
    if kind == "SimpleGear":
        yield "backlash", "", 0, "gearBacklash"
        yield "gap", "m", 1e-6, "positive"
        yield "baseRadius", "m", .1, "positive"
        yield "stiffness", "N/m", 1e6, "positive"
        yield "damping", "N·s/m", 1e3, "nonnegative"
    for pin in PINS[kind]:
        yield "mu" + pin, "N·m·s/rad", 0, "nonnegative"
    for pin in PINS[kind]:
        yield "J" + pin, "kg·m²", 0, "nonnegative"
    if kind == "DoublePinionPlanetaryGear":
        yield "JPlanet", "kg·m²", 0, "nonnegative"


# Nominal end-to-end efficiency is the product over meshes in each path.
_EFFICIENCIES = {
    "SimpleGear": .8, "WormGear": .74, "CycloidalDrive": .9, "HarmonicDrive": .95,
    "PlanetaryGear": .96 * .98, "CompoundPlanetaryGear": .96 * .98,
    "DoublePinionPlanetaryGear": .98 * .98 * .99, "RavigneauxGear": .98 * .98,
    "Differential": .85 * .92, "LimitedSlipDifferential": .85 * .92,
}


def validate(kind, name, params):
    """Validate gear geometry and curve data after the catalog's scalar checks."""
    for key in ("interpolation", "extrapolation", "frictionModel", "losses", "backlash"):
        choices = (0, 1, 2) if key == "losses" and kind in _LOAD_TABLE else (0, 1)
        if key in params and params[key] not in choices:
            raise ValueError(tr("server.mechanicalOption", name=name, field=key,
                                options=", ".join(map(str, choices))))
    if kind in ("WormGear", "PlanetaryGear", "CompoundPlanetaryGear", "DoublePinionPlanetaryGear"):
        if params["ratio"] <= 1:
            raise ValueError(tr("server.gearRatio", name=name))
    if kind == "RavigneauxGear" and not 1 < params["largeRatio"] < params["smallRatio"]:
        raise ValueError(tr("server.sunRatios", name=name))
    if kind in _REDUCERS and params["ringTeeth"] <= params["teeth"]:
        raise ValueError(tr("server.gearTeeth", name=name))
    if kind == "WormGear" and max(params["pressureAngle"], params["leadAngle"]) >= math.pi / 2:
        raise ValueError(tr("server.wormAngle", name=name))
    # The variable-efficiency command is saturated by the gear, including on controller writes.
    for key in ("efficiency", "minEfficiency", "backEfficiency", "smallEfficiency"):
        if key in params and params[key] <= 0 and not (kind == _VARIABLE and key == "efficiency"):
            raise ValueError(
                tr("server.positiveParameter", name=name, field=key))
    if kind not in _LOAD_TABLE and kind != "LimitedSlipDifferential":
        return
    clutch = kind == "LimitedSlipDifferential"
    axis, values = _table_fields(params)
    minimum = 3 if params["interpolation"] else 2
    for key in (axis, values):
        row = params[key]
        if not isinstance(row, (tuple, list)) or len(row) < minimum:
            raise ValueError(
                tr("server.gearTable", name=name, minimum=minimum))
        label = tr("server.parameter", name=name, field=key)
        for value in row:
            check_number(value, label)
    x, y = params[axis], params[values]
    if (len(x) != len(y) or x[0] < 0 or any(a >= b for a, b in zip(x, x[1:]))
            or min(y) <= 0 or not clutch and max(y) > 1):
        raise ValueError(tr("server.gearTable", name=name, minimum=minimum))
    if clutch and params["staticFriction"] <= (max(y) if params["frictionModel"] else params["friction"]):
        raise ValueError(tr("server.gearFriction", name=name))


def _table_fields(params):
    return ("speedTable", "frictionTable") if "speedTable" in params else ("torqueTable", "efficiencyTable")


def make_lookup(configurations):
    """Prepare absolute input curves. Bound extrapolation to prevent active losses."""
    curves = []
    for name, params in configurations:
        axis, values = _table_fields(params)
        table = table_curve(
            name, params[axis], params[values], params["interpolation"], params["extrapolation"])
        limits = (0., params["staticFriction"]) if axis == "speedTable" else (
            min(1e-6, min(params[values])), 1.)
        curves.append((table, *limits))

    def evaluate(index, value):
        table, low, high = curves[index]
        result = table(abs(value))
        if isinstance(result, np.ndarray):
            return np.clip(result, low, high)
        return min(max(result, low), high)

    return evaluate
