"""Hierarchy boundaries in validated diagrams and physical simulations."""

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica import ProjectStore, validate_diagram
from src.python_modelica.app import create_viewer_app
from tests.support.circuits import circuit
from tests.support.models import load_model


def port(key, domain="electrical"):
    return dict(id=key, name="Port_" + key, type="Port", parameters={},
                x=0, y=0, rotation=0, domain=domain)


def subsystem(name, diagram):
    del diagram["settings"]
    for wire in diagram["connections"]:
        wire["id"] = name + "_" + wire["id"]
    return dict(id=name, name=name, type="Subsystem", parameters={},
                x=0, y=0, rotation=0, diagram=diagram)


def test_nested_electrothermal_controller_round_trip_and_result_signals(tmp_path):
    # A controlled heater and a parallel resistor share one pair of electrical
    # ports. Heat passes through both subsystem boundaries to the external mass.
    cell = circuit("Rheat1", "R1", wires=[
        ("high.p", "Rheat1.p"), ("high.p", "R1.p"),
        ("low.p", "Rheat1.n"), ("R1.n", "Rheat1.n"), ("Rheat1.heatPort", "heat.p"),
    ])
    cell["blocks"][0]["controller"] = {"read": ["v"], "write": ["R"]}
    cell["blocks"].extend([port("high"), port("low"), port("heat", "thermal")])
    heater = circuit("GND1", wires=[
        ("plus.p", "Cell.high"), ("minus.p", "GND1.p"), ("GND1.p", "Cell.low"),
        ("Cell.heat", "sink.p"),
    ])
    heater["blocks"].extend([subsystem("Cell", cell), port("plus"), port("minus"),
                             port("sink", "thermal")])
    diagram = circuit("V1", "Mass1", wires=[
        ("V1.p", "Heater.plus"), ("V1.n", "Heater.minus"), ("Heater.sink", "Mass1.p"),
    ])
    diagram["blocks"][1].update(
        parameters={"m": 2, "c": 3}, initial={"T": 300})
    diagram["blocks"].append(subsystem("Heater", heater))
    diagram["settings"] = dict(time_step=0.1, end_time=1, solver="rk4")
    diagram["controller_code"] = "heat = components.Heater.Cell.Rheat1\nheat.R = heat.v / 2"

    store = ProjectStore(tmp_path)
    saved = store.create("", "project", diagram)
    # The controller code follows the new subsystem name.
    diagram["blocks"][-1].update(name="Load", width=260, height=160)
    diagram["controller_code"] = "heat = components.Load.Cell.Rheat1\nheat.R = heat.v / 2"
    heater["blocks"][1].update(width=230.5, height=140, rotation=90)
    heater["blocks"][-1]["name"] = "Output"
    cell["blocks"][2]["rotation"] = 90
    saved = store.save("project", diagram, saved["revision"])
    assert store.load("project")["diagram"] == diagram
    store.run("project", saved["revision"])
    with np.load(tmp_path / "project/result.npz", allow_pickle=False) as result:
        assert "Load.Cell.Rheat1_filtered" not in result
        assert_allclose(result["Load.Cell.Rheat1_R"], 6)
        assert_allclose(result["Load.Cell.Rheat1_i"], 2)
        assert_allclose(result["Load.Cell.R1_i"], 0.12)
        assert_allclose(result["V1_i"], -2.12)
        assert_allclose(result["Mass1_Q_flow"], 24)
        assert_allclose(result["Mass1_T"], 300 + 4 * result["time"])
        assert_allclose(result["Load.Cell.Rheat1_T"], result["Mass1_T"])

    viewer = create_viewer_app(tmp_path, build=False).test_client()
    info = viewer.get("/api/results/data?path=project").json
    assert {s["block"] for s in info["signals"]} == {
        "V1", "Load.GND1", "Load.Cell.R1", "Load.Cell.Rheat1", "Mass1",
    }
    assert [s for s in info["signals"] if s.get("parameter")] == [
        {"key": "Load.Cell.Rheat1_R", "type": "ResistorWithHeatTransfer", "block": "Load.Cell.Rheat1",
         "quantity": "R", "unit": "Ω", "parameter": True},
    ]
    resistance = viewer.get("/api/results/series", query_string={
        "path": "project", "revision": info["revision"], "key": "Load.Cell.Rheat1_R",
    })
    assert_allclose(np.frombuffer(
        resistance.data, dtype="<f8"), np.full(11, 6))
    series = viewer.get("/api/results/series", query_string={
        "path": "project", "revision": info["revision"], "key": "Load.Cell.Rheat1_T",
    })
    assert_allclose(np.frombuffer(series.data, dtype="<f8"),
                    np.linspace(300, 304, 11))


