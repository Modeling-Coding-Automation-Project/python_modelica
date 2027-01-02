from math import pi

import pytest

from src.python_modelica.blocks.electrical import CATALOG, COMPONENTS, block_parameters, validate_diagram
from src.python_modelica.blocks.battery import TABLES
from src.python_modelica.blocks.physical import physical_parts
from src.python_modelica.simulations.settings import DEFAULT_SETTINGS
from tests.support.gear_catalog import GEARS, LINEAR_DRIVES, drive_defaults, gear_defaults
from tests.support.liquid_catalog import LIQUID_GROUPS, liquid_defaults, liquid_pins_and_initial


@pytest.fixture()
def diagram():
    blocks = [
        {
            "id": part["prefix"],
            "name": part["prefix"] + "1",
            "type": part["type"],
            "parameters": {p["name"]: p["default"] for p in part["parameters"]},
            "x": 100 * i,
            "y": -12.5,
            "rotation": i % 4 * 90,
        }
        for i, part in enumerate(CATALOG)
    ]
    return {
        "version": 1,
        "settings": DEFAULT_SETTINGS.copy(),
        "blocks": blocks,
        "connections": [
            {
                "id": "wire1",
                "from": {"block": "V", "pin": "p"},
                "to": {"block": "R", "pin": "p"},
                "points": [{"x": 0, "y": 40}, {"x": 100, "y": 40}],
            },
            {
                "id": "wire2",
                "from": {"block": "C", "pin": "n"},
                "to": {"block": "V", "pin": "p"},
            },
        ],
    }


@pytest.mark.parametrize("flag", ["flipped", "commented"])
@pytest.mark.parametrize("bad", [None, 0, 1, "false"])
def test_block_flag_is_a_boolean(diagram, flag, bad):
    block = diagram["blocks"][0]
    block[flag] = bad
    with pytest.raises(ValueError, match=flag):
        validate_diagram(diagram)
    block[flag] = True
    assert validate_diagram(diagram) is diagram
    diagram["blocks"][0] = None
    with pytest.raises(ValueError):
        validate_diagram(diagram)


def test_static_friction_is_opt_in_for_old_contact_blocks(diagram):
    block = next(b for b in diagram["blocks"] if b["type"] == "ContactForce")
    params = block["parameters"]
    for key in ("v_static", "mu_static", "mu_stribeck", "viscous"):
        del params[key]
    validate_diagram(diagram)
    assert block_parameters(block) == {
        **params, "v_static": 0, "mu_static": .5, "mu_stribeck": 0, "viscous": 0}
    assert params.keys() == {"k", "c", "mu", "v_small"}
    params["v_static"] = .002
    validate_diagram(diagram)
    assert block_parameters(block)["mu_static"] == .5
    params.update(mu_static=0, mu_stribeck=.225, viscous=.1)
    validate_diagram(diagram)
    assert block_parameters(block) == params


def test_flexible_beam_parameters_and_read_only_measurements(diagram):
    beam = next(b for b in diagram["blocks"] if b["type"] == "FlexibleBeam")
    beam.update(visible=False, controller={
                "read": ["arcLength", "energy", "fz", "tx", "EA"]})
    beam["parameters"].update(
        elements=1, tensionOnly=1, EI1=0, EI2=0, GJ=0, damping=0)
    validate_diagram(diagram)
    for fields in [dict(elements=1.5), dict(elements=0), dict(elements=65), dict(length=0),
                   dict(
                       massPerLength=-1), dict(radius=0), dict(EA=0), dict(GA1=-1), dict(EI2=-1),
                   dict(displayWidth=-1), dict(displayThickness=-1),
                   dict(GJ=-1), dict(damping=-
                                     1), dict(tensionOnly=2), dict(red=256),
                   dict(kappa1=pi), dict(kappa2=2.5, kappa3=2.5), dict(
                       initialStraightA=-1),
                   dict(initialStraightB=.5), dict(elements=4, initialStraightA=2, initialStraightB=2)]:
        with pytest.raises(ValueError, match=beam["name"]):
            validate_diagram({**diagram, "blocks": [{**beam, "parameters": {**beam["parameters"], **fields}}],
                              "connections": []})
    for invalid in [dict(initial={"arcLength": 1}), dict(controller={"write": ["EA"]}), dict(visible=0)]:
        with pytest.raises(ValueError, match=beam["name"]):
            validate_diagram(
                {**diagram, "blocks": [{**beam, **invalid}], "connections": []})
    beam["parameters"].update(
        elements=4, initialStraightA=2, initialStraightB=1)
    validate_diagram(diagram)
    # Older beams have no shape fields. They can also be edited one field at a time.
    for key in ("initialStrains", "initialRotations"):
        del beam["parameters"][key]
        validate_diagram(diagram)
        assert block_parameters(beam)[key] == []
    for key in ("initialStraightA", "initialStraightB", "displayWidth", "displayThickness"):
        del beam["parameters"][key]
        validate_diagram(diagram)
        assert block_parameters(beam)[key] == 0
        assert key not in beam["parameters"]


def test_flexible_beam_initial_rotation_table(diagram):
    beam = next(b for b in diagram["blocks"] if b["type"] == "FlexibleBeam")
    diagram.update(blocks=[beam], connections=[])
    params = beam["parameters"]
    params.update(elements=2, initialStraightA=2,
                  initialRotations=[[0, pi / 2, 0], [.1, -.2, .3]])
    # A custom shape overrides the automatic straight counts.
    validate_diagram(diagram)
    assert block_parameters(
        beam)["initialRotations"] == params["initialRotations"]
    for direction in ("read", "write"):
        with pytest.raises(ValueError, match=beam["name"]):
            validate_diagram(
                {**diagram, "blocks": [{**beam, "controller": {direction: ["initialRotations"]}}]})
    params["initialStraightA"] = 0
    for bad in (None, 0, {}, [[0, 0, 0]], [[0, 0, 0]] * 3, [0, 1],
                [[0, 0], [0, 0, 0]], [[0, 0, 0], [0, 0, 0, 0]],
                [[0, 0, 0], [0, 0, "1"]], [[True, 0, 0], [0, 0, 0]],
                [[0, float("nan"), 0], [0, 0, 0]], [
            [float("inf"), 0, 0], [0, 0, 0]],
            [[0, 0, 0], [0, -pi, 0]], [[2, 2, 2], [0, 0, 0]]):
        params["initialRotations"] = bad
        with pytest.raises(ValueError, match=beam["name"]):
            validate_diagram(diagram)


def test_flexible_beam_initial_strains_require_matching_rotations(diagram):
    beam = next(b for b in diagram["blocks"] if b["type"] == "FlexibleBeam")
    diagram.update(blocks=[beam], connections=[])
    params = beam["parameters"]
    params.update(elements=2, initialStrains=[[-2, 1, .05], [.3, -.4, -.99]])
    with pytest.raises(ValueError, match=beam["name"]):
        validate_diagram(diagram)
    params["initialRotations"] = [[0, 0, 0], [0, pi / 2, 0]]
    validate_diagram(diagram)
    for direction in ("read", "write"):
        with pytest.raises(ValueError, match=beam["name"]):
            validate_diagram(
                {**diagram, "blocks": [{**beam, "controller": {direction: ["initialStrains"]}}]})
    zero = [0, 0, 0]
    for bad in (None, {}, 0, [zero], [zero] * 3, [zero, 1], [zero, [0, 0]], [zero, [0, 0, 0, 0]],
                [zero, [0, 0, -1]], [zero, [0, 0, -2]], [zero,
                                                         [True, 0, 0]], [zero, [0, "0", 0]],
                [zero, [0, 0, float("nan")]], [zero, [0, float("inf"), 0]], [zero, [10**400, 0, 0]]):
        params["initialStrains"] = bad
        with pytest.raises(ValueError, match=beam["name"]):
            validate_diagram(diagram)


