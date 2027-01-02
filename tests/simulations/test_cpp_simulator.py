"""Compare generated C++ simulations to normal runs in isolated project processes."""

import json
from pathlib import Path
import shutil
import sysconfig
from unittest.mock import patch

import numpy as np
import pytest

from src.python_modelica.projects import ProjectStore
from src.python_modelica.simulations.runner import _load_simulator, record
from tests import ROOT
from tests.support.circuits import circuit, series
from tests.simulations.test_contact import pair
from tests.simulations.test_sampled_interfaces import shared_shaft

pytest.importorskip("pybind11")
pytestmark = pytest.mark.skipif(
    not shutil.which("cmake"), reason="CMake is optional")


@pytest.mark.parametrize("example, end, signal, kernel", [
    ("rlc", .01, "C1_v", "rk4_rates"),
    ("double_pendulum", .1, "Revolute1_phi", "assembly"),
    ("four_bar", .1, "Revolute4_w", "constraints"),
    ("liquid_warming", 1., "Tank1_T", "balance_3"),
])
def test_cpp_preserves_samples_and_reuses_extension(tmp_path, monkeypatch, example, end, signal, kernel):
    monkeypatch.chdir(tmp_path)
    store = ProjectStore(tmp_path)
    diagram = json.loads(
        (ROOT / f"src/python_modelica/examples/{example}.json").read_bytes())
    diagram["settings"].update(end_time=end, simulation_mode="normal")
    project = store.create("", example, diagram)
    folder = tmp_path / example

    def simulate():
        store.run(example, project["revision"])
        with np.load(folder / "result.npz", allow_pickle=False) as data:
            return dict(data)

    reference = simulate()
    assert np.ptp(reference[signal]) > 0
    assert not (folder / "gen_code").exists()
    assert not (folder / "build").exists()
    project["diagram"]["settings"]["simulation_mode"] = "cpp"
    project = store.save(**project)
    previous = (folder / "result.npz").read_bytes()
    store.run(example, project["revision"], compile_only=True)
    assert (folder / "result.npz").read_bytes() == previous
    assert (folder / "gen_code/main.cpp").is_file()
    extension, = (folder / "build").glob("*" +
                                         sysconfig.get_config_var("EXT_SUFFIX"))
    stamp = extension.stat().st_mtime_ns

    # Both the first run after Compile and subsequent runs must work without CMake.
    monkeypatch.setenv("PATH", "")
    first = simulate()
    second = simulate()
    assert extension.stat().st_mtime_ns == stamp
    for result in first, second:
        assert result.keys() == reference.keys()
        for name, expected in reference.items():
            np.testing.assert_allclose(result[name], expected, rtol=1e-9, atol=1e-11,
                                       equal_nan=False, err_msg=name)

    # Verify that an actual integration step dispatches to this extension.
    simulator = _load_simulator(folder)
    module = simulator._cpp.module
    assert Path(module.__file__) == extension
    if kernel == "rk4_rates":
        # No per-stage callbacks or transfers of A, x and b through Python.
        simulator._rates = None
        module.affine_rates = None
    with patch.object(module, kernel, wraps=getattr(module, kernel)) as operation:
        assert simulator.step()
        if kernel == "assembly":
            # A standalone tree keeps the four stages inside one native call.
            operation.assert_not_called()
            plan = simulator._mechanism._fixed_step
            assert (plan.steps, plan.stages, plan.fallbacks) == (1, 4, 0)
        else:
            operation.assert_called()
        if kernel == "constraints":
            assert module.svd_j.calls > 0
            assert module.svd_j.fallbacks == 0
        else:
            assert not hasattr(module, "svd_j")
        if kernel == "rk4_rates":
            operation.assert_called_once()
            with pytest.raises(ValueError, match="input count"):
                module.rk4_rates(0., np.zeros(2), .01, ())


