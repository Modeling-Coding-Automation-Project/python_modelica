"""Isothermal liquid components, gauge pressures and inward volume flows."""

from ..i18n import tr


DOMAIN = "isothermalLiquid"
FLANGES = {
    **dict.fromkeys(("FluidPower2MechTrans", "AirChamber", "DoubleActingCylinder", "CylinderCushion"),
                    "translational"),
    **dict.fromkeys(("FluidPower2MechRotConst", "ConstantDisplacementPump",
                     "PCLSPump", "PCLSPumpSignalControlled",
                     "HydraulicMotor", "HydrodynamicRotor", "MechanicalPumpLosses", "HydraulicDiscBrake"), "rotational"),
}
_FOUR = ("P", "T", "A", "B")
_SIX = ("P1", "T1", "P2", "T2", "A", "B")
_SECTION = ("P1in", "P1out", "P2in", "P2out", "T2in", "T2out", "A", "B")
DIRECTIONAL = {
    "V4_3CC": _FOUR,
    "V4_3CCRegenerative": _FOUR,
    "V4_3CCLSHydAntiCavitation": (*_FOUR, "LS"),
    "V4_3OC": _FOUR,
    "V4_3OCFloat": _FOUR,
    "V4_3Float": _FOUR,
    "V4_3OCTandem": _FOUR,
    "V6_3CCLS": (*_SIX, "LS"),
    "V6_3OC": _SIX,
    "SV6_3OCParallel": _SECTION,
    "SV6_3OCSeries": _SECTION,
    "SV6_3OCTandem": _SECTION,
    "SV6_3CCParallel": ("P1in", "P1out", "T2in", "T2out", "A", "B", "LSin", "LSout", "LSin1", "LSout1"),
}


