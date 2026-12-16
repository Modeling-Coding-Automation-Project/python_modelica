"""Electrical and thermal components and the version 1 diagram format."""

import re
from textwrap import dedent, indent

from ..i18n import tr
from ..simulations.settings import validate_settings
from ..validation import check_fields, check_number


def _parameter(kind, name, unit, default, validation=None):
    parameter = {
        "name": name, "label": tr(f"editor.parameter.{kind}.{name}"),
        # Modelica.Units.SI.Angle uses radians internally and degrees in the editor.
        "unit": unit, "displayUnit": "deg" if unit == "rad" else unit, "default": default,
    }
    if validation:
        parameter["validation"] = validation
    return parameter


def _component(package, kind, prefix, *parameters, pins=("p", "n")):
    thermal = package.startswith("Thermal.")
    domains = dict.fromkeys(pins, "thermal" if thermal else "electrical")
    initial = {} if thermal else {"v": 0, "i": 0}
    if kind == "ResistorWithHeatTransfer":
        domains["heatPort"] = "thermal"
    if "thermal" in domains.values():
        initial.update(T=293.15 if kind == "ThermalMass" else 0, Q_flow=0)
    return {
        "type": kind,
        "modelicaClass": f"Modelica.{package}.{kind}",
        "prefix": prefix,
        "pins": list(domains),
        "pinDomains": domains,
        "initial": initial,
        "parameters": [_parameter(kind, *parameter) for parameter in parameters],
    }


# Keep the electrical MSL classes in package.order and group the additional
# heat transfer models under their corresponding library packages.
CATALOG = [
    _component("Electrical.Analog.Basic", "Ground", "GND", pins=("p",)),
    _component("Electrical.Analog.Basic", "Resistor", "R", ("R", "Ω", 1)),
    _component("Electrical.Analog.Basic", "Capacitor", "C", ("C", "F", 1, "nonnegative")),
    _component("Electrical.Analog.Basic", "Inductor", "L", ("L", "H", 1, "nonnegative")),
    _component(
        "Electrical.Analog.Basic", "ResistorWithHeatTransfer", "Rheat",
        ("R", "Ω", 1, "nonnegative"), ("tau", "s", 0, "nonnegative"),
        ("delaySteps", "", 0, "delaySteps"),
    ),
    _component("Electrical.Analog.Ideal", "IdealDiode", "Did"),
    _component(
        "Electrical.Analog.Ideal", "IdealClosingSwitch", "SW",
        ("control", "", 0, "control"), ("Ron", "Ω", 1e-5, "nonnegative"),
        ("Goff", "S", 1e-5, "nonnegative"),
    ),
    _component(
        "Electrical.Analog.Semiconductors", "Diode", "D",
        ("Ids", "A", 1e-6, "nonnegative"),
        ("Vt", "V", 0.04, "positive"),
        ("Maxexp", "", 15, "positive"),
        ("R", "Ω", 1e8, "positive"),
    ),
    _component("Electrical.Analog.Sources", "ConstantVoltage", "V", ("V", "V", 1)),
    _component("Electrical.Analog.Sources", "SineVoltage", "Vac",
               ("V", "V", 1), ("f", "Hz", 1), ("phase", "rad", 0)),
    _component("Electrical.Analog.Sources", "ConstantCurrent", "I", ("I", "A", 1)),
    _component("Electrical.Analog.Sources", "SineCurrent", "Iac",
               ("I", "A", 1), ("f", "Hz", 1), ("phase", "rad", 0)),
    _component("Thermal.HeatTransfer.Sources", "TemperatureSource", "Tsrc", ("T0", "K", 293.15)),
    _component("Thermal.HeatTransfer.Sources", "HeatFlowRateSource", "Qsrc", ("Q0", "W", 1)),
    _component("Thermal.HeatTransfer.Components", "ConductiveHeatTransfer", "Cond",
               ("k", "W/(m·K)", 1, "positive"), ("A", "m²", 1, "positive"),
               ("L", "m", 1, "positive")),
    _component("Thermal.HeatTransfer.Components", "ConvectiveHeatTransfer", "Conv",
               ("h", "W/(m²·K)", 1, "positive"), ("A", "m²", 1, "positive")),
    _component("Thermal.HeatTransfer.Components", "RadiativeHeatTransfer", "Rad",
               ("epsilon", "", 1, "epsilon"), ("A", "m²", 1, "positive")),
    _component("Thermal.HeatTransfer.Components", "PerfectInsulator", "Ins", pins=("p",)),
    _component("Thermal.HeatTransfer.Components", "ThermalMass", "Mass",
               ("m", "kg", 1, "positive"), ("c", "J/(kg·K)", 1, "positive"), pins=("p",)),
    _component("Thermal.HeatTransfer.Components", "ThermalResistance", "Rth",
               ("R", "K/W", 1, "positive")),
    _component("Thermal.HeatTransfer.Components", "ThermalReference", "Tref", pins=("p",)),
]

