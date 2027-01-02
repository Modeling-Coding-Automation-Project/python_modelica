"""End-to-end checks of the same local names in independent subsystems."""

import runpy

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica import ProjectStore
from src.python_modelica.simulations import runner
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit, series
from tests.support.models import load_model, solve


def branch(name, diagram, prefix):
    # Only the IDs must be unique across diagrams. Reuse every local name.
    del diagram["settings"]
    for block in diagram["blocks"]:
        block["id"] = prefix + block["id"]
    for wire in diagram["connections"]:
        wire["id"] = prefix + wire["id"]
        for end in ("from", "to"):
            wire[end]["block"] = prefix + wire[end]["block"]
    return dict(id=prefix, name=name, type="Subsystem", diagram=diagram, parameters={},
                x=0, y=0, rotation=0)


def test_nested_spherical_and_body_quaternion_reads_keep_scalar_result_channels(tmp_path):
    child = circuit("Spherical1", "Body1", wires=[
                    ("Spherical1.frame_b", "Body1.frame_a")])
    joint, body = child["blocks"]
    joint["initial"] = dict(qw=3, qy=4, wz=1)
    joint["controller"] = {"read": ["q", "wz"]}
    body["controller"] = {"read": ["q"]}
    data = circuit()
    data["blocks"].append(branch("Stage", child, "stage"))
    data["settings"].update(time_step=0.01, end_time=0.03, gravity=0)
    data["controller_code"] = """
        from math import dist
        q = components.Stage.Spherical1.q
        assert dist(q, components.Stage.Body1.q) < 1e-12
        assert abs(sum(v*v for v in q) - 1) < 1e-12
        assert components.Stage.Spherical1.wz > 0
        if time == 0:
            assert dist(q, (0.6, 0, 0.8, 0)) < 1e-12
        else:
            assert q.z > 0
    """
    model = load_model(tmp_path, data)
    expected = solve(model, SimulationSettings(**data["settings"]))
    runner.run(tmp_path / "project")
    simulator = runpy.run_path(
        str(tmp_path / "project/sympy_physical_simulator.py"))["SympyPhysicalSimulator"]()
    stage = simulator.components.Stage
    initial = stage.Body1.q
    assert initial is getattr(simulator, "Stage.Body1_q")
    simulator.step()
    assert initial != stage.Body1.q == stage.Spherical1.q
    assert stage.Body1.q.z == getattr(simulator, "Stage.Body1_qz")
    with np.load(tmp_path / "project/result.npz", allow_pickle=False) as result:
        for name in ("Stage.Spherical1_q", "Stage.Body1_q"):
            assert name not in result
            for axis in "wxyz":
                assert_allclose(
                    result[name + axis], expected.variables[name + axis], atol=1e-12)


def test_nested_pmsm_controller_reads_winding_signals_and_sets_drag(tmp_path):
    motor = circuit("PMSM1")
    motor["blocks"][0].update(initial={"w": 10}, controller={
                              "read": ["vq", "ia", "Te"], "write": ["B"]})
    data = circuit()
    data["blocks"].append(branch("Drive", motor, "drive"))
    data["settings"].update(time_step=0.001, end_time=0.002)
    data["controller_code"] = """
        motor = components.Drive.PMSM1
        assert motor.ia == motor.Te == 0
        motor.B = motor.vq * 0.01
    """
    ProjectStore(tmp_path).create("", "project", data)
    y = runner.run(tmp_path / "project").variables
    assert_allclose(y["Drive.PMSM1_B"], 0.0018 * y["Drive.PMSM1_w"])
    assert y["Drive.PMSM1_w"][-1] < 10


def test_scoped_state_and_live_parameter_access_in_both_solvers(tmp_path):
    data = series("R1", "C1")
    data["settings"] = dict(time_step=0.001, end_time=0.003, solver="euler")
    for index, name in enumerate(("A", "numpy"), start=1):
        rc = series("R1", "C1")
        rc["blocks"][-1]["initial"] = {"v": index, "i": 0}
        rc["blocks"][-2]["parameters"]["R"] = 100 + index * 100
        data["blocks"].append(branch(name, rc, name))
    model = load_model(tmp_path, data)
    expected = solve(model, SimulationSettings(**data["settings"]))
    result = runner.run(tmp_path / "project")
    assert result.variables.keys() == expected.variables.keys()
    for key, values in result.variables.items():
        assert_allclose(
            values, expected.variables[key], atol=1e-12, err_msg=key)
    for prefix, voltage, resistance in [("", 0, 100), ("A.", 1, 200), ("numpy.", 2, 300)]:
        assert result.variables[prefix + "C1_v"][0] == voltage
        assert_allclose(
            result.variables[prefix + "R1_i"][0], (12 - voltage) / resistance)

    simulator = runpy.run_path(
        str(tmp_path / "project/sympy_physical_simulator.py"))["SympyPhysicalSimulator"]
    sim = simulator()
    sim.components.A.R1.R = 550
    assert getattr(sim, "A.R1_R") == 550
    assert sim.R1_R == 100 and sim.components.numpy.R1.R == 300
    assert sim.step()
    assert_allclose(sim.components.A.C1.v, 1.2)
    assert_allclose(sim.C1_v, result.variables["C1_v"][1])
    assert_allclose(sim.components.numpy.C1.v,
                    result.variables["numpy.C1_v"][1])
    assert simulator().components.A.R1.R == 200


