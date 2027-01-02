"""Validation of isothermal liquid components, signals and actuator commands."""

from types import SimpleNamespace

import pytest

from src.python_modelica.blocks import liquid
from src.python_modelica.blocks.electrical import COMPONENTS, validate_diagram
from src.python_modelica.blocks.physical import physical_parts
from src.python_modelica.simulations.controller import ControllerRuntime, controller_spec
from tests.support.circuits import circuit
from tests.support.liquid_catalog import LIQUID_GROUPS


def test_liquid_controller_can_read_every_pin_and_write_physical_parameters():
    names = [prefix + "1" for group in LIQUID_GROUPS.values()
             for _, prefix in group]
    diagram = circuit(*names)
    for block in diagram["blocks"]:
        kind = block["type"]
        entry = COMPONENTS[kind]
        signals = liquid.SIGNALS[kind]
        for pin, domain in entry["pinDomains"].items():
            if domain == "isothermalLiquid":
                assert signals["p" + pin] == "Pa"
                assert signals["q" + pin] == "m³/s"
        assert set(signals) == entry["initial"].keys(
        ) | entry.get("measurements", {}).keys()
        fixed = {"timeConstant",
                 "delaySteps"} if "delaySteps" in block["parameters"] else set()
        block["controller"] = {"read": list(signals), "write": list(
            block["parameters"].keys() - fixed)}
    assert validate_diagram(diagram) is diagram


@pytest.mark.parametrize("overrides", [{}, {"staticFrictionRatio": 1.25}])
def test_disc_brake_and_controller_share_legacy_friction_default(overrides):
    diagram = circuit("Brake1")
    brake = diagram["blocks"][0]
    del brake["parameters"]["staticFrictionRatio"]
    brake["parameters"].update(overrides)
    brake["controller"] = {
        "read": ["staticFrictionRatio"], "write": ["staticFrictionRatio"]}
    parts, _ = physical_parts(validate_diagram(diagram))
    expected = overrides.get("staticFrictionRatio", 1.0)
    assert parts[0]["parameters"]["staticFrictionRatio"] == expected
    assert controller_spec(diagram).defaults == (expected,)
    assert ("staticFrictionRatio" in brake["parameters"]) == bool(overrides)


def test_fluid_and_shaft_connections_are_distinct():
    diagram = circuit("Pump1", "Cylinder1", "J1", "M1", wires=[
        ("Pump1.A", "Cylinder1.A"), ("Pump1.p", "J1.p"), ("Cylinder1.p", "M1.p")])
    assert validate_diagram(diagram) is diagram
    diagram["connections"][0]["to"]["pin"] = "p"
    with pytest.raises(ValueError, match="等温液体"):
        validate_diagram(diagram)


@pytest.mark.parametrize("name,key,value", [
    ("Expansion1", "D_a", .02), ("Relief1",
                                 "dp_crack", 10.5e6), ("Check1", "dp_open", 0),
    ("LSPump1", "Dmin", .001), ("HydMotor1",
                                "Dconst", 0), ("HydMotor1", "Dconst", -1e-5),
    ("Brake1", "A_piston", 0), ("Brake1",
                                "mu", -.1), ("Brake1", "effectiveRadius", 0),
    ("Brake1", "staticFrictionRatio", .99), ("Brake1",
                                             "wSmall", 0), ("Brake1", "V", 0),
    ("Cylinder1", "rodDiameter", .05), ("Cushion1",
                                        "minOpening", -.1), ("Pipe1", "wallCompliance", -1e-9),
    ("Lam1", "opening", -.1), ("Lam1", "opening", 1.1), ("Orifice1", "opening", -.1),
    ("Orifice1", "opening", 1.1), ("Orifice1",
                                   "reverseRatio", -.1), ("Orifice1", "reverseRatio", 1.1),
    ("V4_3CC1", "timeConstant", 0), ("V6_3OC1", "control", 1.01),
])
def test_invalid_liquid_parameters(name, key, value):
    diagram = circuit(name)
    diagram["blocks"][0]["parameters"][key] = value
    with pytest.raises(ValueError, match=key):
        validate_diagram(diagram)


@pytest.mark.parametrize("name,key,good,bad", [
    ("Cylinder1", "s", .1, .11), ("Cylinder1", "s", 0, -.1),
    ("CircuitTank1", "volume", 1, 1.1), ("Reservoir1", "volume", 0, -.1),
    ("V4_3CC1", "spool", -1, -1.1), ("CBV1", "spool", 1, -.1),
])
def test_liquid_initial_limits(name, key, good, bad):
    diagram = circuit(name)
    block = diagram["blocks"][0]
    block["initial"] = {key: good}
    assert validate_diagram(diagram) is diagram
    block["initial"][key] = bad
    with pytest.raises(ValueError):
        validate_diagram(diagram)


def test_default_volume_must_fit_tank():
    diagram = circuit("CircuitTank1")
    tank = diagram["blocks"][0]
    tank["parameters"]["Vmax"] = .01
    with pytest.raises(ValueError, match="Vmax"):
        validate_diagram(diagram)
    tank["initial"] = {"volume": .01}
    assert validate_diagram(diagram) is diagram


@pytest.mark.parametrize("update_open", [True, False])
def test_liquid_writes_validate_new_limits_together_before_applying(tmp_path, update_open):
    targets = [("V4_3CC", "Valve", "control"),
               ("CheckValve", "Check", "dp_crack")]
    if update_open:
        targets.append(("CheckValve", "Check", "dp_open"))
    (tmp_path / "controller.py").write_text(
        "class Controller:\n"
        "    def step(self, time):\n"
        f"        return (-.5 + time, 8000 + 1000*time, 9000)[:{len(targets)}]\n", encoding="utf-8")
    controller = ControllerRuntime(
        tmp_path, reads=(), targets=targets, period=None)
    controller.set_grid(0, 1, 2)
    sim = SimpleNamespace(time=0, fixed_zeros=(
    ), Valve_control=0, Check_dp_crack=0, Check_dp_open=6000)
    if update_open:
        assert controller.apply(sim, 0)
        assert (sim.Valve_control, sim.Check_dp_crack,
                sim.Check_dp_open) == (-.5, 8000, 9000)
        sim.time = 1
    previous = vars(sim).copy()
    with pytest.raises(ValueError, match="dp_crack.*dp_open"):
        controller.apply(sim, sim.time)
    assert vars(sim) == previous


@pytest.mark.parametrize("key", ["viscosity", "density", "bulkModulus"])
@pytest.mark.parametrize("direction", ["read", "write"])
def test_liquid_properties_are_not_block_parameters(direction, key):
    diagram = circuit("Pipe1", "TLPipe1")
    pipe, other = diagram["blocks"]
    # Elasticity belongs to the pipe. Thermal Liquid keeps its own viscosity rule.
    pipe["controller"] = {direction: ["wallCompliance"]}
    other["controller"] = {direction: ["viscosity"]}
    assert validate_diagram(diagram) is diagram
    pipe["controller"] = {direction: [key]}
    with pytest.raises(ValueError, match="Pipe1"):
        validate_diagram(diagram)


@pytest.mark.parametrize("key", ["viscosity", "density", "bulkModulus"])
def test_per_block_fluid_properties_rejected(key):
    diagram = circuit("Pipe1")
    assert key not in diagram["blocks"][0]["parameters"]
    diagram["blocks"][0]["parameters"][key] = 1
    with pytest.raises(ValueError, match="Pipe1"):
        validate_diagram(diagram)