def test_library_order_types_and_units():
    assert [(part["modelicaClass"], part["prefix"]) for part in CATALOG] == [
        ("Modelica.Electrical.Analog." + path, prefix) for path, prefix in [
            ("Basic.Ground", "GND"), ("Basic.Resistor", "R"),
            ("Basic.Capacitor", "C"), ("Basic.Inductor", "L"),
            ("Basic.NonlinearInductor", "NL"),
            ("Basic.TransmissionLine", "TL"), ("Basic.Transformer", "Tr"),
            ("Basic.NonlinearTransformer", "NTr"),
            ("Basic.ResistorWithHeatTransfer", "Rheat"),
            ("Basic.IdealDiode", "Did"), ("Basic.IdealClosingSwitch", "SW"),
            ("Basic.IdealOpAmp", "OpAmp"),
            ("Sources.ConstantVoltage", "V"), ("Sources.SineVoltage", "Vac"),
            ("Sources.PulseGenerator",
             "Pulse"), ("Sources.TriangleGenerator", "Triangle"),
            ("Sources.ConstantCurrent", "I"), ("Sources.SineCurrent", "Iac"),
            ("Sources.BatteryCell", "Cell"),
            ("Circuits.Comparator", "Cmp"),
        ]
    ] + [
        ("Modelica.Electrical.SemiconductorsAndConverters." + kind, prefix)
        for kind, prefix in [
            ("DCDCConverter", "DCDC"),
            ("Diode", "D"), ("DiodeWithHeat", "Dheat"),
            ("ZenerDiode", "ZD"), ("ZenerDiodeWithHeat", "ZDheat"),
            ("MOSFET", "Q"), ("MOSFETWithHeat", "Qheat"),
            ("PChannelMOSFET", "PMOS"), ("NChannelJFET",
                                         "NJFET"), ("PChannelJFET", "PJFET"),
            ("IGBT", "IGBT"), ("IGBTWithHeat", "IGBTheat"),
            ("Thyristor", "Th"), ("ThyristorWithHeat", "Thheat"),
        ]
    ] + [
        ("Modelica.Electrical.Servomechanisms.DCMotor", "Motor"),
        ("Modelica.Electrical.Servomechanisms.StepperMotor", "Stepper"),
        ("Modelica.Electrical.Sensors.ElectricalSensor", "ES"),
        ("Modelica.ThreePhase.Basic.GroundedNeutral", "GroundedNeutral"),
        ("Modelica.ThreePhase.Basic.PhasePermute", "PhasePermute"),
        ("Modelica.ThreePhase.Basic.PhaseSplitter", "PhaseSplitter"),
        ("Modelica.ThreePhase.Basic.DeltaConnectedLoad", "DeltaLoad"),
        ("Modelica.ThreePhase.Basic.WyeConnectedLoad", "YLoad"),
        ("Modelica.ThreePhase.Basic.ThreePhaseRLC", "RLC"),
        ("Modelica.ThreePhase.Basic.ThreePhaseTransmissionLine", "TL3ph"),
        ("Modelica.ThreePhase.Sources.ThreePhaseVoltageSource", "Vac3ph"),
        ("Modelica.ThreePhase.Electromechanical.PMSM", "PMSM"),
        ("Modelica.ThreePhase.Electromechanical.BLDC", "BLDC"),
        ("Modelica.ThreePhase.Electromechanical.InductionMotor", "IM"),
        ("Modelica.ThreePhase.Sensors.ThreePhaseSensor", "TPS"),
    ] + [
        ("Modelica.Thermal.HeatTransfer." + path, prefix) for path, prefix in [
            ("Sources.TemperatureSource",
             "Tsrc"), ("Sources.HeatFlowRateSource", "Qsrc"),
            ("Components.ConductiveHeatTransfer", "Cond"),
            ("Components.ConvectiveHeatTransfer", "Conv"),
            ("Components.RadiativeHeatTransfer", "Rad"),
            ("Components.PerfectInsulator",
             "Ins"), ("Components.ThermalMass", "Mass"),
            ("Components.ThermalResistance",
             "Rth"), ("Components.ThermalReference", "Tref"),
        ]
    ] + [
        ("Modelica.Thermal.Sensors.ThermalSensor", "TS"),
    ] + [
        ("Modelica.Mechanics.Translational." + path, prefix) for path, prefix in [
            ("Components.Mass", "M"), ("Components.TranslationalSpring", "Spring"),
            ("Components.TranslationalDamper",
             "Damp"), ("Components.NonlinearTranslationalSpring", "NLSpring"),
            ("Components.NonlinearTranslationalDamper",
             "NLDamp"), ("Components.TranslationalInerter", "Inerter"),
            ("Constraints.TranslationalReference",
             "Ref"), ("Constraints.TranslationalFreeEnd", "Free"),
            ("Constraints.TranslationalHardStop",
             "Stop"), ("Constraints.TranslationalFriction", "Fric"),
            ("Sources.ForceSource", "F"), ("Sources.TranslationalVelocitySource", "Vel"),
            ("Interfaces.TranslationalMultibodyInterface", "TInterface"),
            ("Sensors.TranslationalSensor", "TrS"),
        ]
    ] + [
        ("Modelica.Mechanics.Rotational." + path, prefix) for path, prefix in [
            ("Components.Inertia", "J"), ("Components.RotationalSpring", "RSpring"),
            ("Components.RotationalDamper",
             "RDamp"), ("Components.NonlinearRotationalSpring", "NLRSpring"),
            ("Components.NonlinearRotationalDamper",
             "NLRDamp"), ("Components.RotationalInerter", "RInerter"),
            ("Driveline.FrictionClutch",
             "Clutch"), ("Driveline.TorqueConverter", "Converter"),
            ("Driveline.VariableRatioTransmission", "Transmission"),
            *(("Driveline." + kind, prefix)
              for kind, (prefix, _) in (GEARS | LINEAR_DRIVES).items()),
            ("Driveline.GenericEngine", "Engine"),
            ("Constraints.RotationalReference",
             "RRef"), ("Constraints.RotationalFreeEnd", "RFree"),
            ("Constraints.RotationalHardStop",
             "RStop"), ("Constraints.RotationalFriction", "RFric"),
            ("Sources.TorqueSource",
             "Torque"), ("Sources.AngularVelocitySource", "Omega"),
            ("Interfaces.RotationalMultibodyInterface", "RInterface"),
            ("Sensors.RotationalSensor", "RS"),
        ]
    ] + [
        ("Modelica.MultiBody." + package + "." + kind, kind) for package, kind in [
            ("Sources", "WorldForce"), ("Sources",
                                        "WorldTorque"), ("Sources", "PropellerForce"),
            ("Sources", "JetForce"), ("Sources",
                                      "IntakeDrag"), ("Sources", "FixedWingForce"),
            ("Joints", "Prismatic"), ("Joints",
                                      "Revolute"), ("Joints", "Cylindrical"),
            ("Joints", "Universal"), ("Joints", "Planar"), ("Joints", "Spherical"),
            ("Transforms", "FixedTranslation"), ("Transforms", "FixedRotation"),
            ("Body", "Body"), ("Body", "FlexibleBeam"), ("Body", "Fixed"),
            ("ContactForces", "ContactForce"), ("ContactForces", "MagicFormulaTire3D"),
            ("ContactForces", "FialaTire3D"), ("ContactForces", "BrushTire3D"),
        ]
    ] + [
        ("Modelica.MultiBody.Sensors.MultiBodySensor", "MBS"),
    ] + [
        ("Modelica.IsothermalLiquid." + package + "." + kind, prefix)
        for package, entries in LIQUID_GROUPS.items() for kind, prefix in entries
    ] + [
        ("Modelica.IsothermalLiquid.Sensors.IsothermalLiquidSensor", "ILS"),
    ] + [
        ("Modelica.ThermalLiquid." + path, prefix) for path, prefix in [
            ("Sources.TLReservoir", "TLRes"), ("Sources.TLFlowSource", "TLFlow"),
            ("Sources.TLPump", "TLPump"), ("Basic.TLResistance", "TLR"),
            ("Basic.TLValve", "TLValve"), ("Basic.TLMechanicalValve", "TLThrottle"),
            ("Basic.TLHydraulicMotor", "TLMotor"), ("Lines.TLPipe", "TLPipe"),
            ("Volumes.TLChamber", "TLTank"),
            ("Sensors.ThermalLiquidSensor", "TLS"),
        ]
    ] + [
        ("Modelica.TwoPhaseFluid." + path, prefix) for path, prefix in [
            ("Sources.TPReservoir", "TPRes"), ("Sources.TPMassFlowSource", "TPFlow"),
            ("Basic.TPResistance", "TPR"), ("Basic.TPValve", "TPValve"),
            ("Basic.TPTurbine", "Turbine"),
            ("Volumes.TPChamber", "TPTank"), ("Volumes.TPReceiverAccumulator", "TPRec"),
            ("Sensors.TwoPhaseFluidSensor", "TPFS"),
        ]
    ] + [
        ("Modelica.Gas." + path, prefix) for path, prefix in [
            ("Sources.GasReservoir", "GRes"), ("Sources.GasMassFlowSource", "GFlow"),
            ("Basic.GasOrifice", "GOrifice"), ("Volumes.GasChamber", "GTank"),
            ("Turbomachinery.GasCompressor",
             "GComp"), ("Turbomachinery.GasTurbine", "GTurb"),
            ("Combustion.GasCombustor", "Burner"), ("Nozzles.GasNozzle", "GNozzle"),
        ]
    ]
    units = {part["prefix"]: [p["unit"]
                              for p in part["parameters"]] for part in CATALOG}
    assert units["Tr"] == [""]
    assert units["SW"] == ["", "Ω", "S"] and units["I"] == ["A"]
    assert units["Vac"] == ["V", "Hz",
                            "rad"] and units["Iac"] == ["A", "Hz", "rad"]
    assert units["Pulse"] == ["V", "Hz", ""] and units["Q"] == ["V", "Ω", "S"]
    assert units["NJFET"] == units["PJFET"] == ["V", "A/V²", "1/V", "A", "K"]
    assert units["PMOS"] == ["V", "A/V²", "1/V", "S"]
    core_units = ["", "H", "H", "Wb", "A", "Wb", "m", "m²", "A/m", "T"]
    assert units["NL"] == ["", "S", *core_units]
    assert units["NTr"] == ["", "", "Ω", "H", "Ω", "H", "Ω", *core_units]
    assert units["IGBT"] == ["V", "S"]
    assert units["ZD"] == ["V", "A", "Ω", "V/K", "K", "S", "V", "Ω"]
    assert units["Th"] == ["V", "V", "V", "A",
                           "A", "V", "A", "s", "s", "V", "", "V"]
    assert units["Triangle"] == ["V", "V", "Hz"]
    assert units["Cell"] == ["A·h", "kg",
                             "J/(kg·K)", "", "", "K", "V", "Ω", "Ω", "s"]
    assert units["OpAmp"] == [] and units["Cmp"] == [
        "V", "V", "V", "Ω", "V", "Hz"]
    assert units["DCDC"] == ["V", "W", "", "W"]
    assert units["Motor"] == ["Ω", "H", "N·m/A", "kg·m²", "s", ""]
    assert units["Stepper"] == ["Ω", "H", "N·m/A", "kg·m²", "N·m·s/rad", "rad"]
    assert units["PMSM"] == ["", "Wb", "H", "H",
                             "H", "Ω", "kg·m²", "N·m·s/rad", "rad"]
    assert units["BLDC"] == ["", "Ω", "H",
                             "N·m/A", "kg·m²", "N·m·s/rad", "rad"]
    assert units["IM"] == ["", "Ω", "Ω", "H", "H", "H", "kg·m²", "N·m·s/rad"]
    assert units["GroundedNeutral"] == units["PhaseSplitter"] == []
    assert units["PhasePermute"] == [""]
    assert units["TL"] == ["", "m", "", "Ω/m", "H/m", "F/m", "S/m"]
    assert units["TL3ph"] == [*units["TL"], ""]
    assert units["RLC"] == ["", "Ω", "H", "F"]
    assert units["DeltaLoad"] == units["YLoad"] == [
        *units["RLC"], "V", "Hz", "W", "var"]
    assert units["Vac3ph"] == ["V", "Hz", "rad", ""]
    assert units["IntakeDrag"] == ["m/s"] * 3
    assert units["JetForce"] == ["m²", "", "", "", "N"]
    assert units["TInterface"] == units["RInterface"] == ["", "", "", "s", ""]
    assert units["PropellerForce"] == ["", "", "", "", "", "kg/m³", "s", ""]
    assert units["FixedWingForce"] == ["m²", "kg/m³",
                                       "rad", "", "1/rad", "", "", "", "m/s", "m/s", "m/s"]
    assert units["Fixed"] == []
    assert units["FlexibleBeam"] == (["m", "", "m", "kg/m"] + ["N"] * 3 + ["N·m²"] * 3
                                     + ["1/m"] * 3 + ["s"] + [""] * 3 + ["rad", "", "m", "m"] + [""] * 3)
    assert units["ContactForce"] == [
        "N/m", "N·s/m", "", "m/s", "m/s", "", "", "N·s/m"]
    assert units["MagicFormulaTire3D"] == ["m", "m", "N/m",
                                           "N·s/m"] + [""] * 8 + ["m/s", "", "", "", "m"]
    tread = ["m", "m", "N/m", "N·s/m", "N", "N/rad", "", "", "m", "m"]
    assert units["FialaTire3D"] == tread + ["N/rad", "m/s", "", "", "", "m"]
    assert units["BrushTire3D"] == tread + ["N", "m/s", "", "", "", "m"]
    assert units["FialaTire"] == units["BrushTire"] == [
        "m", "N", "N", "", "", "m", "m/s", "", "", "", "kg·m²", "rad/s"]
    linear, rotational = ["N/m", "N·s/m"], ["N·m/rad", "N·m·s/rad"]
    assert units["Prismatic"][-2:] == linear
    assert units["Revolute"][-2:] == units["Spherical"][-2:] == rotational
    assert units["Cylindrical"][-4:] == units["Planar"][-4:] == linear + rotational
    assert units["Universal"][-4:] == rotational * 2
    assert units["Rheat"] == ["Ω", "s", ""]
    for prefix in ("D", "ZD", "Q", "IGBT", "Th"):
        assert units[prefix + "heat"] == [*units[prefix], "s", ""]
    assert units["Tsrc"] == ["K"] and units["Qsrc"] == ["W"]
    assert units["Cond"] == ["W/(m·K)", "m²", "m"]
    assert units["Conv"] == ["W/(m²·K)", "m²"] and units["Rad"] == ["", "m²"]
    assert units["Mass"] == ["kg", "J/(kg·K)"] and units["Rth"] == ["K/W"]
    assert units["M"] == units["Inerter"] == ["kg"]
    assert units["J"] == units["RInerter"] == ["kg·m²"]
    assert units["Clutch"] == ["N·m", "N·m", "N·m", "rad/s", "", ""]
    assert units["Converter"] == ["", "", "N·m/rpm²", "N·m/rpm²", ""]
    assert units["Transmission"] == ["", "", "N·m/rad",
                                     "N·m·s/rad", "", "", "", "W", "N·m·s/rad", "N·m·s/rad"]
    assert units["Engine"].count("rpm") == 12
    assert units["Tire"] == ["m", "N", "", "", "",
                             "", "m/s", "", "", "", "kg·m²", "rad/s"]
    assert units["Helical"] == ["", "", "m", "rad"]
    assert units["ForceClutch"] == ["", "m", "", "", "rad/s", ""]
    assert "mg/rev" in units["Engine"] and units["Engine"].count("g/kWh") == 2
    for prefix, pins in GEARS.values():
        assert units[prefix].count("N·m·s/rad") == len(pins.split())
        assert units[prefix].count("kg·m²") == len(
            pins.split()) + (prefix == "DoublePinion")
    assert units["NLSpring"] == ["", "", "N/m", "N/m", "m", "N", "", "", "m"]
    assert units["NLDamp"] == ["", "", "N·s/m", "N·s/m", "m/s", "N", "", ""]
    assert units["NLRSpring"] == ["", "", "N·m/rad",
                                  "N·m/rad", "rad", "N·m", "", "", "rad"]
    assert units["NLRDamp"] == ["", "", "N·m·s/rad",
                                "N·m·s/rad", "rad/s", "N·m", "", ""]
    assert units["Stop"] == ["m", "m", "N/m", "N·s/m"]
    assert units["RStop"] == ["rad", "rad", "N·m/rad", "N·m·s/rad"]
    assert units["Fric"] == units["F"] + units["Vel"] == ["N", "m/s"]
    assert units["RFric"] == units["Torque"] + \
        units["Omega"] == ["N·m", "rad/s"]
    assert units["Psrc"] == ["Pa"] and units["Qvol"] == ["m³/s"]
    assert units["Lam"] == ["m", "m", ""]
    assert units["Orifice"] == ["m", "", "", ""]
    assert units["Pipe"] == ["m", "m", "m", "1/Pa"]
    assert units["Chamber"] == units["Junction"] == ["m³", "1/Pa"]
    assert units["Pump"] == units["HydMotor"] == [
        "m³/rev", "m³/(s·Pa)", "N·m·s/rad", "s", ""]
    assert units["Brake"] == ["m²", "", "",
                              "m", "rad/s", "m³", "1/Pa", "s", ""]
    assert units["V4_3CC"] == ["m³/s", "Pa", "", "s"]
    assert units["TPRes"] == ["Pa", "J/kg"] and units["TPFlow"] == ["kg/s"]
    assert units["TPR"] == ["Pa·s/kg"] and units["TPValve"] == ["Pa·s/kg", ""]
    assert units["Turbine"] == ["Pa·s/kg", "", "rad/s", "s", ""]
    assert units["TPTank"] == ["kg", "s",
                               ""] and units["TPRec"] == ["m³", "s", ""]
    assert units["GRes"] == ["Pa", "K"] and units["GFlow"] == ["kg/s"]
    assert units["GOrifice"] == [
        "m²", ""] and units["GTank"] == ["m³", "s", ""]
    assert units["GComp"] == ["kg/s", "rad/s", "", "s", ""]
    assert units["GTurb"] == ["m²", "rad/s", "", "s", ""]
    assert units["Burner"] == ["m³", "kg/s", "J/kg",
                               ""] and units["GNozzle"] == ["m²", "s", ""]
    assert units["TLRes"] == ["Pa", "K"]
    assert units["TLFlow"] == ["m³/s"] and units["TLPump"] == ["Pa"]
    assert units["TLR"] == ["Pa·s/m³"] and units["TLValve"] == ["Pa·s/m³", ""]
    assert units["TLThrottle"] == ["Pa·s/m³", "m", "s", ""]
    assert units["TLMotor"] == ["m³/rev", "m³/(s·Pa)", "s", ""]
    assert units["TLPipe"] == [
        "m", "m", "Pa·s"] and units["TLTank"] == ["m³", "s", ""]
    assert [(part["type"], p["name"], p["displayUnit"])
            for part in CATALOG for p in part["parameters"] if p["unit"] != p["displayUnit"]] == [
        ("SineVoltage", "phase", "deg"), ("SineCurrent", "phase", "deg"),
        ("StepperMotor", "stepAngle", "deg"),
        ("ThreePhaseVoltageSource", "phase", "deg"),
        ("PMSM", "theta0", "deg"),
        ("BLDC", "theta0", "deg"),
        ("RotationalSpring", "phi0", "deg"),
        ("NonlinearRotationalSpring", "preload", "deg"),
        ("FrictionClutch", "wTol", "deg/s"),
        ("SimpleGear", "velocityThreshold", "deg/s"),
        ("WormGear", "pressureAngle", "deg"), ("WormGear", "leadAngle", "deg"),
        ("HarmonicDrive", "velocityThreshold", "deg/s"),
        ("LimitedSlipDifferential", "wTol", "deg/s"),
        ("Leadscrew", "leadAngle", "deg"), ("Leadscrew", "halfAngle", "deg"),
        ("Synchronizer", "coneAngle", "deg"), ("Synchronizer", "wTol", "deg/s"),
        ("Synchronizer", "backlash", "deg"), ("Synchronizer",
                                              "engagementSpeed", "deg/s"),
        ("MagicFormulaTire", "initialSpeed", "deg/s"),
        ("FialaTire", "initialSpeed", "deg/s"), ("BrushTire", "initialSpeed", "deg/s"),
        ("HelicalGear", "helixAngle", "deg"),
        ("ForceActuatedFrictionClutch", "wTol", "deg/s"),
        ("RotationalHardStop", "lower", "deg"), ("RotationalHardStop", "upper", "deg"),
        ("RotationalFriction", "wSmall", "deg/s"),
        ("AngularVelocitySource", "w0", "deg/s"),
        ("FixedWingForce", "incidence", "deg"),
        ("FixedRotation", "angle", "deg"),
        ("MechanicalPumpLosses", "wSmall", "deg/s"),
        ("HydraulicDiscBrake", "wSmall", "deg/s"),
        ("TPTurbine", "nominalSpeed", "deg/s"),
        ("GasCompressor", "nominalSpeed", "deg/s"),
        ("GasTurbine", "nominalSpeed", "deg/s"),
    ]


