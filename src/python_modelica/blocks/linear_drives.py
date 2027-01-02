"""Driveline components with a translational flange and one or two shafts."""

import math

import numpy as np

from ..i18n import tr
from ..validation import check_number
from . import tire
from .nonlinear_mechanics import table_curve


# Last pin is always the translational flange.
_SPECS = {
    "Leadscrew": ("Screw", ("S", "N")),
    "RackAndPinion": ("Rack", ("P", "R")),
    "Synchronizer": ("Sync", ("R", "H", "S")),
    "MagicFormulaTire": ("Tire", ("A", "H")),
    "FialaTire": ("FialaTire", ("A", "H")),
    "BrushTire": ("BrushTire", ("A", "H")),
    "HelicalGear": ("Helical", ("B", "F", "P")),
    "ForceActuatedFrictionClutch": ("ForceClutch", ("B", "F", "P")),
}
MODELS = tuple(_SPECS)
PINS = {key: pins for key, (_, pins) in _SPECS.items()}
LINEAR_PIN = {kind: pins[-1] for kind, pins in PINS.items()}
PREFIXES = {key: prefix for key, (prefix, _) in _SPECS.items()}
WRITABLE = {kind: {"temperature"} for kind in MODELS}
WRITABLE["MagicFormulaTire"] = {"normalLoad", "B", "C", "D", "E"}
for kind in ("FialaTire", "BrushTire"):
    WRITABLE[kind] = {"normalLoad", "Cx", "muStatic", "muSliding"}
WRITABLE["HelicalGear"] = set()
WRITABLE["ForceActuatedFrictionClutch"] = set()
_CONE_TABLES = ("frictionTemperatureTable",
                "staticFrictionTable", "maxTorqueTable")
VECTORS = ("temperatureTable", "efficiencyTable",
           "backEfficiencyTable", "speedTable", "frictionTable", *_CONE_TABLES)


def components(component):
    for kind, (prefix, pins) in _SPECS.items():
        measurements = {key + pin: unit for pin in pins[:-1]
                        for key, unit in (("phi", "rad"), ("w", "rad/s"), ("tau", "N·m"))}
        measurements.update(
            {key + pins[-1]: unit for key, unit in (("s", "m"), ("v", "m/s"), ("f", "N"))})
        if kind == "Synchronizer":
            measurements.update(X1="m", X2="m", slip="rad/s",
                                coneTorque="N·m", dogTorque="N·m")
        elif kind in tire.ROTATIONAL:
            measurements.update(slip="", fx="N")
        elif kind == "HelicalGear":
            measurements.update(thrust="N")
        elif kind == "ForceActuatedFrictionClutch":
            measurements.update(normalForce="N", slip="rad/s",
                                clutchTorque="N·m", M="")
        measurements["lossPower"] = "W"
        yield component("Mechanics.Rotational.Driveline", kind, prefix, *parameters(kind),
                        pins=pins, measurements=measurements)


def parameters(kind):
    if kind == "HelicalGear":
        yield "ratio", "", 2, "positive"
        yield "reverse", "", 1, "reverse"
        yield "pitchRadius", "m", .04, "positive"
        yield "helixAngle", "rad", math.radians(30)
        return
    if kind == "ForceActuatedFrictionClutch":
        yield "surfaces", "", 4, "positiveInteger"
        yield "radius", "m", .05, "positive"
        yield "friction", "", .15, "positive"
        yield "staticFriction", "", .18, "positive"
        yield "wTol", "rad/s", .001, "positive"
        yield "initialLocked", "", 0, "initialLock"
        return
    if kind in tire.ROTATIONAL:
        yield "radius", "m", .3, "positive"
        yield "normalLoad", "N", 3000, "nonnegative"
        if kind == "MagicFormulaTire":
            yield "B", "", 10, "positive"
            yield "C", "", 1.9, "positive"
            yield "D", "", 1, "nonnegative"
            yield "E", "", .97
        else:
            yield from tire.parameters(kind)
        yield "vLow", "m/s", 1, "positive"
        yield "slipMin", "", -1.5
        yield "slipMax", "", 1.5
        yield "rollingResistance", "", 0, "nonnegative"
        yield "J", "kg·m²", 1, "nonnegative"
        yield "initialSpeed", "rad/s", 0
        return
    if kind == "Synchronizer":
        yield from _synchronizer_parameters()
    else:
        screw = kind == "Leadscrew"
        if screw:
            yield "lead", "m", .015, "positive"
        else:
            yield "parameterization", "", 0, "rackGeometry"
            yield "radius", "m", .1, "positive"
            yield "teeth", "", 20, "positiveInteger"
            yield "pitch", "m", .005, "positive"
        yield "reverse", "", 0, "reverse"
        yield "losses", "", 0, "driveLosses"
        if screw:
            yield "frictionModel", "", 0, "gearFriction"
            yield "leadAngle", "rad", math.radians(15), "positive"
            yield "halfAngle", "rad", math.radians(14.5), "nonnegative"
            yield "friction", "", .08, "positive"
        yield "efficiency", "", .75 if screw else .8, "fraction"
        if screw:
            yield "backEfficiency", "", .45, "fraction"
        yield "temperature", "K", 300, "positive"
        yield "temperatureTable", "K", [280, 300, 320], "gearTable"
        yield "efficiencyTable", "", [.75, .7, .65] if screw else [.95, .9, .85], "gearTable"
        if screw:
            yield "backEfficiencyTable", "", [.5, .45, .4], "gearTable"
        yield "powerThreshold", "W", .001, "positive"
        if screw:
            yield "muS", "N·m·s/rad", 0, "nonnegative"
        else:
            yield "muP", "N·m·s/rad", 0, "nonnegative"
            yield "muR", "N·s/m", 0, "nonnegative"
    yield "interpolation", "", 0, "gearInterpolation"
    yield "extrapolation", "", 0, "driveExtrapolation"