COMPONENTS = {entry["type"]: entry for entry in CATALOG}

_PARAMETERS = {
    component["type"]: {p["name"]: p.get("validation") for p in component["parameters"]}
    for component in CATALOG
}

_INITIAL_LABELS = {
    "v": "server.initialVoltage", "i": "server.initialCurrent",
    "T": "server.initialTemperature", "Q_flow": "server.initialHeatFlow",
}

# For constant sources the imposed branch variable is also a writable setpoint.
WRITE_ALIASES = {"ConstantVoltage": "v", "ConstantCurrent": "i"}

# Ordinary identifiers and reserved words from OpenModelica/OMParser/modelica.g4.
KEYWORDS = set("""
    algorithm and annotation block break class connect connector constant
    constrainedby der discrete each else elseif elsewhen encapsulated end
    enumeration equation expandable extends external false final flow for
    function if import impure in initial inner input loop model not operator
    or outer output package parameter partial protected public pure record
    redeclare replaceable return stream then true type when while within
""".split())


def _position(obj, label):
    check_number(obj["x"], tr("server.xCoord", label=label))
    check_number(obj["y"], tr("server.yCoord", label=label))


def _check_id(value, used):
    if not isinstance(value, str) or not value.strip() or not value.isprintable():
        raise ValueError(tr("server.emptyId"))
    if value in used:
        raise ValueError(tr("server.duplicateId"))
    used.add(value)


def validate_parameters(kind, name, params):
    if not isinstance(kind, str) or kind not in _PARAMETERS:
        raise ValueError(tr("server.blockType", name=name))
    check_fields(params, _PARAMETERS[kind].keys(), tr("server.parameters", name=name))
    for key, value in params.items():
        validate_parameter(kind, name, key, value)


def validate_parameter(kind, name, key, value):
    """Apply the same limits on save and on controller writes."""
    check_number(value, tr("server.parameter", name=name, field=key))
    rule = _PARAMETERS[kind][key]
    if rule == "control" and value not in (0, 1):
        raise ValueError(tr("server.switchControl", name=name))
    if rule == "epsilon" and not 0 <= value <= 1:
        raise ValueError(tr("server.emissivity", name=name))
    if rule == "delaySteps" and (type(value) is not int or value < 0):
        raise ValueError(tr("server.delaySteps", name=name))
    if rule == "nonnegative" and value < 0:
        raise ValueError(tr("server.nonnegativeParameter", name=name, field=key))
    if rule == "positive" and value <= 0:
        raise ValueError(tr("server.positiveParameter", name=name, field=key))


def _validate_initial(block, component):
    name, initial = block["name"], block["initial"]
    allowed = component["initial"].keys()
    if "T" not in allowed:
        # Version 1 electrical blocks specify both values or omit initial.
        check_fields(initial, allowed, tr("server.initialValues", name=name))
    elif not isinstance(initial, dict) or not initial.keys() <= allowed:
        keys = tr("server.listSeparator").join(allowed)
        raise ValueError(tr("server.initialFields", name=name, keys=keys))
    for key, value in initial.items():
        check_number(value, tr(_INITIAL_LABELS[key], name=name))
    if block["type"] == "ThermalMass" and initial.get("T", 0) < 0:
        raise ValueError(tr("server.absoluteTemperature", name=name))


