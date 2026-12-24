"""Compare generated scalar equations in normal and Numba simulation modes."""

from importlib.util import find_spec
import json
import subprocess
import sys

import numpy as np
import pytest

from src.python_modelica.projects import ProjectStore
from tests import ROOT
from tests.support.circuits import circuit, series

pytestmark = pytest.mark.skipif(find_spec("numba") is None, reason="Numba is optional")
EXAMPLES = ROOT / "src/python_modelica/examples"


def compare_runs(tmp_path, monkeypatch, diagram, *, kernels=("_jit_rates", "_jit_outputs_1")):
    cache = tmp_path / "cache"
    monkeypatch.setenv("NUMBA_CACHE_DIR", str(cache))
    store = ProjectStore(tmp_path)
    diagram["settings"]["simulation_mode"] = "normal"
    project = store.create("", "model", diagram)

    def simulate():
        store.run("model", project["revision"])
        with np.load(tmp_path / "model/result.npz") as data:
            return dict(data)

    reference = simulate()
    assert not any(cache.rglob("*.nbc"))
    diagram["settings"]["simulation_mode"] = "numba"
    project = store.save(**project)

    result = simulate()
    for kernel in kernels:
        assert any(cache.rglob(f"*{kernel}-*.nbc")), kernel
    assert result.keys() == reference.keys()
    for name, expected in reference.items():
        np.testing.assert_allclose(result[name], expected, rtol=1e-9, atol=1e-11,
                                   equal_nan=False, err_msg=name)
    return result


@pytest.mark.parametrize("example, solver, end", [
    ("rlc", "rk4", .01),
    ("mass_spring", "rk45", .05),
    ("heatsink", "rk4", .5),
])
def test_numba_preserves_scalar_samples(tmp_path, monkeypatch, example, solver, end):
    diagram = json.loads((EXAMPLES / f"{example}.json").read_bytes())
    diagram["settings"].update(solver=solver, end_time=end)
    compare_runs(tmp_path, monkeypatch, diagram)


def test_compiled_rates_with_python_pulse_outputs(tmp_path, monkeypatch):
    # The Python pulse helper samples the output and splits steps at each edge.
    diagram = series("L1", source="Pulse1")
    diagram["blocks"][0]["parameters"].update(V=5, f=100, duty=.5)
    diagram["settings"].update(time_step=.015, end_time=.06)
    y = compare_runs(tmp_path, monkeypatch, diagram, kernels=("_jit_rates",))
    np.testing.assert_allclose(y["Pulse1_v"], [5, 0, 5, 0, 5])
    np.testing.assert_allclose(y["L1_i"], [0, 5, 7.5, 12.5, 15])


def test_parallel_delayed_heat_transfer_with_different_clocks(tmp_path, monkeypatch):
    diagram = circuit("V1", "Rheat1", "C1", "Mass1", "GND1", wires=[
        ("V1.p", "Rheat1.p"), ("Rheat1.n", "C1.p"), ("C1.n", "V1.n"),
        ("V1.n", "GND1.p"), ("Rheat1.heatPort", "Mass1.p"),
    ])
    diagram["settings"].update(time_step=.0002, end_time=.0045, domain_time_steps={"thermal": .001})
    diagram["blocks"][1]["parameters"].update(R=100, delaySteps=1)
    monkeypatch.setenv("PYTHON_MODELICA_PARALLEL", "1")
    compare_runs(tmp_path, monkeypatch, diagram, kernels=(
        "_jit_rates_0", "_jit_rates_1", "_jit_delay", "_jit_outputs_1", "_jit_outputs_5"))


def test_cached_drive_follows_controller_writes(tmp_path, monkeypatch):
    # One multicopter drive exercises three-phase equations and a sampled shaft.
    drive = json.loads((EXAMPLES / "multicopter/Drive_CW/diagram.json").read_bytes())
    diagram = circuit()
    diagram["blocks"].append(dict(name="Drive", id="Drive", type="Subsystem", diagram=drive,
                                  parameters={}, x=0, y=0, rotation=0))
    diagram["settings"].update(time_step=.0002, end_time=.01, domain_time_steps={"multibody": .002})
    diagram["controller_code"] = """
        from math import pi
        drive = components.Drive
        drive.AC.V = 3 if time < .005 else 1
        drive.AC.f = 7
        drive.AC.phase = pi + drive.BLDC.phi
    """
    y = compare_runs(tmp_path, monkeypatch, diagram)
    assert y["Drive.BLDC_w"].max() > 0
    voltage = np.where(y["time"] < .005, 3, 1)
    angle = 2 * np.pi * 7 * y["time"] + np.pi + y["Drive.BLDC_phi"]
    np.testing.assert_allclose(y["Drive.AC_va"], np.sqrt(2 / 3) * voltage * np.sin(angle), atol=1e-12)

    # Exercise all three dispatchers again in a fresh process with a warm cache.
    monkeypatch.setenv("PYTHON_MODELICA_NUMBA", "1")
    program = """
import runpy
import sys
model = runpy.run_path(sys.argv[1])
model["SympyPhysicalSimulator"]().step()
for name in ("_jit_rates", "_jit_outputs_1", "_jit_interface"):
    kernel = model[name]
    assert kernel.targetoptions["nogil"], name
    assert kernel.nopython_signatures, name
    assert kernel.stats.cache_hits and not kernel.stats.cache_misses, name
"""
    model = tmp_path / "model/sympy_physical_simulator.py"
    subprocess.run([sys.executable, "-I", "-B", "-c", program, model],
                   cwd=tmp_path, check=True, timeout=20)
