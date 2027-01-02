"""Physical component catalog and the version 1 diagram format."""

import keyword
import math
import re
from textwrap import dedent, indent

from ..i18n import tr
from ..libraries import check_library_name, split_diagram
from ..meshes import mesh_key
from ..simulations.settings import validate_settings
from ..validation import check_fields, check_number, validate_camera, validate_waveforms
from . import (battery, gas, gears, generic_engine, linear_drives, liquid, magnetics, multibody, nonlinear_mechanics, power, sensors,
               thermal_liquid, tire, torque_converter, two_phase)
from .refrigerants import check_pressure


VARIABLE_UNITS = {
    "electrical": {"v": "V", "i": "A"},
    # A bundle of electrical pins has no scalar branch variables.
    "threePhase": {},
    "thermal": {"T": "K", "Q_flow": "W"},
    gas.DOMAIN: {},
    thermal_liquid.DOMAIN: {},
    two_phase.DOMAIN: {},
    # Each port contributes a separate pressure and volume flow.
    liquid.DOMAIN: {},
    "translational": {"s": "m", "v": "m/s", "f": "N"},
    "rotational": {"phi": "rad", "w": "rad/s", "tau": "N·m"},
    "multibody": {},  # A 3D frame's coordinates depend on the component.
}
CHANNEL_SIGNALS = {
    "NChannelJFET": {"v": "V", "i": "A", "vGS": "V", "iG": "A"},
    "PChannelJFET": {"v": "V", "i": "A", "vGS": "V", "iG": "A"},
    "PChannelMOSFET": {"v": "V", "i": "A", "vGS": "V"},
}
TWO_PORT_SIGNALS = {"v1": "V", "i1": "A", "v2": "V", "i2": "A"}
TRANSFORMER_SIGNALS = TWO_PORT_SIGNALS | {"iCT": "A"}
THYRISTOR_SIGNALS = {"v": "V", "i": "A",
                     "vGK": "V", "iGK": "A", "vControl": "V"}
THREE_PHASE_ROUTING = ("GroundedNeutral", "PhasePermute", "PhaseSplitter")
AC_MOTOR_STATES = {
    "StepperMotor": {"ia": "A", "ib": "A"},
    "PMSM": dict.fromkeys(("id", "iq", "i0"), "A"),
    "BLDC": dict.fromkeys(("iAlpha", "iBeta", "i0"), "A"),
    "InductionMotor": {"iAlpha": "A", "iBeta": "A", "i0": "A", "psiAlpha": "Wb", "psiBeta": "Wb"},
}
_PHASE_SIGNALS = {
    "ia": "A", "ib": "A", "ic": "A",
    "va": "V", "vb": "V", "vc": "V",
}
AC_MOTOR_MEASUREMENTS = {
    "StepperMotor": {"va": "V", "vb": "V", "Te": "N·m"},
    "PMSM": {**_PHASE_SIGNALS, "vd": "V", "vq": "V", "v0": "V", "Te": "N·m"},
    "BLDC": {**_PHASE_SIGNALS, "vAlpha": "V", "vBeta": "V", "v0": "V", "Te": "N·m",
             "ea": "V", "eb": "V", "ec": "V"},
    "InductionMotor": {**_PHASE_SIGNALS, "vAlpha": "V", "vBeta": "V", "v0": "V", "Te": "N·m"},
}
HARD_STOPS = ("TranslationalHardStop", "RotationalHardStop")
DISPLAY_UNITS = {"rad": "deg", "rad/s": "deg/s"}
FLUID_FLANGES = gas.FLANGES | liquid.FLANGES | thermal_liquid.FLANGES | two_phase.FLANGES
FLUID_MECHANICAL_BRIDGES = {
    *gas.FLANGES, *liquid.BRIDGES, *thermal_liquid.FLANGES, *two_phase.FLANGES}
FLUID_HEAT_PORTS = {"GasChamber", "TLChamber", *two_phase.STORAGE}
FLUID_TRANSFERS = FLUID_MECHANICAL_BRIDGES | FLUID_HEAT_PORTS
_DRIVES = {"DCMotor", *multibody.INTERFACES, *FLUID_TRANSFERS}
_DELAY_KEYS = {"timeConstant", "delaySteps"}
_TABLE_RULES = {"batteryTable", "coreTable", "converterTable", "mechanicalTable", "gearTable", "engineTable",
                "beamRotations", "beamStrains"}
_MECHANICAL_OPTIONS = {**nonlinear_mechanics.OPTIONS,
                       "reverse": (0, 1), "losses": (0, 1)}
DRIVELINE_PINS = gears.PINS | linear_drives.PINS | {
    "GenericEngine": ("B", "F")}
_DRIVELINE_WRITABLE = gears.WRITABLE | linear_drives.WRITABLE | {
    "GenericEngine": generic_engine.WRITABLE}


def electrical_model(kind):
    """The optional thermal output does not change a device's electrical law."""
    return "Resistor" if kind == "ResistorWithHeatTransfer" else kind.removesuffix("WithHeat")


def _parameter(kind, name, unit, default, validation=None):
    if kind in ("FialaTire", "BrushTire", "FialaTire3D", "BrushTire3D"):
        if name in ("Cx", "Cy", "muStatic", "muSliding", "nominalLoad", "camberStiffness", "relaxationX", "relaxationY"):
            kind = "Tire"
        else:
            kind = "MagicFormulaTire3D" if kind in tire.SPATIAL else "MagicFormulaTire"
    parameter = {
        "name": name, "label": tr(f"editor.parameter.{kind}.{name}"),
        "unit": unit, "displayUnit": unit if validation in _TABLE_RULES else DISPLAY_UNITS.get(unit, unit),
        "default": default,
    }
    if validation:
        parameter["validation"] = validation
    return parameter