def test_ports_only_route_and_add_no_physical_blocks(tmp_path):
    route = circuit(wires=[("left.p", "right.p")])
    route["blocks"].extend([port("left"), port("right"), port("spare")])
    del route["blocks"][-1]["domain"]  # An unconnected Port can be unassigned.
    diagram = circuit("R1", "R2", wires=[
                      ("R1.n", "Bridge.left"), ("R2.p", "Bridge.right")])
    diagram["blocks"].append(subsystem("Bridge", route))
    model = load_model(tmp_path, diagram)
    assert list(model.blocks) == ["R1", "R2"]
    assert model.blocks["R1"].n.node == model.blocks["R2"].p.node
    assert model.blocks["R1"].p.node != model.blocks["R2"].n.node


@pytest.mark.parametrize("disabled", ["port", "subsystem", "component"])
def test_commented_block_disconnects_all_wires_at_its_pins(tmp_path, disabled):
    # Three wires share one physical node unless the port or its parent is off.
    inside = circuit("R3", wires=[("terminal.p", "R3.p")])
    terminal = port("terminal")
    inside["blocks"].append(terminal)
    group = subsystem("Load", inside)
    data = circuit("R1", "R2", wires=[
                   ("R1.p", "Load.terminal"), ("R2.p", "Load.terminal")])
    data["blocks"].append(group)
    targets = {"subsystem": group, "port": terminal,
               "component": inside["blocks"][0]}
    targets[disabled]["commented"] = True
    model = load_model(tmp_path, data)
    left, right = model.blocks["R1"].p.node, model.blocks["R2"].p.node
    if disabled == "component":
        assert left == right
        assert not hasattr(model.components.Load, "R3")
    elif disabled == "subsystem":
        assert left != right
        assert not hasattr(model.components, "Load")
        assert not hasattr(model.parameters, "Load")
    else:
        assert len({left, right, model.blocks["Load.R3"].p.node}) == 3


def test_port_requires_a_parent():
    diagram = circuit()
    diagram["blocks"].append(port("terminal"))
    with pytest.raises(ValueError, match="サブシステム"):
        validate_diagram(diagram)


@pytest.fixture
def boundary():
    child = circuit("R1", wires=[("terminal.p", "R1.p")])
    child["blocks"].append(port("terminal"))
    diagram = circuit("V1", "Mass1", wires=[("V1.p", "Load.terminal")])
    diagram["blocks"].append(subsystem("Load", child))
    return diagram, child


@pytest.mark.parametrize("inner", [True, False])
def test_incompatible_domains_on_each_side_of_a_port(boundary, inner):
    diagram, child = boundary
    diagram["connections"][0]["from"]["block"] = "Mass1"
    if inner:
        child["blocks"][-1]["domain"] = "thermal"
    with pytest.raises(ValueError, match="電気端子と熱端子"):
        validate_diagram(diagram)


@pytest.mark.parametrize("inner", [True, False])
def test_wiring_either_side_requires_a_port_domain(boundary, inner):
    diagram, child = boundary
    del child["blocks"][-1]["domain"]
    (diagram if inner else child)["connections"].clear()
    with pytest.raises(ValueError, match="ドメイン"):
        validate_diagram(diagram)


@pytest.mark.parametrize("target, change", [
    ("port", {"domain": "mechanical"}), ("port", {"domain": None}),
    ("port", {"parameters": {"R": 2}}), ("port", {"initial": {}}),
    ("port", {"width": 200, "height": 100}
     ), ("component", {"width": 200, "height": 100}),
    ("group", {"width": 200}), ("group", {"height": 100}),
    ("group", {"width": 0, "height": 100}
     ), ("group", {"width": 200, "height": -1}),
    ("group", {"width": float("inf"), "height": 100}
     ), ("group", {"width": 200, "height": float("nan")}),
    ("group", {"width": True, "height": 100}
     ), ("group", {"width": 200, "height": "100"}),
    ("group", {"parameters": {"R": 2}}), ("group", {"controller": {}}),
    ("group", {"diagram": None}), ("diagram", {"settings": {}}),
    ("diagram", {"controller_code": "pass"}
     ), ("component", {"name": "Port_terminal"}),
    ("component", {"id": "wire0"}), ("component", {"parameters": {"R": True}}),
    ("outside", {"block": "R1", "pin": "p"}
     ), ("outside", {"pin": "Port_terminal"}),
    ("outside", {"pin": "R1"}), ("inside", {"block": "V1"}),
    ("inside", {"pin": "n"}),
])
def test_invalid_subsystem_structure(boundary, target, change):
    diagram, child = boundary
    objects = {
        "group": diagram["blocks"][-1], "diagram": child,
        "port": child["blocks"][-1], "component": child["blocks"][0],
        "outside": diagram["connections"][0]["to"], "inside": child["connections"][0]["from"],
    }
    objects[target].update(change)
    with pytest.raises(ValueError):
        validate_diagram(diagram)