def _synchronizer_parameters():
    yield "reverse", "", 0, "reverse"
    yield "outerDiameter", "m", .15, "positive"
    yield "innerDiameter", "m", .1, "positive"
    yield "coneAngle", "rad", math.radians(12), "positive"
    yield "frictionModel", "", 0, "syncFriction"
    yield "friction", "", .3, "positive"
    yield "staticFriction", "", .35, "positive"
    yield "speedTable", "rad/s", [0, 100, 1000], "gearTable"
    yield "frictionTable", "", [.3, .22, .19], "gearTable"
    yield "temperature", "K", 300, "positive"
    yield "temperatureTable", "K", [280, 300, 320], "gearTable"
    yield "frictionTemperatureTable", "", [.34, .3, .25], "gearTable"
    yield "staticFrictionTable", "", [.4, .38, .36], "gearTable"
    yield "maxTorqueTable", "N·m", [1000, 1050, 1000], "gearTable"
    yield "wTol", "rad/s", .001, "positive"
    yield "thresholdForce", "N", 1, "nonnegative"
    yield "dogModel", "", 0, "syncDog"
    yield "maxTorque", "N·m", 1000, "positive"
    yield "teeth", "", 6, "positiveInteger"
    yield "backlash", "rad", math.radians(10), "nonnegative"
    yield "dogStiffness", "N·m/rad", 1e5, "positive"
    yield "dogDamping", "N·m·s/rad", 100, "nonnegative"
    yield "peakForce", "N", 500, "nonnegative"
    yield "notchWidth", "m", .003, "positive"
    yield "detentDamping", "N·s/m", .1, "nonnegative"
    yield "detentFriction", "", .01, "nonnegative"
    yield "frictionSpeed", "m/s", .05, "positive"
    yield "coneGap", "m", .003, "positive"
    yield "dogGap", "m", .005, "positive"
    yield "overlap", "m", .003, "positive"
    yield "toothHeight", "m", .01, "positive"
    yield "rearStop", "", 1, "syncStop"
    yield "stopStiffness", "N/m", 1e6, "positive"
    yield "stopDamping", "N·s/m", 1e3, "nonnegative"
    yield "shiftDamping", "N·s/m", 100, "nonnegative"
    yield "engagementSpeed", "rad/s", math.radians(30), "positive"