def _component(package, kind, prefix, *parameters, pins=("p", "n"), with_heat=False, measurements=None):
    # Translational and rotational flanges are distinct connection domains.
    category = package.removeprefix("Mechanics.").partition(".")[0]
    domain = {"ThreePhase": "threePhase", "IsothermalLiquid": liquid.DOMAIN,
              "ThermalLiquid": thermal_liquid.DOMAIN, "TwoPhaseFluid": two_phase.DOMAIN}.get(category, category.lower())
    if kind == "PropellerForce":
        # Input flanges, independent of the library category.
        domain = "rotational"
    elif kind in gas.FRAME_INPUTS:
        domain = gas.DOMAIN
    domains = dict.fromkeys(pins, domain)
    if kind in FLUID_FLANGES:
        domains.update(p=FLUID_FLANGES[kind], n=FLUID_FLANGES[kind])
    if kind in ("BatteryCell", "DCDCConverter") or kind in FLUID_HEAT_PORTS:
        domains["heatPort"] = "thermal"
    elif kind == "DCMotor":
        domains.update(flange="rotational", support="rotational")
    elif kind == "StepperMotor":
        domains.update(R="rotational", C="rotational")
    elif kind in linear_drives.MODELS:
        domains[linear_drives.LINEAR_PIN[kind]] = "translational"
    elif kind in AC_MOTOR_STATES:
        domains.update(abc="threePhase", n="electrical",
                       R="rotational", C="rotational", abc2="threePhase")
    elif kind in (power.SOURCE, "WyeConnectedLoad"):
        domains.update(n="electrical")
    elif kind == "PhaseSplitter":
        domains.update(a="electrical", b="electrical", c="electrical")
    elif kind in multibody.INTERFACES or kind in gas.FRAME_INPUTS:
        domains.update(frame_b="multibody", frame_a="multibody")
    if kind in sensors.SPECS or kind in DRIVELINE_PINS or kind == "FlexibleBeam":
        initial = {}
    elif kind in gas.FLANGES or kind in two_phase.FLANGES or kind in thermal_liquid.FLANGES:
        initial = dict.fromkeys(VARIABLE_UNITS[domains["p"]], 0)
    elif domain == gas.DOMAIN:
        initial = {"P": 101325., "T": 293.15} if kind in gas.STORAGE else {}
        if kind == "GasCombustor":
            domains["fuel"] = thermal_liquid.DOMAIN
    elif domain == two_phase.DOMAIN:
        initial = two_phase.STORAGE.get(kind, {}).copy()
    elif domain == thermal_liquid.DOMAIN:
        initial = {"T": 293.15} if kind in thermal_liquid.STORAGE else {}
    elif domain == liquid.DOMAIN:
        initial = liquid.INITIAL[kind].copy()
    elif kind in THREE_PHASE_ROUTING or kind in power.MEASUREMENTS:
        initial = power.INITIAL.copy() if kind in power.RLC else {}
        measurements = power.MEASUREMENTS.get(kind)
    elif kind == "Transformer":
        initial = dict.fromkeys(TRANSFORMER_SIGNALS, 0)
    elif kind == "DCDCConverter":
        initial = dict.fromkeys(
            (*TWO_PORT_SIGNALS, *VARIABLE_UNITS["thermal"]), 0)
    elif kind in magnetics.MODELS:
        terminals = ("v", "i") if kind == "NonlinearInductor" else (
            "v1", "i1", "v2", "i2")
        initial = dict.fromkeys((*terminals, *magnetics.INTERNAL), 0)
    elif kind in CHANNEL_SIGNALS:
        initial = dict.fromkeys(CHANNEL_SIGNALS[kind], 0)
    elif kind == "Thyristor":
        initial = dict.fromkeys(THYRISTOR_SIGNALS, 0)
    elif kind in AC_MOTOR_STATES:
        initial = dict.fromkeys(
            (*AC_MOTOR_STATES[kind], *VARIABLE_UNITS["rotational"]), 0)
    elif domain == "multibody":
        initial = dict.fromkeys(multibody.VARIABLES[kind], 0)
        if "qw" in initial:
            initial["qw"] = 1
    else:
        initial = {key: 0 for d in domains.values()
                   for key in VARIABLE_UNITS[d]}
    if kind == "ThermalMass":
        initial["T"] = 293.15
    if kind == "BatteryCell":
        initial.update(T=288.15, soc=0.78, vRC=0)
    label_group = category if category in (
        "Gas", "IsothermalLiquid", "ThermalLiquid", "TwoPhaseFluid") else kind
    fields = [_parameter(label_group, *parameter) for parameter in parameters]
    if kind in _DRIVES:
        # Use a separate label from valve spool dynamics. tau denotes torque.
        transfer = "FluidTransfer" if kind in FLUID_TRANSFERS else kind
        fields.extend((
            _parameter(transfer, "timeConstant", "s", 0, "nonnegative"),
            _parameter(transfer, "delaySteps", "", 0, "delaySteps"),
        ))
    if with_heat:
        domains["heatPort"] = "thermal"
        initial.update(dict.fromkeys(VARIABLE_UNITS["thermal"], 0))
        fields.extend((
            _parameter("ResistorWithHeatTransfer",
                       "tau", "s", 0, "nonnegative"),
            _parameter("ResistorWithHeatTransfer",
                       "delaySteps", "", 0, "delaySteps"),
        ))
        kind = "ResistorWithHeatTransfer" if kind == "Resistor" else kind + "WithHeat"
        prefix += "heat"
    return {
        "type": kind,
        "modelicaClass": f"Modelica.{package}.{kind}",
        "prefix": prefix,
        "pins": list(domains),
        "pinDomains": domains,
        "initial": initial,
        "parameters": fields,
        **({"writable": sorted(_DRIVELINE_WRITABLE[kind])} if kind in _DRIVELINE_WRITABLE else {}),
        **({"measurements": measurements} if measurements else {}),
    }


def _semiconductor(kind, prefix, *parameters, pins=("p", "n")):
    """Share the electrical terminals, characteristics and limits of each pair."""
    for with_heat in (False, True):
        yield _component("Electrical.SemiconductorsAndConverters", kind, prefix, *parameters,
                         pins=pins, with_heat=with_heat)