def _specs():
    # Each entry specifies the library group, block, name prefix, fluid ports
    # and SI parameters. Mechanical flanges are appended after fluid ports.
    a, ab, abc, ab_ls = ("A",), ("A", "B"), ("A", "B", "C"), ("A", "B", "LS")
    pressure = ("pressure", "Pa", 1e6)
    flow_rate = ("flowRate", "m³/s", 1e-4)
    yield "Sources", "ConstPressureSource", "Psrc", a, (pressure,)
    yield "Sources", "ConstVolumeSource", "Qvol", ab, (flow_rate,)

    pipe = (("D", "m", .01, "positive"), ("L", "m", 1, "positive"))
    friction = (*pipe, ("roughness", "m", 2.5e-5, "nonnegative"))
    diameter_change = (("D_a", "m", .01, "positive"),
                       ("D_b", "m", .02, "positive"))
    q_nom = ("q_nom", "m³/s", .001, "positive")
    rated = (q_nom, ("dp_nom", "Pa", 1e6, "positive"))
    opening = ("opening", "", 1, "fraction")
    yield "Basic", "GenericPressureLoss", "Loss", ab, (
        *diameter_change, ("zeta1", "", 1, "positive"), ("zeta2", "", 1, "positive"))
    yield "Basic", "LaminarRestriction", "Lam", ab, (*pipe, opening)
    yield "Basic", "SharpEdgedOrifice", "Orifice", ab, (
        ("D", "m", .005, "positive"), ("Cd", "", .62, "positive"),
        opening, ("reverseRatio", "", 1, "fraction"))
    yield "Basic", "SuddenExpansion", "Expansion", ab, diameter_change
    yield "Basic", "WallFriction", "Wall", ab, friction

    # Fractional increase in enclosed volume per pascal due to wall elasticity.
    wall = ("wallCompliance", "1/Pa", 0, "nonnegative")
    chamber = (("V", "m³", .001, "positive"), wall)
    yield "Lines", "Line", "Pipe", ab, (*friction, wall)
    yield "Lines", "LineNoVolume", "PipeNV", ab, friction
    yield "Lines", "NJunction", "Junction", abc, chamber

    atmospheric = ("pressure", "Pa", 0)
    tank = (atmospheric, ("Vmax", "m³", 1, "positive"))
    exponent = ("exponent", "", 1, "positive")
    yield "Volumes", "OpenTank", "OpenTank", a, (atmospheric,)
    yield "Volumes", "Tank", "Tank", a, (atmospheric,)
    yield "Volumes", "VolumeClosed", "Chamber", a, chamber
    yield "Volumes", "VolumeOpen", "Reservoir", a, tank
    yield "Volumes", "CircuitTank", "CircuitTank", ab, tank
    yield "Volumes", "Accumulator", "Acc", a, (
        ("gasVolume", "m³", .001, "positive"), ("precharge", "Pa", 1e6, "nonnegative"), exponent, wall)

    displacement = ("Dconst", "m³/rev", 2e-5)
    limits = (("Dmin", "m³/rev", 0), ("Dmax", "m³/rev", 2e-5, "positive"))
    margin = ("p_margin", "Pa", 1e6, "positive")
    leakage = ("leakage", "m³/(s·Pa)", 1e-12, "nonnegative")
    drag = ("d", "N·m·s/rad", .001, "nonnegative")
    yield "MotorsPumps", "FluidPower2MechRotConst", "RotPort", ab, (displacement,)
    yield "MotorsPumps", "ConstantDisplacementPump", "Pump", ab, (displacement, leakage, drag)
    yield "MotorsPumps", "PCLSPump", "LSPump", ab_ls, (*limits, margin, leakage, drag)
    yield "MotorsPumps", "PCLSPumpSignalControlled", "LSSignalPump", ab, (
        *limits, margin, ("p_meas", "Pa", 0), leakage, drag)
    yield "MotorsPumps", "HydraulicMotor", "HydMotor", ab, ((*displacement, "positive"), leakage, drag)
    yield "MotorsPumps", "HydrodynamicRotor", "Impeller", ab, (
        ("deltaL", "m²/s", 1), ("R", "Pa·s/m³", 1e6, "positive"))
    yield "MotorsPumps", "MechanicalPumpLosses", "PumpLoss", (), (
        ("tauC", "N·m", .1, "nonnegative"), drag, ("wSmall", "rad/s", .1, "positive"))

    area = ("A_piston", "m²", .002, "positive")
    yield "Brakes", "HydraulicDiscBrake", "Brake", a, (
        area, ("mu", "", .4, "nonnegative"), ("staticFrictionRatio",
                                              "", 1.0, "atLeastOne"),
        ("effectiveRadius", "m", .125, "positive"), ("wSmall", "rad/s", .5, "positive"),
        ("V", "m³", 2e-5, "positive"), wall)

    dead = ("deadVolume", "m³", .0001, "positive")
    yield "Cylinders", "FluidPower2MechTrans", "Piston", a, (area, dead, wall)
    yield "Cylinders", "AirChamber", "Air", (), (
        area, ("p_precharge", "Pa", 1e6, "nonnegative"), ("V_precharge", "m³", .001, "positive"), exponent)
    yield "Cylinders", "DoubleActingCylinder", "Cylinder", ab, (
        ("boreDiameter", "m", .05, "positive"), ("rodDiameter", "m", .01, "nonnegative"),
        ("strokeLength", "m", .1, "positive"), dead, wall,
        ("pistonMass", "kg", 1, "positive"), ("damping", "N·s/m", 100, "nonnegative"),
        ("stopStiffness", "N/m", 1e6, "positive"), ("stopDamping", "N·s/m", 1000, "nonnegative"), leakage)
    yield "Cylinders", "CylinderCushion", "Cushion", ab, (
        *rated, ("cushionLength", "m", .01, "positive"), ("minOpening", "", .01, "fraction"))

    spring = (("dp_open", "Pa", 1.05e7, "positive"),
              ("dp_crack", "Pa", 1e7, "positive"))
    response = ("timeConstant", "s", .01, "positive")
    yield "Valves", "CheckValve", "Check", ab, (
        q_nom, ("dp_open", "Pa", 6000, "positive"), ("dp_crack", "Pa", 0, "nonnegative"))
    yield "Valves", "ReliefValve", "Relief", ab, (q_nom, *spring)
    yield "Valves", "OpenCircuit", "Blocked", ab, ()
    yield "Valves", "ShuttleValve", "Shuttle", abc, rated
    yield "Valves", "Anticavitation_ReliefValve", "AntiCav", ab, (
        q_nom, *spring, ("dp_check", "Pa", 6000, "positive"))
    yield "Valves", "PostPCValve", "PostPC", ab_ls, (*rated, margin)
    yield "Valves", "CounterbalanceValve", "CBV", ab_ls, (
        *rated, *spring, ("pilotRatio", "", 3, "positive"), response)

    for kind, ports in DIRECTIONAL.items():
        params = (*rated, ("control", "", 0, "signedFraction"), response)
        if "LS" in kind or "LSin" in ports:
            params += (("dp_relief", "Pa", 1e7, "positive"), margin)
        yield "DirectionalValves", kind, kind.removesuffix("HydAntiCavitation"), ports, params