def validate(kind, name, params):
    """Check geometric relationships and the active kinetic friction limit."""
    if kind in tire.ROTATIONAL:
        tire.validate(name, params)
        return
    clutch = kind == "Synchronizer"
    for key in ("parameterization", "frictionModel", "losses", "dogModel", "rearStop", "interpolation", "extrapolation",
                "initialLocked"):
        three = key in ("losses", "extrapolation") or (
            key == "frictionModel" and clutch)
        choices = (0, 1, 2) if three else (0, 1)
        if key in params and params[key] not in choices:
            raise ValueError(tr("server.mechanicalOption", name=name, field=key,
                                options=", ".join(map(str, choices))))
    if kind == "HelicalGear":
        if abs(params["helixAngle"]) >= math.pi / 2:
            raise ValueError(tr("server.helixAngle", name=name))
        return
    if kind == "ForceActuatedFrictionClutch":
        if params["staticFriction"] <= params["friction"]:
            raise ValueError(tr("server.gearFriction", name=name))
        return
    if kind == "Leadscrew":
        if max(params["leadAngle"], params["halfAngle"]) >= math.pi / 2:
            raise ValueError(tr("server.screwAngle", name=name))
        if (params["losses"] == 1 and not params["frictionModel"]
                and math.cos(params["halfAngle"]) <= params["friction"] * math.tan(params["leadAngle"])):
            raise ValueError(tr("server.screwEfficiency", name=name))
    for key in ("efficiency", "backEfficiency"):
        if key in params and params[key] <= 0:
            raise ValueError(
                tr("server.positiveParameter", name=name, field=key))
    if clutch:
        if params["innerDiameter"] >= params["outerDiameter"] or params["coneAngle"] >= math.pi / 2:
            raise ValueError(tr("server.syncCone", name=name))
        if params["coneGap"] >= params["dogGap"] or params["overlap"] >= params["toothHeight"]:
            raise ValueError(tr("server.syncGap", name=name))
        if params["backlash"] >= math.tau / params["teeth"]:
            raise ValueError(tr("server.syncBacklash", name=name))
        mode = params["frictionModel"]
        _validate_table(name, params, "speedTable",
                        ("frictionTable",), active=mode == 1)
        _validate_table(name, params, "temperatureTable",
                        _CONE_TABLES, active=mode == 2)
        if any(k >= s for k, s in zip(params["frictionTemperatureTable"], params["staticFrictionTable"])):
            raise ValueError(tr("server.syncTemperatureFriction", name=name))
        if mode != 2:
            kinetic = max(params["frictionTable"]
                          ) if mode == 1 else params["friction"]
            if params["staticFriction"] <= kinetic:
                raise ValueError(tr("server.gearFriction", name=name))
    else:
        _validate_table(name, params, *_table_fields(params))


def _table_fields(params):
    if "speedTable" in params:
        return "speedTable", ("frictionTable",)
    if "backEfficiencyTable" in params:
        return "temperatureTable", ("efficiencyTable", "backEfficiencyTable")
    return "temperatureTable", ("efficiencyTable",)


def _validate_table(name, params, axis, outputs, active=True):
    minimum = 3 if active and params["interpolation"] else 2
    for key in (axis, *outputs):
        row = params[key]
        if not isinstance(row, (tuple, list)) or len(row) < minimum or len(row) != len(params[axis]):
            raise ValueError(
                tr("server.gearTable", name=name, minimum=minimum))
        label = tr("server.parameter", name=name, field=key)
        for value in row:
            check_number(value, label)
        if key == axis:
            if key == "temperatureTable" and row[0] <= 0:
                raise ValueError(
                    tr("server.positiveParameter", name=name, field=key))
            if any(a >= b for a, b in zip(row, row[1:])) or row[0] < 0:
                raise ValueError(
                    tr("server.gearTable", name=name, minimum=minimum))
        elif min(row) <= 0 or key in ("efficiencyTable", "backEfficiencyTable") and max(row) > 1:
            raise ValueError(
                tr("server.gearTable", name=name, minimum=minimum))


def make_lookup(configurations):
    """Tabulate efficiency by temperature or cone friction by absolute slip."""
    curves = []
    for name, params in configurations:
        axis, outputs = _table_fields(params)
        clutch = axis == "speedTable"
        tables = []
        for key in outputs:
            row = params[key]
            table = table_curve(
                name, params[axis], row, params["interpolation"], params["extrapolation"])
            limits = (0., params["staticFriction"]) if clutch else (
                min(1e-6, min(row)), 1.)
            tables.append((table, *limits))
        curves.append((clutch, tables))

    def evaluate(index, value, back=False):
        clutch, tables = curves[index]
        table, low, high = tables[-1 if back else 0]
        result = table(abs(value) if clutch else value)
        if isinstance(result, np.ndarray):
            return np.clip(result, low, high)
        return min(max(result, low), high)

    return evaluate


def make_cone_lookup(configurations):
    """Temperature curves for the two cone friction coefficients and dog torque limit."""
    curves = [
        tuple(table_curve(name, p["temperatureTable"], p[key], p["interpolation"], p["extrapolation"])
              for key in _CONE_TABLES)
        for name, p in configurations
    ]
    tiny = float(np.finfo(float).tiny)

    def evaluate(index, temperature):
        kinetic, static, torque = (curve(temperature)
                                   for curve in curves[index])
        # Extrapolation can cross zero and independently fitted curves can intersect.
        if isinstance(temperature, np.ndarray):
            static = np.maximum(tiny, static)
            return np.clip(kinetic, tiny, static), static, np.maximum(tiny, torque)
        static = max(tiny, static)
        return min(static, max(tiny, kinetic)), static, max(tiny, torque)

    return evaluate