# The editor uses this order for the library tree.
CATALOG = [
    _component("Electrical.Analog.Basic", "Ground", "GND", pins=("p",)),
    _component("Electrical.Analog.Basic", "Resistor", "R", ("R", "Ω", 1)),
    _component("Electrical.Analog.Basic", "Capacitor",
               "C", ("C", "F", 1, "nonnegative")),
    _component("Electrical.Analog.Basic", "Inductor",
               "L", ("L", "H", 1, "nonnegative")),
    _component("Electrical.Analog.Basic", "NonlinearInductor", "NL",
               ("N", "", 10, "positiveInteger"), ("Gp", "S", 1e-9, "nonnegative"),
               *magnetics.core_parameters()),
    power.line(_component, False),
    _component("Electrical.Analog.Basic", "Transformer", "Tr", ("n", "", 1, "positive"),
               pins=("p1", "n1", "p2", "n2", "ct")),
    _component("Electrical.Analog.Basic", "NonlinearTransformer", "NTr",
               ("N1", "", 100, "positiveInteger"), ("N2", "", 200, "positiveInteger"),
               ("R1", "Ω", .01, "nonnegative"), ("L1", "H", .0001, "positive"),
               ("R2", "Ω", 0, "nonnegative"), ("L2", "H", 0, "nonnegative"),
               ("Rm", "Ω", 100, "positive"), *
               magnetics.core_parameters(transformer=True),
               pins=("p1", "n1", "p2", "n2")),
    _component("Electrical.Analog.Basic", "Resistor", "R",
               ("R", "Ω", 1, "nonnegative"), with_heat=True),
    _component("Electrical.Analog.Basic", "IdealDiode", "Did"),
    _component(
        "Electrical.Analog.Basic", "IdealClosingSwitch", "SW",
        ("control", "", 0, "control"), ("Ron", "Ω", 1e-5, "nonnegative"),
        ("Goff", "S", 1e-5, "nonnegative"),
    ),
    _component("Electrical.Analog.Basic", "IdealOpAmp",
               "OpAmp", pins=("p", "n", "out")),
    _component("Electrical.Analog.Sources",
               "ConstantVoltage", "V", ("V", "V", 1)),
    _component("Electrical.Analog.Sources", "SineVoltage", "Vac",
               ("V", "V", 1), ("f", "Hz", 1), ("phase", "rad", 0)),
    _component("Electrical.Analog.Sources", "PulseGenerator", "Pulse",
               ("V", "V", 5, "nonnegative"), ("f", "Hz", 100, "positive"),
               ("duty", "", 0.5, "duty")),
    _component("Electrical.Analog.Sources", "TriangleGenerator", "Triangle",
               ("Vmax", "V", 5), ("Vmin", "V", 0), ("f", "Hz", 100, "positive")),
    _component("Electrical.Analog.Sources",
               "ConstantCurrent", "I", ("I", "A", 1)),
    _component("Electrical.Analog.Sources", "SineCurrent", "Iac",
               ("I", "A", 1), ("f", "Hz", 1), ("phase", "rad", 0)),
    _component("Electrical.Analog.Sources", "BatteryCell", "Cell",
               ("capacity", "A·h", 31, "positive"), ("mass", "kg", 0.84, "positive"),
               ("cp", "J/(kg·K)", 964.92,
                "positive"), ("socMin", "", 0.001, "fraction"),
               *((key, unit, default, "batteryTable") for key, (unit, default) in battery.TABLES.items())),
    _component("Electrical.Analog.Circuits", "Comparator", "Cmp",
               ("Vref", "V", 0), ("Vps", "V", 15), ("Vns", "V", -15),
               ("R", "Ω", 1000, "positive"), ("Vin", "V", 5, "nonnegative"),
               ("f", "Hz", 10, "positive"), pins=("p", "out", "ref")),
    _component("Electrical.SemiconductorsAndConverters", "DCDCConverter", "DCDC",
               ("Vout", "V", 12, "nonnegative"), ("ratedPower", "W", 3000, "positive"),
               ("efficiency", "", .8, "fraction"), ("fixedLoss", "W", 1, "nonnegative"),
               pins=("p1", "n1", "p2", "n2")),
    *_semiconductor("Diode", "D",
                    ("Ids", "A", 1e-6, "nonnegative"), ("Vt", "V", 0.04, "positive"),
                    ("Maxexp", "", 15, "positive"), ("R", "Ω", 1e8, "positive")),
    *_semiconductor("ZenerDiode", "ZD",
                    ("VZ", "V", 15, "positive"), ("IZ", "A", 0.005, "positive"),
                    ("ZZ", "Ω", 10, "positive"), ("SZ", "V/K", 0.013),
                    ("Tj", "K", 298.15, "nonnegative"), ("Goff",
                                                         "S", 3e-9, "nonnegative"),
                    ("Vf", "V", 0.7, "nonnegative"), ("Ron", "Ω", 1, "positive")),
    *_semiconductor("MOSFET", "Q",
                    ("Vth", "V", 2.5, "nonnegative"), ("Ron", "Ω", 0.01, "positive"),
                    ("Goff", "S", 1e-8, "nonnegative"), pins=("D", "G", "S")),
    _component("Electrical.SemiconductorsAndConverters", "PChannelMOSFET", "PMOS",
               ("Vth", "V", -1.4), ("K", "A/V²", 2, "positive"),
               ("lambdaCh", "1/V", 0, "nonnegative"), ("Goff",
                                                       "S", 1e-10, "nonnegative"),
               pins=("D", "G", "S")),
    _component("Electrical.SemiconductorsAndConverters", "NChannelJFET", "NJFET",
               ("Vth", "V", -2.3), ("beta", "A/V²", 6.2e-4, "positive"),
               ("lambdaCh", "1/V", 0.003, "nonnegative"), ("Is",
                                                           "A", 5e-10, "nonnegative"),
               ("Tj", "K", 298.15, "positive"), pins=("D", "G", "S")),
    _component("Electrical.SemiconductorsAndConverters", "PChannelJFET", "PJFET",
               ("Vth", "V", 2), ("beta", "A/V²", 1e-4, "positive"),
               ("lambdaCh", "1/V", 0, "nonnegative"), ("Is",
                                                       "A", 1e-14, "nonnegative"),
               ("Tj", "K", 298.15, "positive"), pins=("D", "G", "S")),
    *_semiconductor("IGBT", "IGBT",
                    ("Vth", "V", 6, "nonnegative"), ("Goff",
                                                     "S", 1e-5, "nonnegative"),
                    pins=("C", "G", "E")),
    *_semiconductor("Thyristor", "Th",
                    ("VDRM", "V", 100, "positive"), ("VRRM", "V", 100, "positive"),
                    ("VTM", "V", 1.7, "positive"), ("IH", "A", 0.006, "positive"),
                    ("ITM", "A", 25, "positive"), ("VGT", "V", 0.7, "positive"),
                    ("IGT", "A", 0.005, "positive"), ("TON", "s", 1e-6, "positive"),
                    ("TOFF", "s", 15e-6, "positive"), ("Vt", "V", 0.04, "positive"),
                    ("Nbv", "", 0.74, "positive"), ("vRef", "V", 0.65, "positive"),
                    pins=("A", "G", "K")),
    _component("Electrical.Servomechanisms", "DCMotor", "Motor",
               ("R", "Ω", 10, "nonnegative"), ("L", "H", 0.2, "positive"),
               ("k", "N·m/A", 1), ("J", "kg·m²", 1, "positive")),
    _component("Electrical.Servomechanisms", "StepperMotor", "Stepper",
               ("Rs", "Ω", 5, "nonnegative"), ("L", "H", 0.005, "positive"),
               ("k", "N·m/A", 0.05, "nonnegative"), ("J", "kg·m²", 1e-5, "positive"),
               ("B", "N·m·s/rad", 0.001, "nonnegative"), ("stepAngle",
                                                          "rad", math.pi / 100, "positive"),
               pins=("ap", "an", "bp", "bn")),
    sensors.component(_component, "ElectricalSensor"),
    _component("ThreePhase.Basic", "GroundedNeutral",
               "GroundedNeutral", pins=("abc",)),
    _component("ThreePhase.Basic", "PhasePermute", "PhasePermute",
               ("order", "", 231, "phaseOrder"), pins=("abc", "out")),
    _component("ThreePhase.Basic", "PhaseSplitter",
               "PhaseSplitter", pins=("abc",)),
    *power.components(_component),
    _component("ThreePhase.Electromechanical", "PMSM", "PMSM",
               ("N", "", 6, "positiveInteger"), ("psiM", "Wb", 0.03, "nonnegative"),
               ("Ld", "H", 0.00022, "positive"), ("Lq", "H", 0.00022, "positive"),
               ("L0", "H", 0.00016, "positive"), ("Rs", "Ω", 0.013, "nonnegative"),
               ("J", "kg·m²", 0.01, "nonnegative"), ("B",
                                                     "N·m·s/rad", 0, "nonnegative"),
               ("theta0", "rad", 0), pins=("abc", "n")),
    _component("ThreePhase.Electromechanical", "BLDC", "BLDC",
               ("N", "", 2, "positiveInteger"), ("Rs", "Ω", 0.5, "nonnegative"),
               ("L", "H", 0.001, "positive"), ("k", "N·m/A", 0.05, "nonnegative"),
               ("J", "kg·m²", 0.0002, "positive"), ("B",
                                                    "N·m·s/rad", 0.0002, "nonnegative"),
               ("theta0", "rad", 0), pins=("abc", "n")),
    _component("ThreePhase.Electromechanical", "InductionMotor", "IM",
               ("N", "", 2, "positiveInteger"), ("Rs", "Ω", 1.2, "nonnegative"),
               ("Rr", "Ω", 1, "positive"), ("Lls", "H", 0.005, "positive"),
               ("Llr", "H", 0.005, "positive"), ("Lm", "H", 0.12, "positive"),
               ("J", "kg·m²", 0.01, "nonnegative"), ("B",
                                                     "N·m·s/rad", 0.001, "nonnegative"),
               pins=("abc", "n")),
    sensors.component(_component, "ThreePhaseSensor"),
    _component("Thermal.HeatTransfer.Sources",
               "TemperatureSource", "Tsrc", ("T0", "K", 293.15)),
    _component("Thermal.HeatTransfer.Sources",
               "HeatFlowRateSource", "Qsrc", ("Q0", "W", 1)),
    _component("Thermal.HeatTransfer.Components", "ConductiveHeatTransfer", "Cond",
               ("k", "W/(m·K)", 1, "positive"), ("A", "m²", 1, "positive"),
               ("L", "m", 1, "positive")),
    _component("Thermal.HeatTransfer.Components", "ConvectiveHeatTransfer", "Conv",
               ("h", "W/(m²·K)", 1, "positive"), ("A", "m²", 1, "positive")),
    _component("Thermal.HeatTransfer.Components", "RadiativeHeatTransfer", "Rad",
               ("epsilon", "", 1, "epsilon"), ("A", "m²", 1, "positive")),
    _component("Thermal.HeatTransfer.Components",
               "PerfectInsulator", "Ins", pins=("p",)),
    _component("Thermal.HeatTransfer.Components", "ThermalMass", "Mass",
               ("m", "kg", 1, "positive"), ("c", "J/(kg·K)", 1, "positive"), pins=("p",)),
    _component("Thermal.HeatTransfer.Components", "ThermalResistance", "Rth",
               ("R", "K/W", 1, "positive")),
    _component("Thermal.HeatTransfer.Components",
               "ThermalReference", "Tref", pins=("p",)),
    sensors.component(_component, "ThermalSensor"),
    _component("Mechanics.Translational.Components",
               "Mass", "M", ("m", "kg", 1, "positive")),
    _component("Mechanics.Translational.Components", "TranslationalSpring", "Spring",
               ("k", "N/m", 10, "positive"), ("s0", "m", 0)),
    _component("Mechanics.Translational.Components", "TranslationalDamper", "Damp",
               ("d", "N·s/m", 1, "nonnegative")),
    _component("Mechanics.Translational.Components", "NonlinearTranslationalSpring", "NLSpring",
               *nonlinear_mechanics.parameters("NonlinearTranslationalSpring")),
    _component("Mechanics.Translational.Components", "NonlinearTranslationalDamper", "NLDamp",
               *nonlinear_mechanics.parameters("NonlinearTranslationalDamper")),
    _component("Mechanics.Translational.Components", "TranslationalInerter", "Inerter",
               ("b", "kg", 1, "positive")),
    _component("Mechanics.Translational.Constraints",
               "TranslationalReference", "Ref", pins=("p",)),
    _component("Mechanics.Translational.Constraints",
               "TranslationalFreeEnd", "Free", pins=("p",)),
    _component("Mechanics.Translational.Constraints", "TranslationalHardStop", "Stop",
               ("lower", "m", -1), ("upper", "m", 1),
               ("k", "N/m", 1000, "positive"), ("d", "N·s/m", 10, "nonnegative")),
    _component("Mechanics.Translational.Constraints", "TranslationalFriction", "Fric",
               ("Fc", "N", 1, "nonnegative"), ("vSmall", "m/s", 0.01, "positive")),
    _component("Mechanics.Translational.Sources",
               "ForceSource", "F", ("F", "N", 1)),
    _component("Mechanics.Translational.Sources",
               "TranslationalVelocitySource", "Vel", ("v0", "m/s", 1)),
    multibody.interface(_component, "Translational"),
    sensors.component(_component, "TranslationalSensor"),
    _component("Mechanics.Rotational.Components", "Inertia",
               "J", ("J", "kg·m²", 1, "positive")),
    _component("Mechanics.Rotational.Components", "RotationalSpring", "RSpring",
               ("k", "N·m/rad", 10, "positive"), ("phi0", "rad", 0)),
    _component("Mechanics.Rotational.Components", "RotationalDamper", "RDamp",
               ("d", "N·m·s/rad", 1, "nonnegative")),
    _component("Mechanics.Rotational.Components", "NonlinearRotationalSpring", "NLRSpring",
               *nonlinear_mechanics.parameters("NonlinearRotationalSpring")),
    _component("Mechanics.Rotational.Components", "NonlinearRotationalDamper", "NLRDamp",
               *nonlinear_mechanics.parameters("NonlinearRotationalDamper")),
    _component("Mechanics.Rotational.Components", "RotationalInerter", "RInerter",
               ("b", "kg·m²", 1, "positive")),
    _component("Mechanics.Rotational.Driveline", "FrictionClutch", "Clutch",
               ("tK", "N·m", 10, "nonnegative"), ("tP", "N·m", 15, "nonnegative"),
               ("tM", "N·m", -15, "nonpositive"), ("wTol", "rad/s", .001, "positive"),
               ("unidirectional", "", 0,
                "directionality"), ("initialLocked", "", 0, "initialLock"),
               measurements={"S": "rad/s", "M": "", "lossPower": "W"}),
    _component("Mechanics.Rotational.Driveline", "TorqueConverter", "Converter",
               *torque_converter.parameters(),
               measurements={"wI": "rad/s", "wT": "rad/s", "tauT": "N·m",
                             "speedRatio": "", "torqueRatio": "", "lossPower": "W"}),
    _component("Mechanics.Rotational.Driveline", "VariableRatioTransmission", "Transmission",
               ("ratio", "", 1), ("reverse", "", 0, "reverse"),
               ("kp", "N·m/rad", 5e5, "positive"), ("kv",
                                                    "N·m·s/rad", 200, "positive"),
               ("ratioThreshold", "", .01, "positive"), ("losses", "", 0, "losses"),
               ("efficiency", "", .8, "fraction"), ("powerThreshold",
                                                    "W", .001, "positive"),
               ("muB", "N·m·s/rad", 0, "nonnegative"), ("muF",
                                                        "N·m·s/rad", 0, "nonnegative"),
               measurements={"wB": "rad/s", "wF": "rad/s", "tauF": "N·m", "twist": "rad", "lossPower": "W"}),
    *gears.components(_component),
    *linear_drives.components(_component),
    _component("Mechanics.Rotational.Driveline", "GenericEngine", "Engine",
               *generic_engine.parameters(), pins=DRIVELINE_PINS["GenericEngine"],
               measurements=generic_engine.MEASUREMENTS),
    _component("Mechanics.Rotational.Constraints",
               "RotationalReference", "RRef", pins=("p",)),
    _component("Mechanics.Rotational.Constraints",
               "RotationalFreeEnd", "RFree", pins=("p",)),
    _component("Mechanics.Rotational.Constraints", "RotationalHardStop", "RStop",
               ("lower", "rad", -1), ("upper", "rad", 1),
               ("k", "N·m/rad", 1000, "positive"), ("d", "N·m·s/rad", 10, "nonnegative")),
    _component("Mechanics.Rotational.Constraints", "RotationalFriction", "RFric",
               ("tauC", "N·m", 1, "nonnegative"), ("wSmall", "rad/s", 0.01, "positive")),
    _component("Mechanics.Rotational.Sources",
               "TorqueSource", "Torque", ("tau0", "N·m", 1)),
    _component("Mechanics.Rotational.Sources",
               "AngularVelocitySource", "Omega", ("w0", "rad/s", 1)),
    multibody.interface(_component, "Rotational"),
    sensors.component(_component, "RotationalSensor"),
    *multibody.components(_component),
    sensors.component(_component, "MultiBodySensor"),
    *liquid.components(_component),
    sensors.component(_component, "IsothermalLiquidSensor"),
    *thermal_liquid.components(_component),
    sensors.component(_component, "ThermalLiquidSensor"),
    *two_phase.components(_component),
    sensors.component(_component, "TwoPhaseFluidSensor"),
    *gas.components(_component),
]