def test_one_port_branch_and_bends(diagram):
    params = {block["type"]: block["parameters"]
              for block in diagram["blocks"]}
    offset = dict(offset_x=0, offset_y=0, offset_z=0)
    line = dict(model=0, length=50000, sections=1, R=1e-4, L=1e-6, C=0, G=0)
    rlc = dict(mode=0, R=10, L=0, C=0)
    core = dict(coreMode=0, fieldTable=[0, 200, 400, 600, 800, 1000],
                densityTable=[0, .81, 1.25, 1.42, 1.48, 1.49])
    curve = dict(parameterization=0, symmetry=0, interpolation=0, extrapolation=0,
                 inputTable=[-1, -.5, -.3, -.1, .1, .3, .5, 1])
    # Check the size and range of the illustrative fuel calibrations.
    fuel_maps = {key: params["GenericEngine"][key]
                 for key in ("fuelTable", "bsfcTable", "pressureBsfcTable")}
    for matrix in fuel_maps.values():
        assert len(matrix) == 6 and all(
            len(row) == 8 and min(row) > 0 for row in matrix)
    assert params == {
        **{kind: {} for kind in COMPONENTS if kind.endswith("Sensor") and kind != "ThreePhaseSensor"},
        "ThreePhaseSensor": {"movingAverageTime": 0},
        "NonlinearInductor": dict(core, N=10, Gp=1e-9, L=.0002, Lsat=.0001, fluxSat=.000013,
                                  currentTable=[0, .64, 1.28, 1.92, 2.56, 3.2],
                                  fluxTable=[
                                      0, .0000129, .00002, .0000227, .0000236, .0000239],
                                  coreLength=.032, coreArea=.000016),
        "NonlinearTransformer": dict(core, N1=100, N2=200, R1=.01, L1=.0001, R2=0, L2=0, Rm=100,
                                     L=.04, Lsat=.01, fluxSat=.00016, currentTable=[0, .4, .8, 1.2, 1.6, 2],
                                     fluxTable=[
                                         0, .000161, .00025, .000284, .000295, .000299],
                                     coreLength=.2, coreArea=.0002),
        "PChannelMOSFET": dict(Vth=-1.4, K=2, lambdaCh=0, Goff=1e-10),
        "NChannelJFET": dict(Vth=-2.3, beta=6.2e-4, lambdaCh=.003, Is=5e-10, Tj=298.15),
        "PChannelJFET": dict(Vth=2, beta=1e-4, lambdaCh=0, Is=1e-14, Tj=298.15),
        **{kind + "WithHeat": dict(params[kind], tau=0, delaySteps=0)
           for kind in ("Diode", "ZenerDiode", "MOSFET", "IGBT", "Thyristor")},
        "ConstantVoltage": {"V": 1},
        "ConstantCurrent": {"I": 1},
        "SineVoltage": {"V": 1, "f": 1, "phase": 0},
        "SineCurrent": {"I": 1, "f": 1, "phase": 0},
        "BatteryCell": dict(capacity=31, mass=.84, cp=964.92, socMin=.001,
                            **{key: default for key, (_, default) in TABLES.items()}),
        "PulseGenerator": {"V": 5, "f": 100, "duty": 0.5},
        "TriangleGenerator": {"Vmax": 5, "Vmin": 0, "f": 100},
        "IdealOpAmp": {},
        "Comparator": {"Vref": 0, "Vps": 15, "Vns": -15, "R": 1000, "Vin": 5, "f": 10},
        "DCDCConverter": dict(Vout=12, ratedPower=3000, efficiency=.8, fixedLoss=1),
        "MOSFET": {"Vth": 2.5, "Ron": 0.01, "Goff": 1e-8},
        "IGBT": {"Vth": 6, "Goff": 1e-5},
        "Thyristor": {"VDRM": 100, "VRRM": 100, "VTM": 1.7, "IH": 6e-3, "ITM": 25,
                      "VGT": 0.7, "IGT": 5e-3, "TON": 1e-6, "TOFF": 15e-6,
                      "Vt": 0.04, "Nbv": 0.74, "vRef": 0.65},
        "DCMotor": {"R": 10, "L": 0.2, "k": 1, "J": 1, "timeConstant": 0, "delaySteps": 0},
        "StepperMotor": dict(Rs=5, L=0.005, k=0.05, J=1e-5, B=0.001, stepAngle=pi / 100),
        "PMSM": {"N": 6, "psiM": 0.03, "Ld": 0.00022, "Lq": 0.00022, "L0": 0.00016,
                 "Rs": 0.013, "J": 0.01, "B": 0, "theta0": 0},
        "GroundedNeutral": {}, "PhasePermute": {"order": 231}, "PhaseSplitter": {},
        "TransmissionLine": line, "ThreePhaseTransmissionLine": dict(line, tap=1),
        "ThreePhaseVoltageSource": dict(V=400, f=60, phase=0, steadyState=0),
        "ThreePhaseRLC": rlc,
        "DeltaConnectedLoad": dict(rlc, V=400, f=60, P=1000, Q=0),
        "WyeConnectedLoad": dict(rlc, V=400, f=60, P=1000, Q=0),
        "BLDC": dict(N=2, Rs=0.5, L=0.001, k=0.05, J=0.0002, B=0.0002, theta0=0),
        "InductionMotor": {"N": 2, "Rs": 1.2, "Rr": 1, "Lls": 0.005, "Llr": 0.005,
                           "Lm": 0.12, "J": 0.01, "B": 0.001},
        "IdealDiode": {},
        "IdealClosingSwitch": {"control": 0, "Ron": 1e-5, "Goff": 1e-5},
        "Resistor": {"R": 1},
        "Capacitor": {"C": 1},
        "Inductor": {"L": 1},
        "Transformer": {"n": 1},
        "Diode": {"Ids": 1e-6, "Vt": 0.04, "Maxexp": 15, "R": 1e8},
        "ZenerDiode": dict(VZ=15, IZ=0.005, ZZ=10, SZ=0.013, Tj=298.15, Goff=3e-9, Vf=0.7, Ron=1),
        "Ground": {},
        "ResistorWithHeatTransfer": {"R": 1, "tau": 0, "delaySteps": 0},
        "TemperatureSource": {"T0": 293.15},
        "HeatFlowRateSource": {"Q0": 1},
        "ConductiveHeatTransfer": {"k": 1, "A": 1, "L": 1},
        "ConvectiveHeatTransfer": {"h": 1, "A": 1},
        "RadiativeHeatTransfer": {"epsilon": 1, "A": 1},
        "PerfectInsulator": {},
        "ThermalMass": {"m": 1, "c": 1},
        "ThermalResistance": {"R": 1},
        "ThermalReference": {},
        "Mass": {"m": 1},
        "TranslationalSpring": {"k": 10, "s0": 0},
        "NonlinearTranslationalSpring": dict(
            curve, coefficients=[100, 0, 10, 0, 1], negativeCoefficients=[1000, -10, 100, 0, 0],
            effortTable=[-1000, -400, -200, -50, 50, 200, 400, 1000], interpolation=1, preload=0),
        "NonlinearTranslationalDamper": dict(
            curve, coefficients=[10, 0, 1, 0, .1], negativeCoefficients=[100, -1, 10, 0, 0],
            effortTable=[-100, -40, -20, -5, 5, 20, 40, 100]),
        "TranslationalDamper": {"d": 1},
        "TranslationalInerter": {"b": 1},
        "TranslationalReference": {},
        "TranslationalFreeEnd": {},
        "TranslationalHardStop": {"lower": -1, "upper": 1, "k": 1000, "d": 10},
        "TranslationalFriction": {"Fc": 1, "vSmall": 0.01},
        "ForceSource": {"F": 1},
        "TranslationalVelocitySource": {"v0": 1},
        "IntakeDrag": dict(windX=0, windY=0, windZ=0),
        "JetForce": dict(area=.001, nx=1, ny=0, nz=0, intakeDrag=0),
        "TranslationalMultibodyInterface": dict(nx=1, ny=0, nz=0, timeConstant=0, delaySteps=0),
        "Inertia": {"J": 1},
        "RotationalSpring": {"k": 10, "phi0": 0},
        "RotationalDamper": {"d": 1},
        "NonlinearRotationalSpring": dict(
            curve, coefficients=[1, 0, .1, 0, .01], negativeCoefficients=[10, -.1, 1, 0, 0],
            effortTable=[-10, -4, -2, -.5, .5, 2, 4, 10], preload=0),
        "NonlinearRotationalDamper": dict(
            curve, coefficients=[.0001, 0, 1e-5, 0, 1e-6], negativeCoefficients=[.001, -1e-5, .0001, 0, 0],
            effortTable=[-.0001, -4e-5, -2e-5, -5e-6, 5e-6, 2e-5, 4e-5, .0001]),
        "VariableRatioTransmission": dict(ratio=1, reverse=0, kp=5e5, kv=200, ratioThreshold=.01,
                                          losses=0, efficiency=.8, powerThreshold=.001, muB=0, muF=0),
        **gear_defaults(), **drive_defaults(),
        "GenericEngine": dict(
            **fuel_maps, inputMode=0, throttle=1, torqueCommand=100, torqueLoss=0, model=0, engineType=0, maxPower=230000,
            powerSpeed=6858, maxTorque=380, torqueSpeed=4300, maxSpeed=7000, stallSpeed=500, stallThreshold=100,
            speedTable=[500, 1000, 2000, 3000, 4300, 5000, 6000, 7000],
            torqueTable=[250, 280, 330, 360, 380, 370, 350, 310],
            powerTable=[10000, 30000, 70000, 110000, 165000, 190000, 220000, 230000], interpolation=0,
            inertiaEnabled=0, J=1, initialSpeed=800, lagEnabled=0, timeConstant=.2, initialThrottle=0,
            idleEnabled=0, idleSpeed=1000, idleThreshold=1, idleTime=1,
            redlineEnabled=0, redlineSpeed=5000, redlineThreshold=1, redlineTime=1,
            fuelModel=0, fuelPerRev=25, displacement=400, revolutions=2, fuelInterpolation=0,
            fuelSpeedTable=[1000, 2000, 3000, 4000, 5000, 6000], fuelTorqueTable=[0, 80, 160, 200, 240, 320, 360, 400],
            pressureTable=[0, 250, 500, 625, 750, 1000, 1150, 1250]),
        "RotationalInerter": {"b": 1},
        "FrictionClutch": dict(tK=10, tP=15, tM=-15, wTol=.001, unidirectional=0, initialLocked=0),
        "TorqueConverter": dict(
            speedRatioTable=[0, .5, .6, .7, .8, .87, .92, .94, .96, .97, 1],
            torqueRatioTable=[2.232, 1.5462, 1.4058,
                              1.2746, 1.1528, 1.0732, 1.0192, 1, 1, 1, 1],
            driveCapacityTable=[.72558e-4, .66322e-4, .63463e-4, .59042e-4, .51331e-4, .4144e-4,
                                .29287e-4, .22444e-4, .12186e-4, .04386e-4, 0],
            coastCapacityTable=[.5079e-4, .4643e-4, .4442e-4, .4133e-4, .3593e-4, .2901e-4,
                                .205e-4, .1571e-4, .0853e-4, .0307e-4, 0],
            capacityScale=1),
        "RotationalReference": {},
        "RotationalFreeEnd": {},
        "RotationalHardStop": {"lower": -1, "upper": 1, "k": 1000, "d": 10},
        "RotationalFriction": {"tauC": 1, "wSmall": 0.01},
        "TorqueSource": {"tau0": 1},
        "AngularVelocitySource": {"w0": 1},
        "RotationalMultibodyInterface": dict(nx=0, ny=0, nz=1, timeConstant=0, delaySteps=0),
        "WorldForce": {"fx": 0, "fy": 0, "fz": 0},
        "FixedWingForce": dict(S=1, rho=1.225, incidence=0, CL0=0, CLalpha=5, CLmax=1.4, CD0=.02,
                               k=.06, windX=0, windY=0, windZ=0),
        "WorldTorque": {"tx": 0, "ty": 0, "tz": 0},
        "PropellerForce": dict(nx=0, ny=0, nz=1, CT=.1, CQ=.01, rho=1.225,
                               timeConstant=0, delaySteps=0),
        "Prismatic": dict(offset, nx=1, ny=0, nz=0, k=0, d=0),
        "Revolute": dict(offset, nx=0, ny=0, nz=1, k=0, d=0),
        "Cylindrical": dict(offset, nx=0, ny=0, nz=1, k_s=0, d_s=0, k_phi=0, d_phi=0),
        "Universal": dict(offset, nx=1, ny=0, nz=0, n2x=0, n2y=1, n2z=0, k1=0, d1=0, k2=0, d2=0),
        "Planar": dict(offset, nx=0, ny=0, nz=1, k_s=0, d_s=0, k_phi=0, d_phi=0),
        "Spherical": dict(offset, k=0, d=0),
        "FixedTranslation": offset,
        "FixedRotation": dict(nx=0, ny=0, nz=1, angle=0),
        "FlexibleBeam": dict(length=1, elements=6, radius=.03, massPerLength=1, EA=500, GA1=100, GA2=100,
                             EI1=.5, EI2=.5, GJ=.4, kappa1=0, kappa2=0, kappa3=0, damping=.0005,
                             tensionOnly=0, initialStraightA=0, initialStraightB=0, initialRotations=[],
                             initialStrains=[], displayWidth=0, displayThickness=0, red=53, green=128, blue=218),
        "ContactForce": dict(k=1e4, c=100, mu=0.4, v_small=0.01, v_static=0, mu_static=0.5, mu_stribeck=0, viscous=0),
        "MagicFormulaTire3D": dict(radius=.3, groundZ=0, k=200000, c=1500, B=10, C=1.9, D=1, E=.97,
                                   By=8, Cy=1.3, Dy=1, Ey=-.5, vLow=1, slipMin=-1.5, slipMax=1.5,
                                   rollingResistance=.012, trail=.045),
        **{kind: dict(radius=.3, groundZ=0, k=200000, c=1500, Cx=60000, Cy=45000, muStatic=1,
                      muSliding=.85, relaxationX=0, relaxationY=0, vLow=1, slipMin=-1.5, slipMax=1.5,
                      rollingResistance=.012, trail=.045, **{extra: 0})
           for kind, extra in (("FialaTire3D", "camberStiffness"), ("BrushTire3D", "nominalLoad"))},
        "Body": {"m": 1, "r_CM_x": 0.5, "r_CM_y": 0.5, "r_CM_z": 0.5,
                 "I_11": 1 / 6, "I_22": 1 / 6, "I_33": 1 / 6, "I_21": 0, "I_31": 0, "I_32": 0,
                 "shape": 0, "contactShape": 0, "lengthX": 1, "lengthY": 1, "lengthZ": 1,
                 "red": 53, "green": 128, "blue": 218},
        "Fixed": {},
        **liquid_defaults(),
        "GasReservoir": dict(pressure=101325, temperature=293.15),
        "GasMassFlowSource": dict(massFlowRate=.01),
        "GasOrifice": dict(area=.001, opening=1),
        "GasChamber": dict(V=.1, timeConstant=0, delaySteps=0),
        "GasCompressor": dict(massFlowRate=.1, nominalSpeed=1000, efficiency=.84, timeConstant=0, delaySteps=0),
        "GasTurbine": dict(area=.001, nominalSpeed=1000, efficiency=.9, timeConstant=0, delaySteps=0),
        "GasCombustor": dict(V=.1, fuelFlow=0, heatingValue=43e6, efficiency=.98),
        "GasNozzle": dict(area=.001, timeConstant=0, delaySteps=0),
        "TLReservoir": dict(pressure=1e5, temperature=293.15),
        "TLFlowSource": dict(flowRate=1e-4),
        "TLPump": dict(pressureRise=1e5),
        "TLResistance": dict(R=1e9),
        "TLValve": dict(R=1e9, opening=1),
        "TLMechanicalValve": dict(R=1e9, stroke=.1, timeConstant=0, delaySteps=0),
        "TLHydraulicMotor": dict(Dconst=2e-5, leakage=1e-12, timeConstant=0, delaySteps=0),
        "TLPipe": dict(D=.01, L=1, viscosity=.001),
        "TLChamber": dict(V=.001, timeConstant=0, delaySteps=0),
        "TPReservoir": dict(pressure=101325, specificEnthalpy=83600),
        "TPMassFlowSource": dict(massFlowRate=.001),
        "TPResistance": dict(R=1e7),
        "TPValve": dict(R=1e7, opening=1),
        "TPTurbine": dict(R=1e7, efficiency=.8, nominalSpeed=100 * pi, timeConstant=0, delaySteps=0),
        "TPChamber": dict(mass=.1, timeConstant=0, delaySteps=0),
        "TPReceiverAccumulator": dict(V=.01, timeConstant=0, delaySteps=0),
    }
    params["Resistor"]["R"] = -100
    params["Capacitor"]["C"] = 0
    params["Inductor"]["L"] = 0
    params["ResistorWithHeatTransfer"].update(R=0, delaySteps=4)
    params["TemperatureSource"]["T0"] = -10
    params["HeatFlowRateSource"]["Q0"] = -0.5
    params["RadiativeHeatTransfer"]["epsilon"] = 0
    params["IdealClosingSwitch"].update(control=1, Ron=0, Goff=0)
    params["MOSFET"].update(Vth=0, Goff=0)
    params["PMSM"].update(N=1, psiM=0, Rs=0, J=0, B=0, theta0=-0.2)
    params["SineCurrent"].update(I=-0.4, f=0, phase=-0.2)
    assert validate_diagram(diagram) == diagram
    assert all("initial" not in block for block in diagram["blocks"])


