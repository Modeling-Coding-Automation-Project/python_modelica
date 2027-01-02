"""Expected isothermal liquid catalog, independent of the production definitions."""

DIRECTIONAL_VALVES = (
    "V4_3CC", "V4_3CCRegenerative", "V4_3CCLSHydAntiCavitation", "V4_3OC", "V4_3OCFloat", "V4_3Float", "V4_3OCTandem",
    "V6_3CCLS", "V6_3OC", "SV6_3OCParallel", "SV6_3OCSeries", "SV6_3OCTandem", "SV6_3CCParallel",
)
LIQUID_GROUPS = {
    "Sources": [("ConstPressureSource", "Psrc"), ("ConstVolumeSource", "Qvol")],
    "Basic": [
        ("GenericPressureLoss", "Loss"), ("LaminarRestriction",
                                          "Lam"), ("SharpEdgedOrifice", "Orifice"),
        ("SuddenExpansion", "Expansion"), ("WallFriction", "Wall"),
    ],
    "Lines": [("Line", "Pipe"), ("LineNoVolume", "PipeNV"), ("NJunction", "Junction")],
    "Volumes": [
        ("OpenTank", "OpenTank"), ("Tank", "Tank"), ("VolumeClosed", "Chamber"),
        ("VolumeOpen", "Reservoir"), ("CircuitTank",
                                      "CircuitTank"), ("Accumulator", "Acc"),
    ],
    "MotorsPumps": [
        ("FluidPower2MechRotConst", "RotPort"), ("ConstantDisplacementPump", "Pump"),
        ("PCLSPump", "LSPump"), ("PCLSPumpSignalControlled", "LSSignalPump"),
        ("HydraulicMotor", "HydMotor"), ("HydrodynamicRotor",
                                         "Impeller"), ("MechanicalPumpLosses", "PumpLoss"),
    ],
    "Brakes": [("HydraulicDiscBrake", "Brake")],
    "Cylinders": [
        ("FluidPower2MechTrans", "Piston"), ("AirChamber", "Air"),
        ("DoubleActingCylinder", "Cylinder"), ("CylinderCushion", "Cushion"),
    ],
    "Valves": [
        ("CheckValve", "Check"), ("ReliefValve",
                                  "Relief"), ("OpenCircuit", "Blocked"),
        ("ShuttleValve", "Shuttle"), ("Anticavitation_ReliefValve", "AntiCav"),
        ("PostPCValve", "PostPC"), ("CounterbalanceValve", "CBV"),
    ],
    "DirectionalValves": [(kind, "V4_3CCLS" if "HydAnti" in kind else kind) for kind in DIRECTIONAL_VALVES],
}