COMPONENTS = {entry["type"]: entry for entry in CATALOG}

# These editor blocks have no physical equations. Subsystem pins come from
# the Ports in its diagram, whose domains are determined per instance.
PORT = {
    "type": "Port", "prefix": "Port", "modelicaClass": "Modelica.Blocks.Routing.Port",
    "pins": ["p"], "pinDomains": {}, "initial": {}, "parameters": [],
}
SUBSYSTEM = {
    "type": "Subsystem", "prefix": "Subsystem", "modelicaClass": "Modelica.Blocks.Subsystems.Subsystem",
    "pins": [], "pinDomains": {}, "initial": {}, "parameters": [],
}

_PARAMETERS = {
    component["type"]: {p["name"]: p.get(
        "validation") for p in component["parameters"]}
    for component in CATALOG
}

_INITIAL_LABELS = {
    "v": "server.initialVoltage", "i": "server.initialCurrent",
    "T": "server.initialTemperature", "Q_flow": "server.initialHeatFlow",
    "s": "server.initialPosition", "f": "server.initialForce",
    "phi": "server.initialAngle", "w": "server.initialAngularVelocity", "tau": "server.initialTorque",
}

# For constant sources the imposed branch variable is also a writable setpoint.
WRITE_ALIASES = {"ConstantVoltage": "v", "ConstantCurrent": "i"}

