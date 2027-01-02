"""Sampled drives must consume one delay tick, regardless of RK stages."""

import shutil
from unittest.mock import patch

import numpy as np
import pytest

from src.python_modelica.projects import ProjectStore
from src.python_modelica.simulations.runner import _load_simulator, record
from tests.support.circuits import circuit


def _drives():
    data = circuit("RInterface1", "RInterface2", "Torque1", "Body1", "Body2", "RRef1", "J1",
                   "Vel1", "TInterface1", "Ref1", "Body3", wires=[
                       ("Torque1.p", "RInterface1.p"), ("Torque1.p",
                                                        "RInterface2.p"), ("Torque1.p", "J1.p"),
                       ("Torque1.n", "RRef1.p"), ("RRef1.p",
                                                  "RInterface1.n"), ("RRef1.p", "RInterface2.n"),
                       ("RInterface1.frame_b",
                        "Body1.frame_a"), ("RInterface2.frame_b", "Body2.frame_a"),
                       ("Vel1.p", "TInterface1.p"), ("Vel1.n",
                                                     "TInterface1.n"), ("Ref1.p", "TInterface1.n"),
                       ("TInterface1.frame_b", "Body3.frame_a"),
                   ])
    data["settings"].update(
        time_step=.001, end_time=.0175, gravity=0., solver="euler")
    parts = {b["name"]: b for b in data["blocks"]}
    for i in (1, 2):
        parts[f"RInterface{i}"]["parameters"].update(
            delaySteps=3, timeConstant=.002)
        parts[f"Body{i}"]["parameters"].update(
            r_CM_x=0., r_CM_y=0., I_33=float(i))
    parts["J1"]["parameters"]["J"] = 1.
    parts["J1"]["controller"] = {"write": ["J"]}
    parts["Torque1"]["controller"] = {"write": ["tau0"]}
    parts["Vel1"]["controller"] = {"write": ["v0"]}
    parts["TInterface1"]["parameters"].update(delaySteps=1, timeConstant=.003)
    data["controller_code"] = """
        Torque1_tau0 = 8 + 1000*time
        Vel1_v0 = 1.5 - 120*time
        J1_J = 1. if time < .007 else 1.5
    """
    return data


def test_sampled_shaft_and_prescribed_motion_at_two_clock_rates(tmp_path):
    pytest.importorskip("pybind11")
    if not shutil.which("cmake"):
        pytest.skip("CMake is required to compile the C++ kernels")

    store = ProjectStore(tmp_path)
    project = store.create("", "drives", _drives())
    folder = tmp_path / "drives"
    for method, stride in (("euler", 1), ("rk4", 4)):
        # Keep the scalar solver unchanged to reuse the extension. Exercise
        # both spatial integrators and end with a partial interval on both grids.
        project["diagram"]["settings"].update(simulation_mode="normal",
                                              domain_time_steps={"multibody": .001 * stride})
        project = store.save(**project)
        normal = _load_simulator(folder)
        normal._motion_method = method
        reference = record(normal)
        project["diagram"]["settings"]["simulation_mode"] = "cpp"
        project = store.save(**project)
        sim = _load_simulator(folder)
        sim._motion_method = method
        assert sim.motion_stride == stride
        assert sim._coupling.native is not None
        initial_inertia = sim._coupling.inertia.copy()
        with patch.object(sim._coupling, "rates", side_effect=AssertionError("Python boundary rate")):
            actual = record(sim)
        assert sim._mechanism._fixed_step.steps == (
            sim.step_count + stride - 1) // stride
        assert np.max(abs(sim._coupling.inertia - initial_inertia)) > .1
        np.testing.assert_array_equal(actual.time, reference.time)
        assert actual.variables["J1_w"][-1] > 0.
        assert actual.variables["Body3_x"][-1] > 0.
        # A step delegated to general contact geometry must use the same
        # delayed inputs even when the Python rate callback runs all stages.
        fallback = _load_simulator(folder)
        fallback._motion_method = method
        fallback._mechanism._fixed_step = None
        replay = record(fallback)
        for key, values in reference.variables.items():
            np.testing.assert_allclose(
                actual.variables[key], values, atol=1e-11, rtol=1e-10, err_msg=key)
            np.testing.assert_allclose(
                replay.variables[key], values, atol=1e-11, rtol=1e-10, err_msg=key)