@pytest.mark.parametrize("overrides", [{}, {"timeConstant": 0.2}, {"delaySteps": 3}])
def test_legacy_drive_parameters(diagram, overrides):
    drives = [b for b in diagram["blocks"] if b["id"]
              in ("Motor", "TInterface", "RInterface")]
    for block in drives:
        del block["parameters"]["timeConstant"], block["parameters"]["delaySteps"]
        block["parameters"].update(overrides)
    parts, _ = physical_parts(validate_diagram(diagram))
    params = {part["name"]: part["parameters"] for part in parts}
    for block in drives:
        for key in ("timeConstant", "delaySteps"):
            assert params[block["name"]][key] == overrides.get(key, 0)
            assert (key in block["parameters"]) == (key in overrides)


def test_pin_domains_and_initial_defaults():
    sensor_domains = {
        "ES": "electrical", "TPS": "threePhase", "TS": "thermal", "TrS": "translational",
        "RS": "rotational", "MBS": "multibody", "ILS": "isothermalLiquid",
        "TLS": "thermalLiquid", "TPFS": "twoPhaseFluid",
    }
    for entry in CATALOG:
        prefix = entry["prefix"]
        if prefix in sensor_domains:
            pins = dict.fromkeys(("p", "n", "ref"), sensor_domains[prefix])
            initial = {}
        elif prefix == "Tr":
            pins = dict.fromkeys(("p1", "n1", "p2", "n2", "ct"), "electrical")
            initial = dict(v1=0, i1=0, v2=0, i2=0, iCT=0)
        elif prefix == "DCDC":
            pins = dict.fromkeys(("p1", "n1", "p2", "n2"), "electrical")
            initial = dict(v1=0, i1=0, v2=0, i2=0)
        elif prefix == "NL":
            pins = dict(p="electrical", n="electrical")
            initial = dict(v=0, i=0, flux=0, iMag=0)
        elif prefix == "NTr":
            pins = dict.fromkeys(("p1", "n1", "p2", "n2"), "electrical")
            initial = dict(v1=0, i1=0, v2=0, i2=0, flux=0, iMag=0)
        elif prefix in ("PMOS", "NJFET", "PJFET"):
            pins = dict.fromkeys(("D", "G", "S"), "electrical")
            initial = dict(v=0, i=0, vGS=0)
            if prefix != "PMOS":
                initial["iG"] = 0
        elif prefix == "Cell":
            pins = dict(p="electrical", n="electrical", heatPort="thermal")
            initial = dict(v=0, i=0, T=288.15, Q_flow=0, soc=.78, vRC=0)
        elif prefix == "TL":
            pins = dict.fromkeys(("p1", "n1", "p2", "n2"), "electrical")
            initial = {}
        elif prefix in ("Vac3ph", "YLoad", "DeltaLoad", "RLC", "TL3ph"):
            pins = {"abc": "threePhase"}
            if prefix in ("Vac3ph", "YLoad"):
                pins["n"] = "electrical"
            if prefix in ("TL3ph", "RLC"):
                pins["out"] = "threePhase"
            initial = {}
            if prefix in ("YLoad", "DeltaLoad", "RLC"):
                initial = dict(iLa=0, iLb=0, iLc=0, vCa=0, vCb=0, vCc=0)
        elif prefix in ("Q", "Qheat"):
            pins = {"D": "electrical", "G": "electrical", "S": "electrical"}
            initial = {"v": 0, "i": 0}
        elif prefix in ("IGBT", "IGBTheat"):
            pins = {"C": "electrical", "G": "electrical", "E": "electrical"}
            initial = {"v": 0, "i": 0}
        elif prefix in ("Th", "Thheat"):
            pins = dict.fromkeys(("A", "G", "K"), "electrical")
            initial = dict(v=0, i=0, vGK=0, iGK=0, vControl=0)
        elif prefix in ("OpAmp", "Cmp"):
            pins = dict.fromkeys(("p", "n", "out") if prefix == "OpAmp" else (
                "p", "out", "ref"), "electrical")
            initial = {"v": 0, "i": 0}
        elif prefix == "Motor":
            pins = {"p": "electrical", "n": "electrical",
                    "flange": "rotational", "support": "rotational"}
            initial = {"v": 0, "i": 0, "phi": 0, "w": 0, "tau": 0}
        elif prefix == "Stepper":
            pins = dict(ap="electrical", an="electrical", bp="electrical", bn="electrical",
                        R="rotational", C="rotational")
            initial = dict(ia=0, ib=0, phi=0, w=0, tau=0)
        elif prefix in ("PMSM", "BLDC", "IM"):
            pins = {"abc": "threePhase", "n": "electrical", "R": "rotational",
                    "C": "rotational", "abc2": "threePhase"}
            initial = dict(i0=0, phi=0, w=0, tau=0)
            if prefix == "PMSM":
                initial.update(id=0, iq=0)
            else:
                initial.update(iAlpha=0, iBeta=0)
                if prefix == "IM":
                    initial.update(psiAlpha=0, psiBeta=0)
        elif prefix in ("GroundedNeutral", "PhasePermute", "PhaseSplitter"):
            pins, initial = {"abc": "threePhase"}, {}
            if prefix == "PhasePermute":
                pins["out"] = "threePhase"
            elif prefix == "PhaseSplitter":
                pins.update(a="electrical", b="electrical", c="electrical")
        elif prefix in ("JetForce", "IntakeDrag"):
            pins = dict(A="gas", B="gas", frame_b="multibody",
                        frame_a="multibody")
            initial = {}
        elif prefix in ("TInterface", "RInterface", "PropellerForce"):
            linear = prefix == "TInterface"
            domain = "translational" if linear else "rotational"
            pins = dict(p=domain, n=domain, frame_b="multibody",
                        frame_a="multibody")
            initial = dict(s=0, v=0, f=0) if linear else dict(
                phi=0, w=0, tau=0)
        elif prefix == "Body":
            pins = {"frame_a": "multibody"}
            initial = dict(x=0, y=0, z=0, qw=1, qx=0, qy=0, qz=0,
                           vx=0, vy=0, vz=0, wx=0, wy=0, wz=0)
        elif prefix == "FixedWingForce":
            pins = {"frame_b": "multibody"}
            initial = dict(speed=0, alpha=0, lift=0, drag=0, fx=0, fy=0, fz=0)
        elif prefix == "FlexibleBeam":
            pins = {"frame_a": "multibody", "frame_b": "multibody"}
            initial = {}
            assert entry["measurements"] == dict(arcLength="m", energy="J", fx="N", fy="N", fz="N",
                                                 tx="N·m", ty="N·m", tz="N·m")
        elif prefix in ("MagicFormulaTire3D", "FialaTire3D", "BrushTire3D"):
            pins = {"frame_a": "multibody", "frame_b": "multibody"}
            initial = dict(gap=0, slip=0, alpha=0, camber=0, fx=0,
                           fy=0, fz=0, mx=0, my=0, mz=0, v=0, w=0)
        elif prefix in ("WorldForce", "WorldTorque", "Fixed"):
            pins, initial = {"frame_b": "multibody"}, {}
        elif entry["modelicaClass"].startswith("Modelica.MultiBody."):
            pins = {"frame_a": "multibody", "frame_b": "multibody"}
            initial = {
                "Prismatic": dict(s=0, v=0), "Revolute": dict(phi=0, w=0),
                "Cylindrical": dict(s=0, v=0, phi=0, w=0),
                "Universal": dict(phi1=0, phi2=0, w1=0, w2=0),
                "Planar": dict(s1=0, v1=0, s2=0, v2=0, phi=0, w=0),
                "Spherical": dict(qw=1, qx=0, qy=0, qz=0, wx=0, wy=0, wz=0),
                "FixedTranslation": {}, "FixedRotation": {},
                "ContactForce": dict(gap=0, fn=0, ft=0, fx=0, fy=0, fz=0),
            }[prefix]
        elif entry["modelicaClass"].startswith("Modelica.Thermal."):
            pins = {"p": "thermal"}
            if prefix not in ("Mass", "Ins", "Tref"):
                pins["n"] = "thermal"
            initial = {"T": 293.15 if prefix == "Mass" else 0, "Q_flow": 0}
        elif prefix == "Engine":
            pins = dict(B="rotational", F="rotational")
            initial = {}
            assert entry["measurements"] == dict(phiB="rad", wB="rad/s", tauB="N·m", phiF="rad", wF="rad/s",
                                                 tauF="N·m", w="rad/s", trq="N·m", availableTorque="N·m",
                                                 actualThrottle="", P="W", FC="kg/s")
        elif entry["type"] in LINEAR_DRIVES:
            *shafts, linear = LINEAR_DRIVES[entry["type"]][1].split()
            pins = dict.fromkeys(shafts, "rotational")
            pins[linear] = "translational"
            initial = {}
            measurements = {k + pin: unit for pin in shafts
                            for k, unit in (("phi", "rad"), ("w", "rad/s"), ("tau", "N·m"))}
            measurements.update(
                {k + linear: unit for k, unit in (("s", "m"), ("v", "m/s"), ("f", "N"))})
            if prefix == "Sync":
                measurements.update(
                    X1="m", X2="m", slip="rad/s", coneTorque="N·m", dogTorque="N·m")
            elif prefix in ("Tire", "FialaTire", "BrushTire"):
                measurements.update(slip="", fx="N")
            elif prefix == "Helical":
                measurements.update(thrust="N")
            elif prefix == "ForceClutch":
                measurements.update(
                    normalForce="N", slip="rad/s", clutchTorque="N·m", M="")
            assert entry["measurements"] == dict(measurements, lossPower="W")
        elif entry["type"] in GEARS:
            pins = dict.fromkeys(GEARS[entry["type"]][1].split(), "rotational")
            initial = {}
            measurements = {k + pin: unit for pin in pins
                            for k, unit in (("phi", "rad"), ("w", "rad/s"), ("tau", "N·m"))}
            if prefix == "Gear":
                measurements.update(backlashPosition="m")
            if prefix == "LSD":
                measurements.update(slip="rad/s", clutchTorque="N·m")
            assert entry["measurements"] == dict(measurements, lossPower="W")
        elif entry["modelicaClass"].startswith("Modelica.Mechanics."):
            domain = entry["modelicaClass"].split(".")[2].lower()
            pins = {"p": domain}
            if prefix not in ("Ref", "RRef", "Free", "RFree"):
                pins["n"] = domain
            initial = {"s": 0, "v": 0, "f": 0} if domain == "translational" else {
                "phi": 0, "w": 0, "tau": 0}
        elif entry["modelicaClass"].startswith("Modelica.IsothermalLiquid."):
            pins, initial = liquid_pins_and_initial(entry)
        elif entry["modelicaClass"].startswith("Modelica.TwoPhaseFluid."):
            ports = {"TPRes": ("A",), "TPRec": (
                "AL", "BL", "AV", "BV")}.get(prefix, ("A", "B"))
            pins = dict.fromkeys(ports, "twoPhaseFluid")
            if prefix in ("TPTank", "TPRec"):
                pins["heatPort"] = "thermal"
            initial = {"TPRec": {"M": 1, "U": 430000},
                       "TPTank": {"h": 83600}}.get(prefix, {})
            if prefix == "Turbine":
                pins.update(p="rotational", n="rotational")
                initial = dict(phi=0, w=0, tau=0)
        elif entry["modelicaClass"].startswith("Modelica.Gas."):
            pins = {"A": "gas"}
            if prefix != "GRes":
                pins["B"] = "gas"
            initial = dict(P=101325., T=293.15) if prefix in (
                "Burner", "GTank") else {}
            if prefix == "Burner":
                pins["fuel"] = "thermalLiquid"
            if prefix == "GTank":
                pins["heatPort"] = "thermal"
            if prefix == "GNozzle":
                pins.update(p="translational", n="translational")
                initial = dict(s=0, v=0, f=0)
            if prefix in ("GComp", "GTurb"):
                pins.update(p="rotational", n="rotational")
                initial = dict(phi=0, w=0, tau=0)
        elif entry["modelicaClass"].startswith("Modelica.ThermalLiquid."):
            pins = {"A": "thermalLiquid"}
            if prefix != "TLRes":
                pins["B"] = "thermalLiquid"
            if prefix == "TLTank":
                pins["heatPort"] = "thermal"
            initial = {"T": 293.15} if prefix in ("TLPipe", "TLTank") else {}
            if prefix == "TLThrottle":
                pins.update(p="translational", n="translational")
                initial = dict(s=0, v=0, f=0)
            if prefix == "TLMotor":
                pins.update(p="rotational", n="rotational")
                initial = dict(phi=0, w=0, tau=0)
        else:
            pins = {"p": "electrical"} if prefix == "GND" else {
                "p": "electrical", "n": "electrical"}
            initial = {"v": 0, "i": 0}
        if prefix in ("Rheat", "DCDC", "Dheat", "ZDheat", "Qheat", "IGBTheat", "Thheat"):
            pins["heatPort"] = "thermal"
            initial.update(T=0, Q_flow=0)
        assert entry["pins"] == list(pins)
        assert entry["pinDomains"] == pins
        assert entry["initial"] == initial