# Ordinary identifiers and reserved words for block names.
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


def block_parameters(block):
    """Apply catalog defaults to older diagrams without changing their saved fields."""
    return {p["name"]: block["parameters"].get(p["name"], p["default"])
            for p in COMPONENTS[block["type"]]["parameters"]}


def validate_parameters(kind, name, params, *, two_phase_fluid="Water"):
    if not isinstance(kind, str) or kind not in _PARAMETERS:
        raise ValueError(tr("server.blockType", name=name))
    # Some version 1 diagrams predate these parameters.
    optional = _DELAY_KEYS if kind in _DRIVES else set()
    if kind == "ThreePhaseSensor":
        optional = {"movingAverageTime"}
    elif kind == "Body":
        optional = {"contactShape"}
    elif kind == "ContactForce":
        optional = {"v_static", "mu_static", "mu_stribeck", "viscous"}
    elif kind == "FlexibleBeam":
        optional = {"initialStraightA", "initialStraightB", "initialRotations", "initialStrains",
                    "displayWidth", "displayThickness"}
    elif kind in tire.SPATIAL or kind in tire.ROTATIONAL:
        optional = {"relaxationX", "relaxationY",
                    "camberStiffness"} & _PARAMETERS[kind].keys()
    elif kind == "HydraulicDiscBrake":
        optional = optional | {"staticFrictionRatio"}
    check_fields(params, _PARAMETERS[kind].keys() - optional, tr("server.parameters", name=name),
                 optional=optional)
    if kind == "BatteryCell":
        battery.validate_tables(name, params)
    for key, value in params.items():
        if _PARAMETERS[kind][key] in _TABLE_RULES:
            continue
        validate_parameter(kind, name, key, value,
                           two_phase_fluid=two_phase_fluid)
    if kind in magnetics.MODELS:
        magnetics.validate(name, params)
    if kind in gears.MODELS:
        gears.validate(kind, name, params)
    if kind in linear_drives.MODELS:
        linear_drives.validate(kind, name, params)
    if kind in nonlinear_mechanics.MODELS:
        nonlinear_mechanics.validate(kind, name, params)
    if kind == "GenericEngine":
        generic_engine.validate(name, params)
    if kind == "TorqueConverter":
        torque_converter.validate(name, params)
    if kind == "FrictionClutch":
        validate_clutch(name, params["tK"], params["tP"],
                        params["tM"], params["unidirectional"])
    if kind in power.MEASUREMENTS:
        power.validate(kind, name, params)
    if kind in liquid.BOUNDS:
        liquid.validate_bounds(
            kind, name, *(params[k] for k in liquid.BOUNDS[kind]))
    if kind in HARD_STOPS:
        validate_stop_bounds(name, params["lower"], params["upper"])
    if kind == "TriangleGenerator":
        validate_voltage_limits(name, params["Vmin"], params["Vmax"])
    if kind == "Comparator":
        validate_comparator_voltages(
            name, params["Vns"], params["Vref"], params["Vps"])
    if kind == "DCDCConverter":
        validate_dc_losses(
            name, params["ratedPower"], params["efficiency"], params["fixedLoss"])
    if electrical_model(kind) == "ZenerDiode":
        validate_zener(name, *(params[key] for key in ZENER_LIMIT_KEYS))
    if electrical_model(kind) == "Thyristor":
        validate_gate_voltages(name, params["vRef"], params["VGT"])
    if kind in multibody.VARIABLES or kind in multibody.INTERFACES or kind in gas.FRAME_INPUTS:
        multibody.validate_geometry(kind, name, params)


