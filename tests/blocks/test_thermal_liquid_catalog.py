"""Thermal liquid port signals, domain boundaries and physical limits."""

import pytest

from src.python_modelica.blocks.electrical import COMPONENTS, validate_diagram
from tests.support.circuits import circuit


def test_controller_can_measure_thermal_liquid_ports_and_set_parameters():
    diagram = circuit("TLRes1", "TLFlow1", "TLPump1", "TLR1", "TLValve1",
                      "TLThrottle1", "TLMotor1", "TLPipe1", "TLTank1")
    units = {"p": "Pa", "q": "m³/s", "T": "K", "H": "W"}
    for block in diagram["blocks"]:
        kind = block["type"]
        entry = COMPONENTS[kind]
        pins = ("A",) if kind == "TLReservoir" else ("A", "B")
        signals = {key + pin: unit for pin in pins for key,
                   unit in units.items()}
        if kind == "TLChamber":
            signals["Q_flow"] = "W"
        if kind == "TLMechanicalValve":
            signals["liftFraction"] = ""
        assert entry["measurements"] == signals
        block["controller"] = {
            "read": [*signals, *entry["initial"]],
            "write": list(block["parameters"].keys() - {"timeConstant", "delaySteps"}),
        }
    assert validate_diagram(diagram) is diagram


def test_thermal_liquid_valve_and_motor_use_distinct_mechanical_domains():
    diagram = circuit("TLThrottle1", "TLMotor1", "Ref1", "RRef1", wires=[
        ("TLThrottle1.B", "TLMotor1.A"), ("TLThrottle1.n",
                                          "Ref1.p"), ("TLMotor1.n", "RRef1.p"),
    ])
    assert validate_diagram(diagram) is diagram
    diagram["connections"][0]["from"]["pin"] = "p"
    diagram["connections"][0]["to"]["pin"] = "p"
    with pytest.raises(ValueError, match="並進.*回転|回転.*並進"):
        validate_diagram(diagram)


def test_only_the_chamber_heat_port_connects_to_a_thermal_network():
    diagram = circuit("TLTank1", "TLPipe1", "Mass1", "Pipe1", wires=[
        ("TLTank1.A", "TLPipe1.B"), ("TLTank1.heatPort", "Mass1.p"),
    ])
    assert validate_diagram(diagram) is diagram
    diagram["connections"][1]["from"]["pin"] = "B"
    with pytest.raises(ValueError, match="熱液体"):
        validate_diagram(diagram)
    diagram["connections"][1]["to"] = {"block": "Pipe1", "pin": "A"}
    with pytest.raises(ValueError, match="等温液体.*熱液体"):
        validate_diagram(diagram)


def test_reversed_flow_and_closed_valve_are_valid_settings():
    diagram = circuit("TLRes1", "TLFlow1", "TLValve1")
    reservoir, source, valve = diagram["blocks"]
    reservoir["parameters"].update(pressure=-100, temperature=0)
    source["parameters"]["flowRate"] = -.0001
    valve["parameters"]["opening"] = 0
    assert validate_diagram(diagram) is diagram


@pytest.mark.parametrize("name,key,value", [
    ("TLRes1", "temperature", -.01), ("TLR1", "R", 0), ("TLValve1", "R", -1),
    ("TLValve1", "opening", -.01), ("TLValve1", "opening", 1.01),
    ("TLThrottle1", "R", 0), ("TLThrottle1", "stroke", 0),
    ("TLMotor1", "Dconst", 0), ("TLMotor1", "leakage", -1e-12),
    ("TLPipe1", "D", 0), ("TLPipe1", "L", 0), ("TLPipe1", "viscosity", 0),
    ("TLTank1", "V", 0),
])
def test_invalid_thermal_liquid_parameters(name, key, value):
    diagram = circuit(name)
    diagram["blocks"][0]["parameters"][key] = value
    with pytest.raises(ValueError, match=key):
        validate_diagram(diagram)


@pytest.mark.parametrize("name", ["TLPipe1", "TLTank1"])
def test_initial_temperature_is_absolute(name):
    diagram = circuit(name)
    block = diagram["blocks"][0]
    block["initial"] = {"T": 0}
    assert validate_diagram(diagram) is diagram
    block["initial"]["T"] = -.01
    with pytest.raises(ValueError, match=name):
        validate_diagram(diagram)