def _validate_controller(block):
    name, kind = block["name"], block["type"]
    alias = WRITE_ALIASES.get(kind)
    options = block["controller"]
    if not isinstance(options, dict) or not options.keys() <= {"read", "write"}:
        raise ValueError(tr("server.controllerKeys", name=name))
    parameters = _PARAMETERS[kind].keys()
    for direction, keys in options.items():
        if direction == "read":
            allowed = parameters | COMPONENTS[kind]["initial"].keys()
        else:
            allowed = parameters - {"delaySteps"}
            if alias:
                allowed.add(alias)
        if (not isinstance(keys, list) or any(not isinstance(k, str) or k not in allowed for k in keys)
                or len(keys) != len(set(keys))):
            signals = tr("server.listSeparator").join(sorted(allowed)) or tr("server.none")
            raise ValueError(tr("server.controllerSignals", name=name,
                                direction=direction.title(), signals=signals))
    if alias and {alias, alias.upper()} <= set(options.get("write", [])):
        raise ValueError(tr("server.controllerAlias", name=name,
                            parameter=alias.upper(), signal=alias))


def controller_body(diagram):
    """Accept snippets pasted from step while retaining the original JSON string."""
    code = diagram.get("controller_code", "")
    if not isinstance(code, str) or "\f" in code:
        raise ValueError(tr("server.controllerCode"))
    return dedent(code.replace("\r\n", "\n").replace("\r", "\n"))


def _validate_controller_code(code):
    # Check a method body without importing the controller or executing the code.
    try:
        compile("class Controller:\n    def step(self, time):\n" + indent(code, "        ") + "\n        return None\n",
                "controller_code", "exec")
    except (SyntaxError, ValueError, RecursionError, OverflowError) as error:
        raise ValueError(tr("server.controllerCode")) from error


def _endpoint(endpoint, block_pins):
    check_fields(endpoint, {"block", "pin"}, tr("server.wireEndpoint"))
    block, pin = endpoint["block"], endpoint["pin"]
    if not isinstance(block, str) or block not in block_pins:
        raise ValueError(tr("server.missingBlock"))
    if not isinstance(pin, str) or pin not in block_pins[block]:
        pins = tr("server.orSeparator").join(block_pins[block])
        raise ValueError(tr("server.invalidPin", pins=pins))
    return block, pin


def validate_diagram(data: object) -> dict:
    """Return a validated diagram unchanged, or raise ValueError."""
    data = check_fields(data, {"version", "blocks", "connections"}, tr("server.diagram"),
                        optional={"settings", "controller_code"})
    if type(data["version"]) is not int or data["version"] != 1:
        raise ValueError(tr("server.diagramVersion"))
    if not isinstance(data["blocks"], list) or not isinstance(data["connections"], list):
        raise ValueError(tr("server.diagramArrays"))
    if "settings" in data:
        validate_settings(data["settings"])
    if "controller_code" in data:
        _validate_controller_code(controller_body(data))

    used_ids = set()
    block_pins = {}
    names = set()
    for block in data["blocks"]:
        check_fields(block, {"id", "type", "name", "x", "y", "rotation", "parameters"},
                     tr("server.block"), optional={"initial", "controller"})
        _check_id(block["id"], used_ids)
        name = block["name"]
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_]\w*", name, re.ASCII):
            raise ValueError(tr("server.blockName"))
        if name in KEYWORDS:
            raise ValueError(tr("server.reservedName", name=name))
        if name in names:
            raise ValueError(tr("server.duplicateName", name=name))
        names.add(name)
        _position(block, name)
        angle = block["rotation"]
        if type(angle) is not int or angle not in (0, 90, 180, 270):
            raise ValueError(tr("server.rotation", name=name))
        validate_parameters(block["type"], name, block["parameters"])
        if "controller" in block:
            _validate_controller(block)
        component = COMPONENTS[block["type"]]
        block_pins[block["id"]] = component["pinDomains"]
        if "initial" in block:
            _validate_initial(block, component)

    links = set()
    for wire in data["connections"]:
        check_fields(wire, {"id", "from", "to"}, tr("server.wire"), optional={"points"})
        _check_id(wire["id"], used_ids)
        # Modelica connect(a, b) and connect(b, a) describe the same link.
        link = frozenset(_endpoint(wire[key], block_pins)
                         for key in ("from", "to"))
        if len(link) == 1:
            raise ValueError(tr("server.samePin"))
        if len({block_pins[block][pin] for block, pin in link}) != 1:
            raise ValueError(tr("server.incompatiblePins"))
        if link in links:
            raise ValueError(tr("server.duplicateWire"))
        links.add(link)
        points = wire.get("points", [])
        if not isinstance(points, list):
            raise ValueError(tr("server.wirePoints"))
        for point in points:
            check_fields(point, {"x", "y"}, tr("server.waypoint"))
            _position(point, tr("server.waypoint"))
    return data