def test_controller_separates_identical_nested_signal_names_and_survives_save(tmp_path):
    data = circuit()
    data["settings"] = dict(time_step=0.001, end_time=0.002, solver="euler")
    for name, voltage in (("Left", 10), ("Right", 20)):
        cell = series("R1")
        cell["blocks"][0]["parameters"]["V"] = voltage
        cell["blocks"][-1]["controller"] = {"read": ["v", "R"], "write": ["R"]}
        unit = circuit()
        unit["blocks"].append(branch("Cell", cell, name + "_cell"))
        data["blocks"].append(branch(name, unit, name))

    data["controller_code"] = (
        "components.Left.Cell.R1.R += components.Right.Cell.R1.v\n"
        "components.Right.Cell.R1.R += components.Left.Cell.R1.v"
    )
    store = ProjectStore(tmp_path)
    saved = store.create("", "model", data)
    path = tmp_path / "model/controller.py"
    original = path.read_bytes()
    store.save(**saved)
    assert path.read_bytes() == original
    result = runner.run(path.parent)
    assert_allclose(result.variables["Left.Cell.R1_R"], [120, 140, 160])
    assert_allclose(result.variables["Right.Cell.R1_R"], [110, 120, 130])
    assert "R1_R" not in result.variables
    assert_allclose(
        result.variables["Left.Cell.R1_i"], 10 / np.array([120, 140, 160]))
    assert_allclose(
        result.variables["Right.Cell.R1_i"], 20 / np.array([110, 120, 130]))

    # Changing only the controller body regenerates the assignments once.
    data["controller_code"] = "components.Left.Cell.R1.R = 25"
    store.save("model", data, saved["revision"])
    assert path.read_text().count("components.Left = ") == 1
    result = runner.run(path.parent)
    assert_allclose(result.variables["Left.Cell.R1_i"], 0.4)
    assert_allclose(result.variables["Right.Cell.R1_i"], 0.2)


@pytest.mark.parametrize("name", ["def", "__name__", "self", "_field"])
def test_safe_python_fields_preserve_logical_signal_paths(tmp_path, name):
    data = circuit()
    data["blocks"].append(branch(name, series("R1"), "unique"))
    model = load_model(tmp_path, data)
    assert f"{name}.R1" in model.blocks
    result = runner.run(tmp_path / "project")
    assert_allclose(result.variables[f"{name}.R1_i"], 0.12)


def test_nested_controller_names_do_not_alias_private_root_arguments(tmp_path):
    data = series("R1")
    data["settings"] = dict(time_step=0.001, end_time=0.002, solver="euler")
    data["blocks"][-1].update(name="__signal", controller={"read": ["v"]})
    for name, prefix in [("__unit", "a"), ("_Controller__unit", "b")]:
        child = series("R1")
        child["blocks"][-1].update(controller={"write": ["R"]})
        data["blocks"].append(branch(name, child, prefix))
    child = series("R1")
    child["blocks"][0]["parameters"]["V"] = 9
    child["blocks"][-1].update(name="_Controller__signal",
                               controller={"read": ["v"]})
    data["blocks"].append(branch("Load", child, "c"))
    data["controller_code"] = (
        "components._Block___unit.R1.R = __signal_v\n"
        "components._Controller__unit.R1.R = components.Load._Controller__signal.v"
    )
    load_model(tmp_path, data)
    result = runner.run(tmp_path / "project")
    assert_allclose(result.variables["__unit.R1_i"], 1)
    assert_allclose(result.variables["_Controller__unit.R1_i"], 12 / 9)


def test_only_root_controller_signals_have_unqualified_names(tmp_path):
    data = series("R2")
    data["settings"] = dict(time_step=0.001, end_time=0.002, solver="euler")
    data["blocks"][-1]["controller"] = {"read": ["v"], "write": ["R"]}
    child = series("R1")
    child["blocks"][0]["parameters"]["V"] = 9
    child["blocks"][-1]["controller"] = {"read": ["v"], "write": ["R"]}
    data["blocks"].append(branch("Load", child, "a"))
    data["controller_code"] = (
        "components.Load.R1.R = R2_v * 2\n"
        "R2_R = components.Load.R1.v * 5"
    )
    ProjectStore(tmp_path).create("", "project", data)
    folder = tmp_path / "project"
    source = (folder / "controller.py").read_text()
    assert "R1_v" not in source and "R1_R" not in source
    result = runner.run(folder)
    assert_allclose(result.variables["R2_i"], 12 / 45)
    assert_allclose(result.variables["Load.R1_i"], 9 / 24)
