"""Three-phase wiring expands into separate electrical nodes before reduction."""

import pytest

from src.python_modelica import validate_diagram
from src.python_modelica.blocks.physical import physical_parts
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit
from tests.support.models import load_model, solve


@pytest.mark.parametrize("order", [123, 132, 213, 231, 312, 321])
def test_permutation_between_splitters_across_subsystem_ports(tmp_path, order):
    route = circuit("PhasePermute1", wires=[
        ("left.p", "PhasePermute1.abc"), ("right.p", "PhasePermute1.out"),
    ])
    del route["settings"]
    route["blocks"][0]["parameters"]["order"] = order
    for side in ("left", "right"):
        route["blocks"].append(dict(type="Port", id=side, name=side, domain="threePhase",
                                    parameters={}, x=0, y=0, rotation=0))
    for wire in route["connections"]:
        wire["id"] = "route_" + wire["id"]
    wires = [("PhaseSplitter1.abc", "Route.left"),
             ("Route.right", "PhaseSplitter2.abc")]
    for i, phase in enumerate("abc", 1):
        wires.extend([(f"V{i}.p", f"PhaseSplitter1.{phase}"), (f"V{i}.n", "GND1.p"),
                      (f"R{i}.p", f"PhaseSplitter2.{phase}"), (f"R{i}.n", "GND1.p")])
    data = circuit("V1", "V2", "V3", "R1", "R2", "R3", "GND1", "PhaseSplitter1", "PhaseSplitter2",
                   wires=wires)
    for i, source in enumerate(data["blocks"][:3], 1):
        source["parameters"]["V"] = i
    data["blocks"].append(dict(type="Subsystem", id="Route", name="Route", diagram=route,
                               parameters={}, x=0, y=0, rotation=0))
    model = load_model(tmp_path, data)
    assert set(model.blocks) == {"V1", "V2", "V3", "R1", "R2", "R3", "GND1"}
    values = solve(model, SimulationSettings(end_time=0)).variables
    for i, source in enumerate(str(order), 1):
        assert values[f"R{i}_v"][0] == int(source)
        assert values[f"V{source}_i"][0] == -int(source) / 100


def test_grounded_neutral_grounds_only_used_conductors(tmp_path):
    data = circuit("V1", "GND1", "R1", "Cmp1", "PhaseSplitter1", "GroundedNeutral1", wires=[
        ("V1.n", "GND1.p"), ("V1.p", "R1.p"), ("R1.n", "PhaseSplitter1.a"),
        ("Cmp1.p", "PhaseSplitter1.b"), ("PhaseSplitter1.abc", "GroundedNeutral1.abc"),
    ])
    parts, nodes = physical_parts(validate_diagram(data))
    assert len(parts) == 4 and len(nodes) == 5  # Unused c adds no node.
    model = load_model(tmp_path, data)
    assert model.components.R1.n.v == model.components.Cmp1.p.v == 0
    values = solve(model, SimulationSettings(end_time=0)).variables
    assert values["R1_i"][0] == 0.12
    # A grounded input bypasses the internal source.
    assert values["Cmp1_vIn"][0] == 0


def test_unused_splitters_leave_motor_open_and_neutral_floating():
    data = circuit("PMSM1", "PhaseSplitter1", "PhaseSplitter2", "GroundedNeutral1", wires=[
        ("PMSM1.abc", "PhaseSplitter1.abc"), ("PMSM1.abc2", "PhaseSplitter2.abc"),
        ("PhaseSplitter1.abc", "GroundedNeutral1.abc"),
    ])
    data["blocks"][-1]["commented"] = True
    (motor,), nodes = physical_parts(validate_diagram(data))
    assert motor["domain"] == "threePhase"
    assert motor["open_circuit"] and motor["floating_neutral"]
    assert {pin: nodes[index] for pin, index in motor["pins"].items()} == {
        "a": "electrical", "b": "electrical", "c": "electrical", "n": "electrical",
        "R": "rotational", "C": "rotational",
    }
    assert len(nodes) == 6
    data["blocks"][-1]["commented"] = False
    (motor,), _ = physical_parts(data)
    assert not motor["open_circuit"] and motor["floating_neutral"]


def test_permuted_winding_ends_form_delta_without_neutral():
    data = circuit("PMSM1", "PhasePermute1", wires=[
        ("PMSM1.abc", "PhasePermute1.abc"), ("PhasePermute1.out", "PMSM1.abc2"),
    ])
    (motor,), nodes = physical_parts(validate_diagram(data))
    pins = motor["pins"]
    assert "n" not in pins and len(nodes) == 5
    assert not motor["open_circuit"] and not motor["floating_neutral"]
    assert [pins[p] for p in ("a2", "b2", "c2")] == [pins[p] for p in "bca"]


def test_phase_ground_is_a_connection_even_without_another_physical_pin():
    data = circuit("PMSM1", "GroundedNeutral1", wires=[
                   ("PMSM1.abc2", "GroundedNeutral1.abc")])
    (motor,), nodes = physical_parts(validate_diagram(data))
    assert set(motor["pins"]) == {"a", "b", "c", "a2", "b2", "c2", "R", "C"}
    assert len(nodes) == 8 and not motor["open_circuit"]


def test_motor_rejects_neutral_alongside_even_one_connected_winding_end():
    data = circuit("PMSM1", "GND1", "PhaseSplitter1", wires=[
        ("PMSM1.n", "GND1.p"), ("PMSM1.abc2", "PhaseSplitter1.abc"),
        ("PhaseSplitter1.b", "GND1.p"),
    ])
    with pytest.raises(ValueError, match="PMSM1.*abc2"):
        physical_parts(validate_diagram(data))