def liquid_defaults():
    pipe = dict(D=.01, L=1)
    friction = dict(**pipe, roughness=2.5e-5)
    change = dict(D_a=.01, D_b=.02)
    rated = dict(q_nom=.001, dp_nom=1e6)
    limit = dict(Dmin=0, Dmax=2e-5)
    transfer = dict(timeConstant=0, delaySteps=0)
    losses = dict(leakage=1e-12, d=.001, **transfer)
    relief = dict(dp_crack=1e7, dp_open=1.05e7)
    directional = dict(**rated, control=0, timeConstant=.01)
    return {
        "ConstPressureSource": dict(pressure=1e6), "ConstVolumeSource": dict(flowRate=.0001),
        "LaminarRestriction": dict(**pipe, opening=1), "WallFriction": friction,
        "SuddenExpansion": change, "GenericPressureLoss": dict(**change, zeta1=1, zeta2=1),
        "SharpEdgedOrifice": dict(D=.005, Cd=.62, opening=1, reverseRatio=1),
        "Line": dict(**friction, wallCompliance=0), "LineNoVolume": friction,
        **dict.fromkeys(("VolumeClosed", "NJunction"), dict(V=.001, wallCompliance=0)),
        **dict.fromkeys(("OpenTank", "Tank"), dict(pressure=0)),
        **dict.fromkeys(("VolumeOpen", "CircuitTank"), dict(pressure=0, Vmax=1)),
        "Accumulator": dict(gasVolume=.001, precharge=1e6, exponent=1, wallCompliance=0),
        "FluidPower2MechRotConst": dict(Dconst=2e-5, **transfer),
        "ConstantDisplacementPump": dict(Dconst=2e-5, **losses),
        "HydraulicMotor": dict(Dconst=2e-5, **losses),
        "HydrodynamicRotor": dict(deltaL=1, R=1e6, **transfer),
        "PCLSPump": dict(**limit, p_margin=1e6, **losses),
        "PCLSPumpSignalControlled": dict(**limit, p_margin=1e6, p_meas=0, **losses),
        "MechanicalPumpLosses": dict(tauC=.1, d=.001, wSmall=.1),
        "HydraulicDiscBrake": dict(A_piston=.002, mu=.4, staticFrictionRatio=1.0, effectiveRadius=.125,
                                   wSmall=.5, V=2e-5, wallCompliance=0, **transfer),
        "FluidPower2MechTrans": dict(A_piston=.002, deadVolume=.0001, wallCompliance=0, **transfer),
        "AirChamber": dict(A_piston=.002, p_precharge=1e6, V_precharge=.001, exponent=1),
        "DoubleActingCylinder": dict(boreDiameter=.05, rodDiameter=.01, strokeLength=.1, deadVolume=.0001,
                                     wallCompliance=0, pistonMass=1, damping=100, stopStiffness=1e6,
                                     stopDamping=1000, leakage=1e-12, **transfer),
        "CylinderCushion": dict(**rated, cushionLength=.01, minOpening=.01, **transfer),
        "CheckValve": dict(q_nom=.001, dp_open=6000, dp_crack=0),
        "ReliefValve": dict(q_nom=.001, **relief),
        "OpenCircuit": {}, "ShuttleValve": rated,
        "Anticavitation_ReliefValve": dict(q_nom=.001, **relief, dp_check=6000),
        "PostPCValve": dict(**rated, p_margin=1e6),
        "CounterbalanceValve": dict(**rated, **relief, pilotRatio=3, timeConstant=.01),
        **dict.fromkeys(DIRECTIONAL_VALVES, directional),
        **dict.fromkeys(("V4_3CCLSHydAntiCavitation", "V6_3CCLS", "SV6_3CCParallel"),
                        dict(**directional, dp_relief=1e7, p_margin=1e6)),
    }


def liquid_pins_and_initial(entry):
    prefix = entry["prefix"]
    ports = ("A", "B")
    if prefix in ("Psrc", "Tank", "OpenTank", "Chamber", "Reservoir", "Acc", "Piston", "Brake"):
        ports = ("A",)
    elif prefix in ("Air", "PumpLoss"):
        ports = ()
    elif prefix in ("PostPC", "CBV", "LSPump"):
        ports = ("A", "B", "LS")
    elif prefix in ("Junction", "Shuttle"):
        ports = ("A", "B", "C")
    elif prefix.startswith(("V4_", "V6_")):
        ports = ("P", "T", "A", "B") if prefix.startswith(
            "V4_") else ("P1", "T1", "P2", "T2", "A", "B")
        if prefix.endswith("LS"):
            ports += ("LS",)
    elif prefix.startswith("SV6_"):
        ports = (("P1in", "P1out", "T2in", "T2out", "A", "B", "LSin", "LSout", "LSin1", "LSout1")
                 if prefix == "SV6_3CCParallel" else ("P1in", "P1out", "P2in", "P2out", "T2in", "T2out", "A", "B"))
    pins = dict.fromkeys(ports, "isothermalLiquid")
    initial = {}
    if prefix in ("Chamber", "Acc", "Junction", "Piston", "Cylinder", "Brake"):
        initial["pA"] = 0
    if prefix == "Cylinder":
        initial["pB"] = 0
    if prefix == "Pipe":
        initial["pMid"] = 0
    if prefix in ("Reservoir", "CircuitTank"):
        initial["volume"] = .1
    if entry["type"] in DIRECTIONAL_VALVES or prefix == "CBV":
        initial["spool"] = 0
    if ".Cylinders." in entry["modelicaClass"]:
        pins.update(p="translational", n="translational")
        initial.update(s=0, v=0, f=0)
    if ".MotorsPumps." in entry["modelicaClass"] or prefix == "Brake":
        pins.update(p="rotational", n="rotational")
        initial.update(phi=0, w=0, tau=0)
    return pins, initial
