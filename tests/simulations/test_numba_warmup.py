"""Compile a saved model, then inspect cache reuse in a fresh runner."""

from importlib.util import find_spec
import subprocess
import sys

import pytest

from src.python_modelica.projects import ProjectStore
from tests.support.circuits import circuit, series

pytestmark = pytest.mark.skipif(
    find_spec("numba") is None, reason="Numba is optional")


def _compile_and_check(tmp_path, monkeypatch, diagram, check):
    monkeypatch.setenv("NUMBA_CACHE_DIR", str(tmp_path / "cache"))
    diagram["settings"]["simulation_mode"] = "numba"
    store = ProjectStore(tmp_path)
    project = store.create("", "model", diagram)
    store.run("model", project["revision"], compile_only=True)
    folder = tmp_path / "model"
    assert not (folder / "result.npz").exists()

    monkeypatch.setenv("PYTHON_MODELICA_NUMBA", "1")
    probe = """
from pathlib import Path
import runpy
import numpy as np
runner = runpy.run_path("run.py")["runner"]
model = runner.codegen.load_script(Path("sympy_physical_simulator.py").resolve())
sim = model["SympyPhysicalSimulator"]()
def cached(*kernels):
    for kernel in kernels:
        assert kernel.stats.cache_hits and not kernel.stats.cache_misses, kernel
"""
    subprocess.run([sys.executable, "-I", "-B", "-c", probe +
                   check], cwd=folder, check=True, timeout=30)


def test_compile_prepares_delayed_multirate_rk4(tmp_path, monkeypatch):
    diagram = circuit("V1", "Rheat1", "C1", "Mass1", "GND1", wires=[
        ("V1.p", "Rheat1.p"), ("Rheat1.n", "C1.p"), ("C1.n", "V1.n"),
        ("V1.n", "GND1.p"), ("Rheat1.heatPort", "Mass1.p"),
    ])
    diagram["settings"].update(
        time_step=.0002, end_time=.001, domain_time_steps={"thermal": .001})
    diagram["blocks"][1]["parameters"].update(R=100, delaySteps=1)
    _compile_and_check(tmp_path, monkeypatch, diagram, """
for _ in range(5):
    assert sim.step()
state = np.array([getattr(sim, name) for name in sim.state_names])
sim._rates_0(sim.time, state)
sim._rates_1(sim.time, state)
cached(model["_jit_rates_0"], model["_jit_rates_1"], model["_jit_rk4_rates_0"],
       model["_jit_rk4_rates_1"], model["_jit_delay"], model["_jit_outputs_1"], model["_jit_outputs_5"])
""")


def test_zero_duration_compiles_rk4_with_triangle_stage_inputs(tmp_path, monkeypatch):
    diagram = series("R1", "C1", source="Triangle1")
    diagram["settings"]["end_time"] = 0
    _compile_and_check(tmp_path, monkeypatch, diagram, """
assert sim.time == 0 and not sim.step()
sim.end_time = sim.time_step
assert sim.step()
cached(model["_jit_rk4_rates"])
""")


def test_compile_prepares_radau_and_spatial_loads_without_advancing(tmp_path, monkeypatch):
    diagram = series("R1", "L1", "C1")
    diagram["blocks"].extend(circuit("Body1")["blocks"])
    diagram["settings"].update(solver="radau", time_step=.001, end_time=.002)
    diagram["blocks"][0]["controller"] = {"write": ["V"]}
    diagram["controller_code"] = "V1_V = time + 1"
    _compile_and_check(tmp_path, monkeypatch, diagram, """
from src.python_modelica.simulations import spatial
from src.python_modelica.simulations.warmup import warmup_numba
assert sim.step()
loads = [fn for name, fn in model.items() if name.startswith("_load_")]
assert loads
cached(model["_jit_rates"], model["_jit_outputs_1"], spatial._product,
       spatial._body_frame, spatial._project_inertia, *loads)

fresh = model["SympyPhysicalSimulator"](compile_only=True)
initial = fresh._mechanism.state.y.copy()
warmup_numba(fresh)
assert fresh.time == fresh._index == 0
assert fresh._controller is None and fresh.V1_V == 12
np.testing.assert_array_equal(fresh._mechanism.state.y, initial)
""")