def validate_clutch(name, kinetic, upper, lower, one_way):
    if upper < kinetic or (not one_way and lower > -kinetic):
        raise ValueError(tr("server.clutchLimits", name=name))


def validate_stop_bounds(name, lower, upper):
    if lower >= upper:
        raise ValueError(tr("server.hardStopBounds", name=name))


def validate_voltage_limits(name, lower, upper):
    if lower >= upper:
        raise ValueError(tr("server.voltageLimits", name=name))


def validate_comparator_voltages(name, negative, reference, positive):
    if negative >= positive or not negative <= reference <= positive:
        raise ValueError(tr("server.comparatorVoltages", name=name))


def validate_dc_losses(name, rated_power, efficiency, fixed_loss):
    if efficiency > rated_power / (rated_power + fixed_loss):
        raise ValueError(tr("server.dcRatedLoss", name=name))


ZENER_LIMIT_KEYS = ("VZ", "IZ", "ZZ", "SZ", "Tj", "Goff")


def validate_zener(name, vz, iz, zz, sz, temperature, leakage):
    # The leakage and breakdown lines must intersect between zero and the test voltage.
    voltage = vz + sz * (temperature - 298.15)
    if not (math.isfinite(voltage) and voltage > iz * zz and iz > leakage * voltage):
        raise ValueError(tr("server.zenerKnee", name=name))


def validate_gate_voltages(name, reference, trigger):
    if reference >= trigger:
        raise ValueError(tr("server.gateVoltages", name=name))


def validate_parameter(kind, name, key, value, *, two_phase_fluid="Water"):
    """Apply the same limits on save and on controller writes."""
    check_number(value, tr("server.parameter", name=name, field=key))
    rule = _PARAMETERS[kind][key]
    if electrical_model(kind) == "Thyristor" and key == "VTM" and value <= 0.7:
        raise ValueError(tr("server.thyristorVoltage", name=name))
    if kind in ("GasCompressor", "DCDCConverter", "VariableRatioTransmission") and key == "efficiency" and value <= 0:
        raise ValueError(tr("server.positiveParameter", name=name, field=key))
    if rule in _MECHANICAL_OPTIONS and value not in _MECHANICAL_OPTIONS[rule]:
        raise ValueError(tr("server.mechanicalOption", name=name, field=key,
                            options=", ".join(map(str, _MECHANICAL_OPTIONS[rule]))))
    if rule == "twoPhasePressure" and two_phase_fluid is not None:
        check_pressure(two_phase_fluid, value)
    if rule == "rgb" and (not 0 <= value <= 255 or int(value) != value):
        raise ValueError(tr("server.rgbChannel", name=name, key=key))
    if rule == "shape" and value not in multibody.SHAPES:
        raise ValueError(tr("server.shapeCode", name=name))
    if rule == "contactShape" and value not in (0, 1, 2):
        raise ValueError(tr("server.contactShapeCode", name=name))
    if rule == "control" and value not in (0, 1):
        raise ValueError(tr("server.switchControl", name=name))
    if rule == "directionality" and value not in (0, 1):
        raise ValueError(tr("server.directionality", name=name))
    if rule == "initialLock" and value not in (0, 1):
        raise ValueError(tr("server.initialLock", name=name))
    if rule == "nonpositive" and value > 0:
        raise ValueError(
            tr("server.nonpositiveParameter", name=name, field=key))
    if rule == "epsilon" and not 0 <= value <= 1:
        raise ValueError(tr("server.emissivity", name=name))
    if rule == "duty" and not 0 <= value <= 1:
        raise ValueError(tr("server.duty", name=name))
    if rule in ("fraction", "signedFraction"):
        liquid.validate_fraction(
            name, key, value, signed=rule == "signedFraction")
    if rule == "delaySteps" and (type(value) is not int or value < 0):
        raise ValueError(tr("server.delaySteps", name=name))
    if rule == "coreMode" and value not in (0, 1, 2):
        raise ValueError(tr("server.coreMode", name=name))
    if rule in power.OPTIONS and value not in power.OPTIONS[rule]:
        raise ValueError(tr("server.powerOption", name=name, field=key))
    if rule == "lineSections" and (int(value) != value or not 1 <= value <= 32):
        raise ValueError(tr("server.lineSections", name=name))
    if rule == "beamElements" and (int(value) != value or not 1 <= value <= 64):
        raise ValueError(tr("server.beamElements", name=name))
    if rule == "tensionOnly" and value not in (0, 1):
        raise ValueError(tr("server.beamTensionOnly", name=name))
    if rule == "phaseOrder" and value not in (123, 132, 213, 231, 312, 321):
        raise ValueError(tr("server.phaseOrder", name=name))
    if rule == "positiveInteger" and (value <= 0 or int(value) != value):
        raise ValueError(
            tr("server.positiveIntegerParameter", name=name, field=key))
    if rule == "nonnegativeInteger" and (value < 0 or int(value) != value):
        raise ValueError(
            tr("server.nonnegativeIntegerParameter", name=name, field=key))
    if rule == "nonnegative" and value < 0:
        raise ValueError(
            tr("server.nonnegativeParameter", name=name, field=key))
    if rule == "atLeastOne" and value < 1:
        raise ValueError(
            tr("server.atLeastOneParameter", name=name, field=key))
    if rule in ("positive", "twoPhasePressure") and value <= 0:
        raise ValueError(tr("server.positiveParameter", name=name, field=key))


