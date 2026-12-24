"""Compare the generated simulator in fresh processes with and without the JIT."""

from importlib.util import find_spec
import json
import subprocess
import sys

import numpy as np
import pytest

from src.python_modelica.projects import ProjectStore
from src.python_modelica.simulations.settings import SimulationSettings
from tests import ROOT
from tests.support.circuits import circuit

pytestmark = pytest.mark.skipif(find_spec("numba") is None, reason="Numba is optional")


@pytest.fixture(scope="module")
def cache(tmp_path_factory):
    return tmp_path_factory.mktemp("compiled")


@pytest.mark.parametrize("demo, method, step, end", [
    ("rotary_inverted_pendulum", "rk4", .00025, .02),
    ("rotary_inverted_pendulum", "rk45", .001, .02),
    ("double_pendulum", "rk4", .005, .1),
    ("four_bar", "rk45", .01, .1),
    ("box_drop", "rk45", .005, .85),
])
def test_numba_preserves_multibody_samples(tmp_path, monkeypatch, cache, demo, method, step, end):
    store = ProjectStore(tmp_path)
    example = ROOT / "src/python_modelica/examples" / (demo + ".json")
    diagram = json.loads(example.read_bytes())
    diagram["settings"].update(solver=method, time_step=step, end_time=end, simulation_mode="normal")
    project = store.create("", method, diagram)

    def simulate():
        store.run(method, project["revision"])
        with np.load(tmp_path / method / "result.npz") as data:
            return dict(data)

    # Give the parent process the opposite setting. The saved mode must win.
    settings = tmp_path / method / "diagram.json"
    assert SimulationSettings.from_json(settings).simulation_mode == "normal"
    monkeypatch.setenv("NUMBA_CACHE_DIR", str(tmp_path / "no_jit"))
    monkeypatch.setenv("PYTHON_MODELICA_NUMBA", "1")
    reference = simulate()
    assert not any((tmp_path / "no_jit").rglob("*.nbc"))
    if demo == "box_drop":
        assert np.max(reference["ContactForce1_fn"]) > 0

    diagram["settings"]["simulation_mode"] = "numba"
    project = store.save(**project)
    assert SimulationSettings.from_json(settings).simulation_mode == "numba"
    monkeypatch.setenv("NUMBA_CACHE_DIR", str(cache))
    monkeypatch.setenv("PYTHON_MODELICA_NUMBA", "0")
    previous_loads = set(cache.rglob("*_load_*.nbc"))
    accelerated = simulate()
    assert set(cache.rglob("*_load_*.nbc")) - previous_loads
    assert accelerated.keys() == reference.keys()
    for name, expected in reference.items():
        np.testing.assert_allclose(accelerated[name], expected, rtol=1e-9, atol=1e-11,
                                   equal_nan=False, err_msg=name)


def test_generated_loads_reload_and_follow_changed_body_parameters(tmp_path, monkeypatch, cache):
    monkeypatch.setenv("NUMBA_CACHE_DIR", str(cache))
    store = ProjectStore(tmp_path)
    diagram = circuit("Body1", "Body2", "WorldForce1", wires=[
        ("Body1.frame_a", "Body2.frame_a"), ("Body1.frame_a", "WorldForce1.frame_b"),
    ])
    diagram["settings"].update(solver="rk4", time_step=.01, end_time=.1, simulation_mode="numba")
    first, second, force = diagram["blocks"]
    for body in (first, second):
        body["parameters"].update(m=1, r_CM_x=0, r_CM_y=0, r_CM_z=0)
    force["parameters"]["fx"] = 6
    project = store.create("", "loads", diagram)

    def check(mass):
        store.run("loads", project["revision"])
        with np.load(tmp_path / "loads/result.npz") as y:
            # Inertia and the compiled gravitational load must both use the new mass.
            np.testing.assert_allclose(y["Body1_vx"], 6 / mass * y["time"])
            np.testing.assert_allclose(y["Body2_vz"], -9.80665 * y["time"])

    check(2)
    check(2)  # A fresh run.py process must be able to read the generated functions' cache.
    second["parameters"]["m"] = 3
    project = store.save(**project)
    check(4)

    # Inspect the actual dispatchers in an isolated process with Numba enabled.
    monkeypatch.setenv("PYTHON_MODELICA_NUMBA", "1")
    program = """
import runpy
import sys
model = runpy.run_path(sys.argv[1])
from src.python_modelica.simulations import contact_geometry, kinematics, spatial

loads = [fn for name, fn in model.items() if name.startswith("_load_")]
assert len(loads) == 2
for kernel in (spatial._rotation, kinematics._traverse, contact_geometry._box_patch, *loads):
    assert kernel.targetoptions["nogil"], kernel
    assert kernel.targetoptions["nopython"], kernel
"""
    model = tmp_path / "loads/sympy_physical_simulator.py"
    subprocess.run([sys.executable, "-I", "-B", "-c", program, model],
                   cwd=tmp_path, check=True, timeout=20)
