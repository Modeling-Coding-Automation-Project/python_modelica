"""Run the saved induction motor example with the generated controller."""

import inspect
import json
from runpy import run_path

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from src.python_modelica.simulations.runner import run
from tests import ROOT


EXAMPLE = ROOT / "src/python_modelica/examples/induction_motor_speed_control.json"


def test_controller_uses_only_measured_speed_and_stator_currents(tmp_path):
    data = json.loads(EXAMPLE.read_bytes())
    store = ProjectStore(tmp_path)
    store.create("", "motor", data)
    source = tmp_path / "motor/controller.py"
    step = run_path(str(source))["Controller"]().step
    assert list(inspect.signature(step).parameters) == [
        "time", "IM1_w", "IM1_iAlpha", "IM1_iBeta"]
    controller, *writes = step(0.0, 0.0, 0.0, 0.0)
    assert controller == {"log": {}, "simulation": {"end_flag": False}}
    assert np.isfinite(writes).all()

    # A fresh project with different motor constants must keep the same controller.
    motor = next(b for b in data["blocks"] if b["name"] == "IM1")
    motor["parameters"].update(
        N=3, Rs=2.0, Rr=1.5, Lls=0.006, Llr=0.007, Lm=0.1)
    store.create("", "other", data)
    assert (tmp_path / "other/controller.py").read_bytes() == source.read_bytes()


def test_two_speed_commands_with_balanced_voltage_and_positive_slip(tmp_path):
    data = json.loads(EXAMPLE.read_bytes())
    ProjectStore(tmp_path).create("", "motor", data)
    result = run(tmp_path / "motor")
    t, y = result.time, result.variables
    rpm = y["IM1_w"] * 30 / np.pi
    assert_allclose(t, np.arange(6401) * 0.00025)
    assert_allclose(rpm[t <= 0.1], 0, atol=1e-8)
    for start, end, target in [(0.65, 0.85, 500), (1.4, 1.6, 1000)]:
        settled = (start <= t) & (t <= end)
        assert_allclose(rpm[settled], target, atol=0.01)
        # A loaded four-pole induction motor turns below synchronous speed.
        synchronous = 60 * y["Vac1_f"][settled] / 2
        assert np.all((synchronous > target) & (synchronous < 1.05 * target))
        assert_allclose(y["IM1_Te"][settled], (0.02 + 0.001)
                        * y["IM1_w"][settled], atol=0.002)

    assert_allclose(y["IM1_i0"], 0, atol=1e-10)
    assert max(y["Vac1_V"]) <= 180 * np.sqrt(2 / 3)
    for n, phase, offset in [(1, "a", 0), (2, "b", -2 * np.pi / 3), (3, "c", 2 * np.pi / 3)]:
        source = f"Vac{n}_"
        assert_allclose(y[source + "V"], y["Vac1_V"])
        assert_allclose(y[source + "f"], y["Vac1_f"])
        assert_allclose(y[source + "phase"] - y["Vac1_phase"], offset)
        assert_allclose(y[source + "v"], y["IM1_v" + phase], atol=1e-9)
        assert_allclose(y[source + "i"], -y["IM1_i" + phase], atol=1e-9)

    # Replay the three measurements at control instants. Only the test sees
    # the actual rotor flux, which is recorded by the physical simulator.
    controller = run_path(
        str(tmp_path / "motor/controller.py"))["Controller"]()
    settings = data["settings"]
    stride = round(settings["controller_time_step"] / settings["time_step"])
    estimates = []
    for i in range(0, len(t), stride):
        controller.step(t[i], y["IM1_w"][i], y["IM1_iAlpha"]
                        [i], y["IM1_iBeta"][i])
        estimates.append(controller.rotor_flux)
    actual = y["IM1_psiAlpha"] + 1j * y["IM1_psiBeta"]
    assert_allclose(estimates, actual[::stride], rtol=0, atol=0.0005)
    controller.step(0.0, 0.0, 0.0, 0.0)
    assert controller.rotor_flux == 0j


def test_speed_feedback_increases_slip_when_the_load_doubles(tmp_path):
    data = json.loads(EXAMPLE.read_bytes())
    damper = next(b for b in data["blocks"] if b["name"] == "RDamp1")
    damper["controller"] = {"write": ["d"]}
    data["controller_code"] += "\nRDamp1_d = 0.02 if time < 1.25 else 0.04"
    ProjectStore(tmp_path).create("", "loaded", data)
    result = run(tmp_path / "loaded")
    y = result.variables
    rpm = y["IM1_w"] * 30 / np.pi
    assert 950 < rpm[result.time > 1.25].min() < 995
    assert_allclose(rpm[-1], 1000, atol=0.05)
    assert y["Vac1_f"][-1] > y["Vac1_f"][result.time < 1.25][-1] + 0.5
    assert_allclose(y["IM1_Te"][-1], (0.04 + 0.001)
                    * y["IM1_w"][-1], atol=0.002)