def test_cpp_rk4_follows_ramps_and_partial_last_step(tmp_path):
    diagram = series("R1", "C1", source="Triangle1")
    diagram["settings"].update(time_step=.003, end_time=.0115)
    store = ProjectStore(tmp_path)
    store.create("", "reference", diagram)
    reference = record(_load_simulator(tmp_path / "reference"))
    diagram["settings"]["simulation_mode"] = "cpp"
    store.create("", "model", diagram)
    sim = _load_simulator(tmp_path / "model")
    sim._rates = None
    assert sim._rk4_steps
    result = record(sim)
    np.testing.assert_array_equal(result.time, reference.time)
    for name, values in reference.variables.items():
        np.testing.assert_allclose(
            result.variables[name], values, rtol=1e-11, atol=1e-12, err_msg=name)


def test_sampled_shared_shaft_uses_augmented_lu_with_rk45(tmp_path):
    data = shared_shaft()
    data["settings"].update(simulation_mode="cpp", solver="rk45")
    ProjectStore(tmp_path).create("", "shaft", data)
    simulator = _load_simulator(tmp_path / "shaft")
    module = simulator._cpp.module
    assert not simulator._rk4_steps
    # Two shaft velocities, one reaction from the shared axis.
    with patch.object(module, "motion_3", wraps=module.motion_3) as operation, \
            patch.object(module, "integrate", wraps=module.integrate) as integrate, \
            patch("scipy.integrate.solve_ivp", side_effect=AssertionError):
        result = record(simulator)
        operation.assert_called()
        integrate.assert_called()
    for body in ("Body1", "Body2"):
        np.testing.assert_allclose(
            result.variables[body + "_wz"], 2 * np.maximum(result.time - .02, 0), atol=1e-11)


def test_slider_hits_plane_with_native_kinematics_and_contact(tmp_path):
    data = circuit("Prismatic1", "Body1", "Fixed1", "ContactForce1", wires=[
        ("Fixed1.frame_b", "Prismatic1.frame_a"), ("Prismatic1.frame_b", "Body1.frame_a"),
        ("Body1.frame_a", "ContactForce1.frame_a"), ("ContactForce1.frame_b",
                                                     "Fixed1.frame_b"),
    ])
    slide, body = data["blocks"][:2]
    slide["parameters"].update(nx=0, nz=1)
    slide["initial"] = dict(s=.001, v=-1)
    body["parameters"]["shape"] = 0
    data["settings"].update(time_step=.00025, end_time=.02, gravity=0.)
    store = ProjectStore(tmp_path)
    store.create("", "reference", data)
    expected = record(_load_simulator(tmp_path / "reference"))
    data["settings"]["simulation_mode"] = "cpp"
    store.create("", "impact", data)
    simulator = _load_simulator(tmp_path / "impact")
    assert simulator._mechanism._tree_motions is not None
    with patch("src.python_modelica.simulations.joints.Joint.follow", side_effect=AssertionError), \
            patch("src.python_modelica.simulations.contact._evaluate_contacts", side_effect=AssertionError):
        result = record(simulator)
    load = result.variables["ContactForce1_fn"]
    assert load[0] == 0 and load.max() > 0
    np.testing.assert_array_equal(result.time, expected.time)
    for name, reference in expected.variables.items():
        np.testing.assert_allclose(
            result.variables[name], reference, rtol=1e-9, atol=1e-10, err_msg=name)