def _validate_initial(block, component):
    name, initial = block["name"], block.get("initial", {})
    allowed = component["initial"].keys()
    if allowed == {"v", "i"}:
        # Version 1 electrical blocks specify both values or omit initial.
        check_fields(initial, allowed, tr("server.initialValues", name=name))
    elif not isinstance(initial, dict) or not initial.keys() <= allowed:
        keys = tr("server.listSeparator").join(allowed)
        raise ValueError(tr("server.initialFields", name=name, keys=keys))
    model = electrical_model(block["type"])
    for key, value in initial.items():
        if model in gas.STORAGE:
            check_number(value, tr("server.initialField", name=name, key=key))
            gas.validate_initial(name, key, value)
            continue
        if model in two_phase.STORAGE:
            check_number(value, tr("server.initialField", name=name, key=key))
            two_phase.validate_initial(name, key, value)
            continue
        if (model in liquid.SIGNALS or model in multibody.VARIABLES
                or model in power.RLC or model in magnetics.MODELS or model in CHANNEL_SIGNALS
                or model in ("Transformer", "DCDCConverter", "Thyristor", "BatteryCell")
                or key in AC_MOTOR_STATES.get(model, ())):
            check_number(value, tr("server.initialField", name=name, key=key))
            continue
        label = "server.initialVelocity" if key == "v" and "s" in allowed else _INITIAL_LABELS[
            key]
        check_number(value, tr(label, name=name))
    if "qw" in allowed:
        multibody.quaternion(component["initial"] | initial, name)
    if model == "BatteryCell" and "soc" in initial:
        liquid.validate_fraction(name, "soc", initial["soc"], signed=False)
    if (model in ("ThermalMass", "BatteryCell") or model in thermal_liquid.STORAGE) and initial.get("T", 0) < 0:
        raise ValueError(tr("server.absoluteTemperature", name=name))
    if model in liquid.SIGNALS:
        liquid.validate_initial(
            model, name, block["parameters"], component["initial"] | initial)


def write_parameter(kind, key):
    """Resolve a controller Write signal to the parameter it actually updates."""
    return key.upper() if key == WRITE_ALIASES.get(kind) else key


def _validate_controller(block):
    name, kind = block["name"], block["type"]
    alias = WRITE_ALIASES.get(kind)
    options = block["controller"]
    if not isinstance(options, dict) or not options.keys() <= {"read", "write"}:
        raise ValueError(tr("server.controllerKeys", name=name))
    parameters = set() if kind in THREE_PHASE_ROUTING else {
        k for k, rule in _PARAMETERS[kind].items() if rule not in _TABLE_RULES and rule not in nonlinear_mechanics.OPTIONS}
    for direction, keys in options.items():
        if direction == "read":
            allowed = parameters | set(
                multibody.signal_keys(COMPONENTS[kind]["initial"]))
            allowed.update(AC_MOTOR_MEASUREMENTS.get(kind, ()))
            allowed.update(COMPONENTS[kind].get("measurements", ()))
        elif kind in _DRIVELINE_WRITABLE:
            allowed = _DRIVELINE_WRITABLE[kind]
        elif kind in sensors.SPECS:
            allowed = set()
        elif kind == "FrictionClutch":
            allowed = parameters - {"unidirectional", "initialLocked"}
        elif kind == "VariableRatioTransmission":
            allowed = parameters - {"reverse", "losses"}
        elif kind in magnetics.MODELS:
            # The curve type and the presence of a secondary leakage state are structural.
            allowed = parameters - {"coreMode", "L2"}
        elif kind in liquid.SIGNALS and kind not in liquid.BRIDGES:
            # A valve's timeConstant is a physical spool parameter.
            allowed = parameters
        elif kind in power.MEASUREMENTS:
            allowed = {
                "V", "f", "phase"} if kind == power.SOURCE and not block["parameters"]["steadyState"] else set()
        elif kind == "JetForce":
            allowed = {"area", "intakeDrag"}
        elif "multibody" in COMPONENTS[kind]["pinDomains"].values():
            allowed = set(multibody.LOAD_FIELDS.get(kind, ()))
        else:
            allowed = parameters - _DELAY_KEYS
            if alias:
                allowed.add(alias)
        if (not isinstance(keys, list) or any(not isinstance(k, str) or k not in allowed for k in keys)
                or len(keys) != len(set(keys))):
            signals = tr("server.listSeparator").join(
                sorted(allowed)) or tr("server.none")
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
    if not block_pins[block]:
        raise ValueError(tr("server.noPorts"))
    if not isinstance(pin, str) or pin not in block_pins[block]:
        pins = tr("server.orSeparator").join(block_pins[block])
        raise ValueError(tr("server.invalidPin", pins=pins))
    return block, pin


