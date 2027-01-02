"""Two-phase port signals, units, controller settings and physical limits."""

import pytest

from src.python_modelica.blocks.electrical import COMPONENTS, validate_diagram
from tests.support.circuits import circuit


def test_two_phase_controller_signals_and_units():
    diagram = circuit("TPRes1", "TPFlow1", "TPR1", "TPValve1",
                      "Turbine1", "TPTank1", "TPRec1")
    units = {"p": "Pa", "u": "J/kg", "m": "kg/s", "H": "W", "T": "K", "x": ""}
    for block in diagram["blocks"]:
        kind = block["type"]
        pins = {"TPReservoir": ("A",), "TPReceiverAccumulator": (
            "AL", "BL", "AV", "BV")}
        signals = {
            key + pin: unit for pin in pins.get(kind, ("A", "B")) for key, unit in units.items()}
        if kind in ("TPChamber", "TPReceiverAccumulator"):
            signals.update(T="K", x="", Q_flow="W")
        if kind == "TPReceiverAccumulator":
            signals.update(h="J/kg", level="")
        entry = COMPONENTS[kind]
        assert entry["measurements"] == signals
        block["controller"] = {
            "read": [*signals, *entry["initial"]],
            "write": list(block["parameters"].keys() - {"timeConstant", "delaySteps"}),
        }
    assert validate_diagram(diagram) is diagram


def test_two_phase_and_thermal_liquid_cannot_share_a_node():
    diagram = circuit("TPRes1", "TLRes1", wires=[("TPRes1.A", "TLRes1.A")])
    with pytest.raises(ValueError, match="二相流体"):
        validate_diagram(diagram)


@pytest.mark.parametrize("name,key,value", [
    ("TPRes1", "pressure", 999), ("TPRes1", "pressure", 10000001),
    ("TPRes1", "specificEnthalpy", -1), ("TPValve1", "opening", 1.1),
    ("TPR1", "R", 0), ("TPRec1", "V", 0), ("TPTank1", "mass", 0),
    ("Turbine1", "R", 0), ("Turbine1", "nominalSpeed", 0),
    ("Turbine1", "efficiency", -.01), ("Turbine1", "efficiency", 1.01),
])
def test_invalid_parameters(name, key, value):
    diagram = circuit(name)
    diagram["blocks"][0]["parameters"][key] = value
    with pytest.raises(ValueError):
        validate_diagram(diagram)


@pytest.mark.parametrize("name,key,value", [
    ("TPTank1", "h", -1), ("TPRec1", "U", -1), ("TPRec1", "M", 0),
])
def test_invalid_initial_state(name, key, value):
    diagram = circuit(name)
    diagram["blocks"][0]["initial"] = {key: value}
    with pytest.raises(ValueError, match=name):
        validate_diagram(diagram)