@pytest.mark.parametrize("kind,invalid", [
    ("Prismatic", {"k": -1}), ("Revolute",
                               {"d": -1}), ("Spherical", {"k": -1}),
    ("Cylindrical", {"d_s": -1}), ("Planar",
                                   {"k_phi": -1}), ("Universal", {"d2": -1}),
    ("Cylindrical", {"nz": 0}), ("Planar", {"nz": 0}),
    ("Universal", {"n2y": 0}), ("Universal", {"n2x": -2, "n2y": 0}),
    ("FixedRotation", {"nz": 0}), ("Fixed", {"r_x": 1}),
    ("Body", {"lengthX": 0}), ("Body", {
        "lengthY": -1}), ("Body", {"lengthZ": 0}),
    ("Body", {"contactShape": 1}), ("Body", {"shape": 2, "contactShape": 2}),
    ("ContactForce", {"radius": 0.5}), ("ContactForce", {"lengthX": 1}),
    ("FixedWingForce", {"S": 0}), ("FixedWingForce",
                                   {"rho": -1}), ("FixedWingForce", {"CLmax": 0}),
    ("FixedWingForce", {"k": -1}), ("FixedWingForce", {"CD0": -.01}),
    ("ContactForce", {"k": 0}), ("ContactForce", {"c": -1}),
    ("ContactForce", {"mu": -0.1}), ("ContactForce", {"v_small": 0}),
    ("ContactForce", {"mu_static": -0.1}
     ), ("ContactForce", {"v_static": -0.001}),
    ("ContactForce", {"mu_stribeck": -0.1}), ("ContactForce", {"viscous": -1}),
    ("MagicFormulaTire3D", {"radius": 0}), ("MagicFormulaTire3D", {"k": -1}),
    ("MagicFormulaTire3D", {"c": -1}), ("MagicFormulaTire3D", {"Dy": 0}),
    ("MagicFormulaTire3D", {"vLow": 0}
     ), ("MagicFormulaTire3D", {"slipMin": .1}),
    ("MagicFormulaTire3D", {"trail": -1}),
])
def test_reject_invalid_multibody_parameters(diagram, kind, invalid):
    block = next(b for b in diagram["blocks"] if b["type"] == kind)
    block["parameters"].update(invalid)
    with pytest.raises(ValueError, match=block["name"]):
        validate_diagram(diagram)