def _validate_block(block, used_ids, names, fluid):
    kind = block.get("type") if isinstance(block, dict) else None
    required = {"id", "type", "name", "x", "y", "rotation", "parameters"}
    flags = {"flipped", "commented"}
    if kind == "Subsystem":
        # Automatic sizing omits both dimensions. A resized box stores both.
        size = {"width", "height"} if "width" in block or "height" in block else set()
        check_fields(block, required | {"diagram"} | size, tr(
            "server.block"), optional=flags | {"library"})
        if "library" in block:
            check_library_name(block["library"])
        for field in size:
            check_number(block[field], tr(
                "server.parameter", name=block["name"], field=field))
            if block[field] <= 0:
                raise ValueError(tr("server.positiveParameter",
                                 name=block["name"], field=field))
    elif kind == "Port":
        check_fields(block, required, tr("server.block"),
                     optional=flags | {"domain"})
    else:
        if kind in ("Body", "FlexibleBeam"):
            flags.add("visible")
        if kind == "Body":
            flags.add("mesh")
        check_fields(block, required, tr("server.block"),
                     optional=flags | {"initial", "controller"})
    if type(block.get("flipped", False)) is not bool:
        raise ValueError(tr("server.flipped"))
    if type(block.get("commented", False)) is not bool:
        raise ValueError(tr("server.commented"))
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
    if kind in ("Subsystem", "Port"):
        check_fields(block["parameters"], set(),
                     tr("server.parameters", name=name))
        return
    validate_parameters(kind, name, block["parameters"], two_phase_fluid=fluid)
    if type(block.get("visible", True)) is not bool:
        raise ValueError(tr("server.bodyVisible", name=name))
    if kind == "Body":
        if block["parameters"]["shape"] == 3:
            mesh_key(block.get("mesh"))
        elif "mesh" in block:
            raise ValueError(tr("server.meshShape", name=name))
    if "controller" in block:
        _validate_controller(block)
    if "initial" in block or kind in liquid.SIGNALS:
        _validate_initial(block, COMPONENTS[kind])


def _validate_level(data, used_ids, *, root=False, fluid=None):
    """Validate local wires and expose only this level's Ports to its parent."""
    required = {"version", "blocks", "connections"}
    if root:
        required.add("settings")
    check_fields(data, required, tr("server.diagram"),
                 optional={"controller_code", "camera", "waveforms"} if root else set())
    if type(data["version"]) is not int or data["version"] != 1:
        raise ValueError(tr("server.diagramVersion"))
    if not isinstance(data["blocks"], list) or not isinstance(data["connections"], list):
        raise ValueError(tr("server.diagramArrays"))
    if root:
        validate_settings(data["settings"])
        fluid = data["settings"].get("two_phase_fluid", "Water")
        if "camera" in data:
            validate_camera(data["camera"])
        if "waveforms" in data:
            validate_waveforms(data["waveforms"])
    if "controller_code" in data:
        _validate_controller_code(controller_body(data))

    # Connections use project-wide IDs. Names only identify siblings.
    names = set()
    block_pins = {}
    exposed = {}
    for block in data["blocks"]:
        # A standalone library or inactive subtree has no working fluid.
        active_fluid = None if isinstance(
            block, dict) and block.get("commented") else fluid
        _validate_block(block, used_ids, names, active_fluid)
        if block["type"] == "Subsystem":
            pins = _validate_level(
                block["diagram"], used_ids, fluid=active_fluid)
        elif block["type"] == "Port":
            if root:
                raise ValueError(tr("server.portOutside"))
            if "domain" in block and (not isinstance(block["domain"], str) or block["domain"] not in VARIABLE_UNITS):
                raise ValueError(tr("server.portDomain"))
            exposed[block["id"]] = block.get("domain")
            pins = {"p": block.get("domain")}
        else:
            pins = COMPONENTS[block["type"]]["pinDomains"]
        block_pins[block["id"]] = pins

    _validate_connections(data["connections"], block_pins, used_ids)
    return exposed


def _validate_connections(connections, block_pins, used_ids):
    links = set()
    for wire in connections:
        check_fields(wire, {"id", "from", "to"}, tr(
            "server.wire"), optional={"points"})
        _check_id(wire["id"], used_ids)
        # Modelica connect(a, b) and connect(b, a) describe the same link.
        link = frozenset(_endpoint(wire[key], block_pins)
                         for key in ("from", "to"))
        if len(link) == 1:
            raise ValueError(tr("server.samePin"))
        domains = {block_pins[block][pin] for block, pin in link}
        # A chain of unassigned Ports has no physical domain until its first
        # typed connection. A typed/untyped boundary must never be saved.
        if None in domains and len(domains) > 1:
            raise ValueError(tr("server.portDomain"))
        if len(domains) != 1:
            categories = {"multibody": "MultiBody", "threePhase": "ThreePhase", liquid.DOMAIN: "IsothermalLiquid",
                          thermal_liquid.DOMAIN: "ThermalLiquid", two_phase.DOMAIN: "TwoPhaseFluid"}
            left, right = (tr("editor.category." + categories.get(d, d.title()))
                           for d in sorted(domains))
            raise ValueError(
                tr("server.incompatiblePins", left=left, right=right))
        if link in links:
            raise ValueError(tr("server.duplicateWire"))
        links.add(link)
        points = wire.get("points", [])
        if not isinstance(points, list):
            raise ValueError(tr("server.wirePoints"))
        for point in points:
            check_fields(point, {"x", "y"}, tr("server.waypoint"))
            _position(point, tr("server.waypoint"))


def validate_diagram(data: object) -> dict:
    """Return a validated diagram unchanged, or raise ValueError."""
    _validate_level(data, set(), root=True)
    if data["settings"].get("thermal_liquid_fluid", "ConstantWater") != "ConstantWater":
        for block in physical_blocks(data):
            if block["type"] == "TLPipe" and any(
                "viscosity" in keys for keys in block.get("controller", {}).values()
            ):
                raise ValueError(
                    tr("server.thermalLiquidViscosity", name=block["name"]))
    if any("diagram" in b for b in data["blocks"]):
        # Imported diagrams may include several expanded copies of one definition.
        split_diagram(data)
    return data


def validate_subsystem(data: object) -> dict:
    """Check a project-local definition, allowing Port blocks at its boundary."""
    _validate_level(data, set())
    split_diagram(data)
    return data


def active_blocks(diagram):
    """Include routing blocks, but never enter a commented subsystem."""
    return [block for block in diagram["blocks"] if not block.get("commented")]


def physical_blocks(diagram, prefix=""):
    """Yield physical components with their qualified names, leaving the JSON local."""
    for block in active_blocks(diagram):
        if block["type"] == "Subsystem":
            yield from physical_blocks(block["diagram"], prefix + block["name"] + ".")
        elif block["type"] != "Port":
            yield {**block, "name": prefix + block["name"]} if prefix else block


def python_paths(diagram):
    """Map qualified diagram names to safe attribute paths in generated Python."""
    paths = {}

    def visit(level, prefix, attributes):
        blocks = active_blocks(level)
        used = {b["name"] for b in blocks}
        for block in blocks:
            name = field = block["name"]
            if keyword.iskeyword(field) or field.startswith("__") or field == "_field":
                field = "_Block_" + field
                while field in used:
                    field = "_Block_" + field
                used.add(field)
            paths[prefix + name] = attributes + field
            if block["type"] == "Subsystem":
                visit(block["diagram"], prefix + name +
                      ".", attributes + field + ".")

    visit(diagram, "", "")
    return paths