def test_two_ellipsoids_transfer_momentum_at_a_moving_contact(tmp_path):
    data = pair(other="Body2")
    a, b, contact = data["blocks"]
    a["initial"] = dict(x=-.99, y=-.5, z=-.5, vy=1)
    b["initial"] = dict(x=-.01, y=-.5, z=-.5)
    for body in (a, b):
        body["parameters"].update(shape=2, lengthY=.8, I_33=1)
    contact["parameters"].update(mu=.25)
    data["settings"].update(time_step=.00025, end_time=.001, gravity=0.)
    store = ProjectStore(tmp_path)
    store.create("", "reference", data)
    expected = record(_load_simulator(tmp_path / "reference"))
    data["settings"]["simulation_mode"] = "cpp"
    store.create("", "contact", data)
    simulator = _load_simulator(tmp_path / "contact")
    module = simulator._cpp.module
    assert module.contact_batch is not None
    with patch("src.python_modelica.simulations.contact._evaluate_contacts",
               side_effect=AssertionError("unexpected ellipsoid fallback")):
        result = record(simulator)
    for name, reference in expected.variables.items():
        np.testing.assert_allclose(
            result.variables[name], reference, rtol=1e-9, atol=1e-10, err_msg=name)


def test_native_signal_plan_follows_live_components_and_checks_hidden_values(tmp_path):
    from copy import copy, deepcopy

    from tests.simulations.test_subsystems import branch

    diagram = circuit()
    diagram["blocks"].append(branch("__drive", series("R1", "C1"), "drive"))
    diagram["settings"].update(
        simulation_mode="cpp", time_step=.001, end_time=.002)
    ProjectStore(tmp_path).create("", "nested", diagram)
    sim = _load_simulator(tmp_path / "nested")
    module = sim._cpp.module
    assert sim._check_outputs is not None
    key = "__drive.C1_v"
    other = copy(sim)
    other.components = deepcopy(sim.components)
    setattr(other, key, 17.)
    column = np.zeros(2)
    write = sim._prepare_outputs([key], {key: column})
    write(sim, 0)
    write(other, 1)
    np.testing.assert_array_equal(column, [getattr(sim, key), 17.])
    with pytest.raises(IndexError):
        write(sim, 2)
    with pytest.raises(IndexError):
        write(sim, -1)
    with pytest.raises(TypeError):
        sim._prepare_outputs([key], {key: np.zeros(2, dtype=np.float32)})
    column.flags.writeable = False
    with pytest.raises(ValueError):
        write(sim, 0)
    with patch.object(module, "prepare_outputs", wraps=module.prepare_outputs) as prepare:
        recorded = record(sim)
        prepare.assert_called_once()
    assert recorded.variables[key][-1] == getattr(sim, key)
    # A check reads all computed values even when only a subset is logged.
    other.variable_names = ()
    setattr(other, key, np.nan)
    assert not other._check_outputs(other)
    with pytest.raises(FloatingPointError):
        other._refresh()


def test_nozzle_accelerates_a_spinning_free_body_along_its_local_axis(tmp_path):
    data = circuit("GRes1", "JetForce1", "GRes2", "Body1", wires=[
        ("GRes1.A", "JetForce1.A"), ("JetForce1.B", "GRes2.A"),
        ("JetForce1.frame_a", "Body1.frame_a")])
    data["settings"].update(simulation_mode="cpp",
                            time_step=.005, end_time=.5, gravity=0)
    data["blocks"][0]["parameters"]["pressure"] = 250000
    body = data["blocks"][-1]
    body["parameters"].update(m=10, r_CM_x=0, r_CM_y=0, r_CM_z=0)
    body["initial"] = dict(vx=2, wz=2)
    ProjectStore(tmp_path).create("", "spinning", data)
    result = record(_load_simulator(tmp_path / "spinning"))
    y = result.variables
    thrust = y["JetForce1_thrust"]
    assert np.all(thrust > 0)
    # Integrate a constant magnitude thrust that rotates with the body.
    angle = 2 * result.time
    np.testing.assert_allclose(y["Body1_wz"], 2)
    np.testing.assert_allclose(y["Body1_vx"], 2 + thrust * np.sin(angle) / 20)
    np.testing.assert_allclose(
        y["Body1_vy"], thrust * (1 - np.cos(angle)) / 20, atol=1e-10)
    np.testing.assert_allclose(
        y["JetForce1_fy"], thrust * np.sin(angle), atol=1e-10)