def test_imported_body_contact_shape_and_legacy_default(diagram):
    body = next(b for b in diagram["blocks"] if b["type"] == "Body")
    body["mesh"] = "./road.obj"
    params = body["parameters"]
    params["shape"] = 3
    del params["contactShape"]
    validate_diagram(diagram)
    assert block_parameters(body)["contactShape"] == 0
    assert "contactShape" not in params
    for option in (0, 1, 2):
        params["contactShape"] = option
        validate_diagram(diagram)
        assert block_parameters(body)["contactShape"] == option
    for invalid in (-1, 1.5, 3, "1", True):
        params["contactShape"] = invalid
        with pytest.raises(ValueError, match=body["name"]):
            validate_diagram(diagram)


def test_spherical_initial_orientation_must_be_nonzero(diagram):
    joint = next(b for b in diagram["blocks"] if b["type"] == "Spherical")
    joint["initial"] = {"qw": 0}
    with pytest.raises(ValueError, match="クオータニオン"):
        validate_diagram(diagram)
    joint["initial"]["qx"] = 1
    assert validate_diagram(diagram) == diagram


@pytest.mark.parametrize("single,other", [
    ("GND", "R"), ("Mass", "Cond"), ("Ins", "Conv"), ("Tref", "Tsrc"),
    ("Ref", "F"), ("RRef", "Torque"), ("Free", "M"), ("RFree", "J"),
])
def test_single_port_blocks(diagram, single, other):
    wire = diagram["connections"][0]
    wire["from"] = {"block": other, "pin": "p"}
    wire["to"] = {"block": single, "pin": "p"}
    assert validate_diagram(diagram) == diagram
    wire["to"]["pin"] = "n"
    with pytest.raises(ValueError, match="接続端子は p を"):
        validate_diagram(diagram)


@pytest.mark.parametrize("duty", [0, 0.125, 1])
def test_pulse_duty_range_includes_endpoints(diagram, duty):
    source = next(b for b in diagram["blocks"] if b["id"] == "Pulse")
    source["parameters"].update(V=0, f=0.25, duty=duty)
    assert validate_diagram(diagram) == diagram


@pytest.mark.parametrize("invalid", [
    {"Vns": 0, "Vps": 0}, {"Vns": 3, "Vps": -3}, {"Vref": -16}, {"Vref": 16},
    {"Vin": -1}, {"f": 0}, {"R": 0}, {"k": 0.5},
])
def test_invalid_comparator_parameters(diagram, invalid):
    block = next(b for b in diagram["blocks"] if b["id"] == "Cmp")
    block["parameters"].update(invalid)
    with pytest.raises(ValueError, match=block["name"]):
        validate_diagram(diagram)


@pytest.mark.parametrize("efficiency, rated_loss", [(.8, 500), (1, 0)])
def test_converter_fixed_loss_cannot_exceed_rated_loss(diagram, efficiency, rated_loss):
    block = next(b for b in diagram["blocks"] if b["id"] == "DCDC")
    block["parameters"].update(
        Vout=0, ratedPower=2000, efficiency=efficiency, fixedLoss=rated_loss)
    assert validate_diagram(diagram) == diagram
    block["parameters"]["fixedLoss"] += .01
    with pytest.raises(ValueError, match=block["name"]):
        validate_diagram(diagram)


@pytest.mark.parametrize("prefix,invalid", [
    ("Vac3ph", {"steadyState": 2}), ("Vac3ph",
                                     {"V": -1}), ("Vac3ph", {"f": 0}),
    ("YLoad", {"mode": -1}), ("YLoad", {"mode": 2, "P": 0, "Q": 0}),
    ("DeltaLoad", {"mode": 3}), ("DeltaLoad", {"R": 0, "L": 0, "C": 0}),
    ("RLC", {"mode": 2}), ("RLC", {"mode": 1, "R": 0, "L": 0, "C": 0}),
    ("TL", {"model": 2}), ("TL", {"length": 0}), ("TL", {"sections": 0}),
    ("TL3ph", {"sections": 1.5}), ("TL3ph", {
        "sections": 33}), ("TL3ph", {"tap": 0}),
    ("TL3ph", {"R": 0, "L": 0}), ("TL3ph", {"G": -1}),
])
def test_invalid_power_network_parameters(diagram, prefix, invalid):
    block = next(b for b in diagram["blocks"] if b["id"] == prefix)
    block["parameters"].update(invalid)
    with pytest.raises(ValueError, match=block["name"]):
        validate_diagram(diagram)


def test_steady_state_source_cannot_be_changed_by_controller(diagram):
    source = next(b for b in diagram["blocks"] if b["id"] == "Vac3ph")
    source["parameters"]["steadyState"] = 1
    source["controller"] = {"read": ["va", "ia", "f"]}
    assert validate_diagram(diagram) == diagram
    source["controller"]["write"] = ["V"]
    with pytest.raises(ValueError, match=source["name"]):
        validate_diagram(diagram)


@pytest.mark.parametrize("prefix", ["ZD", "ZDheat"])
@pytest.mark.parametrize("invalid", [
    {"VZ": 0}, {"IZ": 0}, {"ZZ": 0}, {
        "Tj": -1}, {"Goff": -1}, {"Vf": -1}, {"Ron": 0},
    {"VZ": 0.05}, {"VZ": 1, "Tj": 198.15}, {"Goff": 0.001},
])
def test_invalid_zener_parameters(diagram, prefix, invalid):
    block = next(b for b in diagram["blocks"] if b["id"] == prefix)
    block["parameters"].update(invalid)
    with pytest.raises(ValueError, match=block["name"]):
        validate_diagram(diagram)


@pytest.mark.parametrize("key", ["Rs", "L", "k", "J", "B", "stepAngle"])
def test_invalid_stepper_parameters(diagram, key):
    block = next(b for b in diagram["blocks"] if b["type"] == "StepperMotor")
    block["parameters"][key] = 0 if key in ("L", "J", "stepAngle") else -1
    with pytest.raises(ValueError, match=block["name"]):
        validate_diagram(diagram)


@pytest.mark.parametrize("invalid", [{"Vth": -1}, {"Goff": -1}, {"Ron": 1}])
def test_invalid_igbt_parameters(diagram, invalid):
    block = next(b for b in diagram["blocks"] if b["id"] == "IGBT")
    block["parameters"].update(invalid)
    with pytest.raises(ValueError, match=block["name"]):
        validate_diagram(diagram)


@pytest.mark.parametrize("invalid", [
    {"VDRM": 0}, {"VRRM": 0}, {"VTM": 0.7}, {"IH": 0}, {"ITM": 0}, {"IGT": 0},
    {"VGT": 0.65}, {"vRef": 0}, {"vRef": 0.8}, {
        "TON": 0}, {"TOFF": 0}, {"Vt": 0}, {"Nbv": 0},
])
@pytest.mark.parametrize("prefix", ["Th", "Thheat"])
def test_invalid_thyristor_parameters(diagram, invalid, prefix):
    block = next(b for b in diagram["blocks"] if b["id"] == prefix)
    block["parameters"].update(invalid)
    with pytest.raises(ValueError, match=block["name"]):
        validate_diagram(diagram)


def test_mosfet_accepts_drain_gate_source_pins(diagram):
    diagram["connections"].extend(
        {"id": "link" + pin, "from": {"block": block, "pin": terminal},
         "to": {"block": "Q", "pin": pin}}
        for block, terminal, pin in [("Pulse", "p", "G"), ("Pulse", "n", "S"), ("R", "n", "D")]
    )
    assert validate_diagram(diagram) == diagram
    diagram["connections"][-1]["to"]["pin"] = "p"
    with pytest.raises(ValueError, match="D.*G.*S"):
        validate_diagram(diagram)


