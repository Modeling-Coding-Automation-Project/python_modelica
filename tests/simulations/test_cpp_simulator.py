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
from tests.simulations.test_contact import pair
from tests.simulations.test_sampled_interfaces import shared_shaft

pytest.importorskip("pybind11")
pytestmark = pytest.mark.skipif(not shutil.which("cmake"), reason="CMake is optional")


@pytest.mark.parametrize("example, end, signal, kernel", [
    ("rlc", .01, "C1_v", "affine_rates"),
    ("double_pendulum", .1, "Revolute1_phi", "inertia"),
    ("liquid_warming", 1., "Tank1_T", "balance_3"),
])
def test_cpp_preserves_samples_and_reuses_extension(tmp_path, monkeypatch, example, end, signal, kernel):
    monkeypatch.chdir(tmp_path)
    store = ProjectStore(tmp_path)
    diagram = json.loads((ROOT / f"src/python_modelica/examples/{example}.json").read_bytes())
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
    first = simulate()
    assert (folder / "gen_code/main.cpp").is_file()
    extension, = (folder / "build").glob("*" + sysconfig.get_config_var("EXT_SUFFIX"))

    # A new run.py process must load the project-local binary without CMake.
    monkeypatch.setenv("PATH", "")
    second = simulate()
    for result in first, second:
        assert result.keys() == reference.keys()
        for name, expected in reference.items():
            np.testing.assert_allclose(result[name], expected, rtol=1e-9, atol=1e-11,
                                       equal_nan=False, err_msg=name)

    # Verify that an actual integration step dispatches to this extension.
    simulator = _load_simulator(folder)
    module = simulator._cpp.module
    assert Path(module.__file__) == extension
    with patch.object(module, kernel, wraps=getattr(module, kernel)) as operation:
        assert simulator.step()
        operation.assert_called()


def test_sampled_shared_shaft_uses_augmented_lu_with_rk45(tmp_path):
    data = shared_shaft()
    data["settings"].update(simulation_mode="cpp", solver="rk45")
    ProjectStore(tmp_path).create("", "shaft", data)
    simulator = _load_simulator(tmp_path / "shaft")
    module = simulator._cpp.module
    # Two shaft velocities, one reaction from the shared axis.
    with patch.object(module, "motion_3", wraps=module.motion_3) as operation:
        result = record(simulator)
        operation.assert_called()
    for body in ("Body1", "Body2"):
        np.testing.assert_allclose(result.variables[body + "_wz"], 2 * np.maximum(result.time - .02, 0), atol=1e-11)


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
    with patch.object(module, "ellipsoid", wraps=module.ellipsoid) as solve, \
            patch.object(module, "contact_force", wraps=module.contact_force) as project:
        result = record(simulator)
        solve.assert_called()
        project.assert_called()
    for name, reference in expected.variables.items():
        np.testing.assert_allclose(result.variables[name], reference, rtol=1e-9, atol=1e-10, err_msg=name)