_SPECS = tuple(_specs())
PORTS = {kind: ports for _, kind, _, ports, _ in _SPECS}
# AirChamber and MechanicalPumpLosses only have mechanical terminals.
BRIDGES = frozenset(kind for kind in FLANGES if PORTS[kind])
_INITIAL = {
    **dict.fromkeys(("VolumeClosed", "NJunction", "FluidPower2MechTrans", "Accumulator",
                     "HydraulicDiscBrake"), {"pA": 0}),
    "DoubleActingCylinder": {"pA": 0, "pB": 0},
    "Line": {"pMid": 0},
    "VolumeOpen": {"volume": .1},
    "CircuitTank": {"volume": .1},
    **dict.fromkeys((*DIRECTIONAL, "CounterbalanceValve"), {"spool": 0}),
}
_FLANGE_UNITS = {"translational": {"s": "m", "v": "m/s", "f": "N"},
                 "rotational": {"phi": "rad", "w": "rad/s", "tau": "N·m"}}
INITIAL = {
    kind: {**_INITIAL.get(kind, {}), **
           dict.fromkeys(_FLANGE_UNITS.get(FLANGES.get(kind), {}), 0)}
    for kind in PORTS
}
SIGNALS = {
    kind: {**{key + pin: unit for pin in ports for key, unit in (("p", "Pa"), ("q", "m³/s"))},
           **{key: unit for key, unit in (("pMid", "Pa"), ("volume", "m³"), ("spool", ""))
              if key in INITIAL[kind]},
           **_FLANGE_UNITS.get(FLANGES.get(kind), {})}
    for kind, ports in PORTS.items()
}


def components(component):
    for group, kind, prefix, ports, params in _SPECS:
        measurements = {k: unit for k,
                        unit in SIGNALS[kind].items() if k not in INITIAL[kind]}
        yield component(f"IsothermalLiquid.{group}", kind, prefix, *params, pins=ports, measurements=measurements)


# The bounds apply both on save and to simultaneous controller writes.
BOUNDS = {
    "SuddenExpansion": ("D_a", "D_b"),
    **dict.fromkeys(("CheckValve", "ReliefValve", "Anticavitation_ReliefValve", "CounterbalanceValve"),
                    ("dp_crack", "dp_open")),
    **dict.fromkeys(("PCLSPump", "PCLSPumpSignalControlled"), ("Dmin", "Dmax")),
    "DoubleActingCylinder": ("rodDiameter", "boreDiameter"),
}


def validate_bounds(kind, name, lower, upper):
    if lower >= upper:
        lo, hi = BOUNDS[kind]
        raise ValueError(
            tr("server.liquidBounds", name=name, lower=lo, upper=hi))


def validate_fraction(name, key, value, *, signed):
    lower = -1 if signed else 0
    if not lower <= value <= 1:
        raise ValueError(tr("server.liquidFraction",
                         name=name, field=key, lower=lower))


def validate_initial(kind, name, params, fields):
    if "volume" in fields and not 0 <= fields["volume"] <= params["Vmax"]:
        raise ValueError(tr("server.liquidVolume", name=name))
    if kind == "DoubleActingCylinder" and not 0 <= fields["s"] <= params["strokeLength"]:
        raise ValueError(tr("server.liquidStroke", name=name))
    if "spool" in fields:
        validate_fraction(
            name, "spool", fields["spool"], signed=kind in DIRECTIONAL)