@pytest.mark.parametrize("terminal", ["flange", "support"])
def test_dc_motor_flange_requires_a_rotational_pin(diagram, terminal):
    wire = diagram["connections"][0]
    wire["to"] = {"block": "Motor", "pin": terminal}
    with pytest.raises(ValueError, match="直接接続"):
        validate_diagram(diagram)
    wire["from"]["block"] = "J"
    assert validate_diagram(diagram) == diagram


@pytest.mark.parametrize("order", [123, 132, 213, 231, 312, 321])
def test_phase_permutations(diagram, order):
    permute = next(b for b in diagram["blocks"] if b["type"] == "PhasePermute")
    permute["parameters"]["order"] = order
    assert validate_diagram(diagram) == diagram


def test_three_phase_connections_and_motor_initials(diagram):
    motor = next(b for b in diagram["blocks"] if b["type"] == "PMSM")
    motor["initial"] = dict(id=2, iq=-3, i0=0.5, phi=1, w=20, tau=0)
    for i, (source, pin, target, other) in enumerate([
        ("V", "p", "PhaseSplitter", "a"), ("PhaseSplitter",
                                           "abc", "PhasePermute", "abc"),
        ("PhasePermute", "out", "PMSM", "abc"), ("PMSM",
                                                 "abc2", "GroundedNeutral", "abc"),
        ("PMSM", "R", "J", "p"), ("PMSM", "C", "RRef", "p"),
    ]):
        diagram["connections"].append({"id": f"phase{i}", "from": {"block": source, "pin": pin},
                                       "to": {"block": target, "pin": other}})
    assert validate_diagram(diagram) == diagram
    diagram["connections"][0]["to"] = {"block": "PMSM", "pin": "abc"}
    with pytest.raises(ValueError, match="電気.*三相交流"):
        validate_diagram(diagram)


@pytest.mark.parametrize("block, initial", [
    ("YLoad", {"iLa": True}), ("DeltaLoad", {
        "vCb": float("inf")}), ("RLC", {"va": 1}),
    ("PMSM", {"id": True}), ("PMSM", {
        "i0": float("nan")}), ("PMSM", {"ia": 1}),
    ("BLDC", {"ea": 1}), ("BLDC", {"iBeta": True}),
    ("IM", {"psiAlpha": True}), ("IM", {
        "iBeta": float("nan")}), ("IM", {"ia": 1}),
    ("PMSM", {"v": 1}), ("PMSM", {"Te": 0}), ("PhaseSplitter", {"i": 1}),
])
def test_invalid_three_phase_initials(diagram, block, initial):
    next(b for b in diagram["blocks"] if b["id"] == block)["initial"] = initial
    with pytest.raises(ValueError, match=block + "1"):
        validate_diagram(diagram)


@pytest.mark.parametrize("prefix, pin", [
    ("DCDC", "p1"), ("DCDC", "p2"),
    ("Rheat", "n"), ("Dheat", "p"), ("Qheat",
                                     "D"), ("IGBTheat", "C"), ("Thheat", "K"),
])
def test_heat_port_connects_only_to_thermal_pins(diagram, prefix, pin):
    wire = diagram["connections"][0]
    wire["to"] = {"block": prefix, "pin": pin}
    thermal_wire = {"id": "heat", "from": {"block": prefix, "pin": "heatPort"},
                    "to": {"block": "Mass", "pin": "p"}}
    diagram["connections"].append(thermal_wire)
    assert validate_diagram(diagram) == diagram
    thermal_wire["from"]["pin"] = pin
    with pytest.raises(ValueError, match="電気端子と熱端子"):
        validate_diagram(diagram)
    thermal_wire["from"]["pin"] = "heatPort"
    wire["to"]["pin"] = "heatPort"
    with pytest.raises(ValueError, match="電気端子と熱端子"):
        validate_diagram(diagram)


def test_simulation_settings_and_initial_values(diagram):
    assert DEFAULT_SETTINGS == {
        "time_step": 0.001, "end_time": 1, "solver": "rk4", "simulation_mode": "normal"}
    diagram["settings"] = DEFAULT_SETTINGS.copy()
    for block in diagram["blocks"]:
        block["initial"] = COMPONENTS[block["type"]]["initial"].copy()
        if "v" in block["initial"]:
            block["initial"]["v"] = -1.25
    assert validate_diagram(diagram) == diagram
    diagram["settings"].update(solver="euler", end_time=0)
    assert validate_diagram(diagram) == diagram


def test_controller_signals_and_decimal_period(diagram):
    diagram["settings"] = {**DEFAULT_SETTINGS,
                           "time_step": 0.01, "controller_time_step": 0.07}
    for block in diagram["blocks"]:
        params = [] if block["type"] == "PhasePermute" else [
            k for k, v in block["parameters"].items() if not isinstance(v, list)]
        if block["id"] in ("NLSpring", "NLRSpring", "NLDamp", "NLRDamp"):
            params = [k for k in params if k == "preload"]
        variables = COMPONENTS[block["type"]]["initial"]
        if block["type"] in ("Body", "Spherical"):
            variables = [v for v in variables if v not in (
                "qw", "qx", "qy", "qz")] + ["q"]
        if block["type"] == "PMSM":
            variables = [*variables, "ia", "ib", "ic",
                         "va", "vb", "vc", "vd", "vq", "v0", "Te"]
        if block["type"] in ("InductionMotor", "BLDC"):
            variables = [*variables, "ia", "ib", "ic", "va",
                         "vb", "vc", "vAlpha", "vBeta", "v0", "Te"]
            if block["type"] == "BLDC":
                variables.extend(("ea", "eb", "ec"))
        if block["id"] == "TL":
            variables = ["v1", "i1", "v2", "i2"]
        if block["id"] == "PropellerForce":
            variables = [*variables, "D", "T", "Q"]
        if (block["type"] in GEARS or block["type"] in LINEAR_DRIVES
                or block["id"] in ("Clutch", "Converter", "Transmission", "Engine", "JetForce", "IntakeDrag")):
            variables = [*variables, *
                         COMPONENTS[block["type"]]["measurements"]]
        if block["id"] in ("Vac3ph", "YLoad", "DeltaLoad", "TL3ph", "RLC"):
            variables = [*variables, "va", "vb", "vc", "ia", "ib", "ic"]
            if block["id"] == "TL3ph":
                variables.extend(("va2", "vb2", "vc2", "ia2", "ib2", "ic2"))
        delay_keys = ("timeConstant",
                      "delaySteps") if "delaySteps" in params else ()
        block["controller"] = {"read": [*params, *variables],
                               "write": [p for p in params if p not in delay_keys]}
        if block["id"] in ("NL", "NTr"):
            block["controller"]["write"] = [
                p for p in params if p not in ("coreMode", "L2")]
        if block["id"] == "Clutch":
            block["controller"]["write"] = [
                p for p in params if p not in ("unidirectional", "initialLocked")]
        if block["type"] in GEARS:
            block["controller"]["write"] = [
                "efficiency"] if block["id"] == "VariableEffGear" else []
        if block["type"] in LINEAR_DRIVES:
            block["controller"]["write"] = {
                "FialaTire": ["normalLoad", "Cx", "muStatic", "muSliding"],
                "BrushTire": ["normalLoad", "Cx", "muStatic", "muSliding"],
                "Tire": ["normalLoad", "B", "C", "D", "E"], "Helical": [], "ForceClutch": [],
            }.get(block["id"], ["temperature"])
        if block["id"] == "Engine":
            block["controller"]["write"] = ["throttle", "torqueCommand",
                                            "torqueLoss", "idleSpeed", "redlineSpeed"]
        if block["id"] == "Transmission":
            block["controller"]["write"] = [
                p for p in params if p not in ("reverse", "losses")]
        if block["id"] == "Vac3ph":
            block["controller"]["write"] = ["V", "f", "phase"]
        if block["id"] in ("TL", "YLoad", "DeltaLoad", "TL3ph", "RLC", "TPS"):
            block["controller"]["write"] = []
        if ("multibody" in COMPONENTS[block["type"]]["pinDomains"].values()
                and block["type"] not in ("WorldForce", "WorldTorque")):
            block["controller"]["write"] = []
        if block["type"] == "JetForce":
            block["controller"]["write"] = ["area", "intakeDrag"]
        if block["type"] == "FixedWingForce":
            block["controller"]["write"] = ["incidence"]
    assert validate_diagram(diagram) == diagram
    for block in diagram["blocks"]:
        if block["id"] in ("V", "I"):
            block["controller"]["write"] = [block["id"].lower()]
    assert validate_diagram(diagram) == diagram


@pytest.mark.parametrize("period", [None, True, "1", 0, -1, 0.005, 0.025, float("nan"), float("inf")])
def test_invalid_controller_period(diagram, period):
    diagram["settings"] = {**DEFAULT_SETTINGS,
                           "time_step": 0.01, "controller_time_step": period}
    with pytest.raises(ValueError, match="コントローラ"):
        validate_diagram(diagram)


@pytest.mark.parametrize("block, options", [
    ("R", None), ("R", {"mode": "read"}), ("R", {"read": "R"}),
    ("R", {"read": ["R", "R"]}), ("R", {"write": ["R", "R"]}),
    ("R", {"read": [{}]}), ("R", {"read": ["C"]}), ("R", {"write": ["v"]}),
    ("V", {"write": ["i"]}), ("V", {
        "write": ["V", "v"]}), ("GND", {"write": ["v"]}),
    ("I", {"write": ["v"]}), ("I", {"write": ["I", "i"]}),
    ("Vac", {"write": ["v"]}), ("Iac", {
        "write": ["i"]}), ("SW", {"write": ["i"]}),
    ("Pulse", {"write": ["v"]}), ("Q", {"write": ["control"]}),
    ("NL", {"write": ["coreMode"]}), ("NTr", {"write": ["L2"]}),
    ("NLSpring", {"write": ["interpolation"]}
     ), ("NLRSpring", {"read": ["inputTable"]}),
    ("NLDamp", {"write": ["coefficients"]}
     ), ("NLRDamp", {"write": ["symmetry"]}),
    ("Transmission", {"write": ["reverse"]}
     ), ("Transmission", {"write": ["losses"]}),
    ("Engine", {"write": ["maxPower"]}), ("Engine", {"read": ["speedTable"]}),
    ("Gear", {"write": ["ratio"]}), ("VariableEffGear",
                                     {"write": ["minEfficiency"]}),
    ("Screw", {"read": ["backEfficiencyTable"]}
     ), ("Rack", {"write": ["pitch"]}),
    ("Sync", {"write": ["maxTorque"]}), ("Sync", {"read": ["frictionTable"]}),
    ("Sync", {"read": ["maxTorqueTable"]}), ("Sync",
                                             {"write": ["staticFrictionTable"]}),
    ("Helical", {"write": ["helixAngle"]}
     ), ("ForceClutch", {"write": ["friction"]}),
    ("LSD", {"read": ["speedTable"]}), ("Ravigneaux", {"write": ["wSL"]}),
    ("NTr", {"read": ["fieldTable"]}), ("NL", {"write": ["currentTable"]}),
    ("Tr", {"read": ["v"]}), ("Tr", {"write": ["iCT"]}),
    ("DCDC", {"write": ["Q_flow"]}), ("DCDC", {"write": ["v2"]}),
    ("Rheat", {"write": ["delaySteps"]}), ("Rheat", {"write": ["Q_flow"]}),
    ("Motor", {"write": ["timeConstant"]}
     ), ("Motor", {"write": ["delaySteps"]}),
    ("Cylinder", {"write": ["timeConstant"]}
     ), ("Pump", {"write": ["delaySteps"]}),
    ("TLTank", {"write": ["delaySteps"]}
     ), ("TPRec", {"write": ["timeConstant"]}),
    ("TLThrottle", {"write": ["liftFraction"]}
     ), ("TLMotor", {"write": ["timeConstant"]}),
    ("Turbine", {"read": ["shaftPower"]}
     ), ("Turbine", {"write": ["shaftPower"]}),
    ("Turbine", {"write": ["delaySteps"]}),
    ("PMSM", {"write": ["id"]}), ("PMSM", {
        "write": ["Te"]}), ("PMSM", {"read": ["v"]}),
    ("BLDC", {"write": ["ea"]}), ("BLDC", {"read": ["vd"]}),
    ("IM", {"write": ["psiBeta"]}), ("IM", {
        "write": ["Te"]}), ("IM", {"read": ["iq"]}),
    ("PhasePermute", {"read": ["order"]}
     ), ("PhasePermute", {"write": ["order"]}),
    ("PhaseSplitter", {"read": ["i"]}), ("GroundedNeutral", {"read": ["v"]}),
    ("TPS", {"write": ["movingAverageTime"]}),
    ("Vac3ph", {"read": ["P"]}), ("Vac3ph", {"write": ["P"]}),
    ("Vac3ph", {"write": ["steadyState"]}), ("TL", {"write": ["length"]}),
    ("YLoad", {"write": ["P"]}), ("DeltaLoad", {"write": ["R"]}),
    ("RLC", {"write": ["C"]}), ("TL3ph", {"write": ["tap"]}),
    ("TInterface", {"write": ["timeConstant"]}
     ), ("RInterface", {"write": ["delaySteps"]}),
    ("Qsrc", {"write": ["Q_flow"]}), ("Mass", {"write": ["T"]}),
    ("Mass", {"read": ["i"]}), ("R", {"read": ["T"]}),
    ("TLRes", {"read": ["qB"]}), ("TLTank", {"write": ["Q_flow"]}),
    ("Fixed", {"write": ["r_x"]}), ("Fixed", {"read": ["r_x"]}),
    ("Body", {"read": ["qw"]}), ("Body", {"read": ["q", "qx"]}),
    ("Spherical", {"read": ["qy"]}), ("Spherical", {"read": ["qz"]}),
    ("Body", {"write": ["q"]}), ("Spherical", {"write": ["q"]}),
    ("Revolute", {"read": ["q"]}),
    ("Spherical", {"write": ["offset_x"]}), ("Cylindrical", {"write": ["nz"]}),
    ("FixedWingForce", {"write": ["lift"]}
     ), ("FixedWingForce", {"write": ["S"]}),
    ("ContactForce", {"write": ["k"]}), ("ContactForce", {"write": ["fn"]}),
    ("MagicFormulaTire3D", {"write": ["fx"]}),
])
def test_invalid_controller_signals(diagram, block, options):
    next(b for b in diagram["blocks"] if b["id"]
         == block)["controller"] = options
    with pytest.raises(ValueError, match=block + "1"):
        validate_diagram(diagram)


@pytest.mark.parametrize("settings", [
    None, [], {}, {"time_step": 1, "end_time": 0},
    {**DEFAULT_SETTINGS, "extra": 1},
    {**DEFAULT_SETTINGS, "time_step": 0},
    {**DEFAULT_SETTINGS, "time_step": -1},
    {**DEFAULT_SETTINGS, "time_step": float("inf")},
    {**DEFAULT_SETTINGS, "time_step": True},
    {**DEFAULT_SETTINGS, "end_time": -0.1},
    {**DEFAULT_SETTINGS, "end_time": float("nan")},
    {**DEFAULT_SETTINGS, "end_time": "0"},
    {**DEFAULT_SETTINGS, "solver": "unsupported"},
    {**DEFAULT_SETTINGS, "solver": []},
    {**DEFAULT_SETTINGS, "simulation_mode": "unsupported"},
    {**DEFAULT_SETTINGS, "simulation_mode": None},
    {**DEFAULT_SETTINGS, "simulation_mode": True},
])
def test_invalid_simulation_settings(diagram, settings):
    diagram["settings"] = settings
    with pytest.raises(ValueError):
        validate_diagram(diagram)


@pytest.mark.parametrize("initial", [
    None, {"v": 1}, {"i": 1}, {"v": 0, "i": 0, "other": 1},
    {"v": float("nan"), "i": 0}, {"v": 0, "i": float("inf")},
    {"v": True, "i": 0}, {"v": 0, "i": "0"},
])
def test_invalid_initial_values(diagram, initial):
    diagram["blocks"][0]["initial"] = initial
    with pytest.raises(ValueError, match="初期"):
        validate_diagram(diagram)


def test_partial_thermal_initial_values(diagram):
    blocks = {b["id"]: b for b in diagram["blocks"]}
    blocks["Mass"]["initial"] = {"T": 0}
    blocks["Cond"]["initial"] = {"T": -10}
    blocks["Rheat"]["initial"] = {"i": -0.1, "Q_flow": -2}
    assert validate_diagram(diagram) == diagram


@pytest.mark.parametrize("prefix, initial", [
    ("Mass", {"T": -1}), ("Mass", {"v": 0}), ("Cond", {"T": float("nan")}),
    ("Ins", {"Q_flow": True}), ("Rheat", {"other": 1}), ("Rheat", None),
])
def test_invalid_thermal_initial_values(diagram, prefix, initial):
    next(b for b in diagram["blocks"] if b["id"]
         == prefix)["initial"] = initial
    with pytest.raises(ValueError, match="初期"):
        validate_diagram(diagram)


def test_reversed_connection_is_duplicate(diagram):
    first = diagram["connections"][0]
    diagram["connections"].append(
        {"id": "wire3", "from": first["to"], "to": first["from"]})
    with pytest.raises(ValueError, match="重複"):
        validate_diagram(diagram)


@pytest.mark.parametrize("change", [
    {"type": "Unknown"}, {"type": "Ground"}, {"type": []},
    {"name": "R1"}, {"name": "equation"},
    {"name": "1source"}, {"id": "R"}, {"rotation": 45}, {"rotation": False},
    {"x": float("nan")}, {"y": 10**400}, {"parameters": {}},
    {"parameters": {"V": True}}, {"parameters": {"V": float("inf")}},
    {"type": "Inductor", "parameters": {"L": -1}},
])
def test_invalid_block(diagram, change):
    next(block for block in diagram["blocks"]
         if block["id"] == "V").update(change)
    with pytest.raises(ValueError):
        validate_diagram(diagram)


@pytest.mark.parametrize("prefix, key, value", [
    ("Tr", "n", 0), ("Tr", "n", -1), ("Tr", "n", True), ("Tr", "n", float("inf")),
    ("DCDC", "Vout", -1), ("DCDC", "ratedPower", 0), ("DCDC", "fixedLoss", -1),
    ("DCDC", "efficiency", 0), ("DCDC", "efficiency", 1.01),
    ("SW", "control", -1), ("SW", "control", 0.5), ("SW", "control", 2),
    ("SW", "control", True), ("SW", "Ron", -1e-6), ("SW", "Goff", -1e-6),
    ("Pulse", "V", -0.1), ("Pulse", "f", 0), ("Pulse", "f", -1),
    ("Pulse", "duty", -0.01), ("Pulse", "duty", 1.01), ("Pulse", "duty", True),
    ("Triangle", "Vmax", 0), ("Triangle", "Vmin",
                              6), ("Triangle", "Vmin", float("-inf")),
    ("Triangle", "f", 0), ("Triangle", "f", -1),
    ("Pulse", "duty", float("nan")), ("Q", "Vth", -0.1), ("Q", "Ron", 0),
    ("Q", "Ron", -0.01), ("Q", "Goff", -1e-6),
    ("Motor", "R", -1), ("Motor", "L", 0), ("Motor", "J", 0),
    ("PMSM", "N", 0), ("PMSM", "N", 1.5), ("PMSM", "N", True),
    ("PMSM", "psiM", -0.1), ("PMSM", "Ld",
                             0), ("PMSM", "Lq", -1), ("PMSM", "L0", 0),
    ("PMSM", "Rs", -1), ("PMSM", "J", -1), ("PMSM",
                                            "B", -1), ("PMSM", "theta0", float("nan")),
    ("BLDC", "N", 1.5), ("BLDC", "N", 0), ("BLDC", "Rs", -1), ("BLDC", "L", 0),
    ("BLDC", "k", -1), ("BLDC", "J", 0), ("BLDC",
                                          "B", -1), ("BLDC", "theta0", float("inf")),
    ("IM", "N", 1.5), ("IM", "Rs", -1), ("IM", "Rr", 0), ("IM", "Lls", 0),
    ("IM", "Llr", -1), ("IM", "Lm", 0), ("IM", "J", -1), ("IM", "B", -1),
    ("PhasePermute", "order", 112), ("PhasePermute", "order", 234),
    ("PhasePermute", "order", 123.4), ("PhasePermute", "order", "231"),
    ("I", "I", None), ("Vac", "V", True), ("Vac", "f", float("inf")),
    ("Iac", "I", "1"), ("Iac", "phase", float("nan")),
])
def test_invalid_electrical_parameter(diagram, prefix, key, value):
    block = next(b for b in diagram["blocks"] if b["id"] == prefix)
    block["parameters"][key] = value
    with pytest.raises(ValueError, match=key):
        validate_diagram(diagram)


@pytest.mark.parametrize("prefix", [
    "Motor", "TInterface", "RInterface", "Cylinder", "Pump", "TLTank", "TLThrottle", "TLMotor", "TPTank", "TPRec",
    "Turbine", "GTank",
])
@pytest.mark.parametrize("key, value", [
    ("timeConstant", -0.1), ("timeConstant", float("inf")), ("timeConstant", True),
    ("delaySteps", -1), ("delaySteps", 0.5), ("delaySteps", True),
])
def test_invalid_drive_delay(diagram, prefix, key, value):
    block = next(b for b in diagram["blocks"] if b["id"] == prefix)
    block["parameters"][key] = value
    with pytest.raises(ValueError, match=key):
        validate_diagram(diagram)


@pytest.mark.parametrize("prefix, key, value", [
    ("Cond", "k", 0), ("Cond", "A", 0), ("Cond", "L", 0),
    ("Conv", "h", -1), ("Conv", "A", 0), ("Rad", "A", 0),
    ("Rad", "epsilon", -0.01), ("Rad", "epsilon", 1.01),
    ("Mass", "m", 0), ("Mass", "c", -1), ("Rth", "R", 0),
    ("Rheat", "R", -1), ("Rheat", "tau", -1), ("Rheat", "delaySteps", -1),
    ("Rheat", "delaySteps", 0.5), ("Rheat", "delaySteps", True),
    ("Dheat", "tau", -1), ("Qheat", "delaySteps", 0.5),
    ("IGBTheat", "tau", -1), ("Thheat", "delaySteps", -1),
])
def test_invalid_thermal_parameter(diagram, prefix, key, value):
    block = next(b for b in diagram["blocks"] if b["id"] == prefix)
    block["parameters"][key] = value
    with pytest.raises(ValueError, match=key):
        validate_diagram(diagram)


@pytest.mark.parametrize("key", ["Vt", "Maxexp", "R"])
def test_positive_diode_parameters(diagram, key):
    diode = next(
        block for block in diagram["blocks"] if block["type"] == "Diode")
    diode["parameters"][key] = 0
    with pytest.raises(ValueError, match=key):
        validate_diagram(diagram)


@pytest.mark.parametrize("change", [
    {"id": "wire2"}, {"from": {"block": "R", "pin": "p"}},
    {"to": {"block": "unknown", "pin": "n"}}, {
        "to": {"block": "R", "pin": "q"}}, {"from": {"block": "R", "pin": []}},
    {"points": None}, {"points": [{"x": 0, "y": "bad"}]},
])
def test_invalid_connection(diagram, change):
    diagram["connections"][0].update(change)
    with pytest.raises(ValueError):
        validate_diagram(diagram)
