"""Closed-loop speed tracking and phase feedback in the three-phase PMSM example."""

import json
from runpy import run_path

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from src.python_modelica.simulations.controller import controller_spec
from src.python_modelica.simulations.runner import run
from tests import ROOT


EXAMPLE = ROOT / "src/python_modelica/examples/pmsm_speed_control.json"


def test_pmsm_speed_tracking_and_three_phase_drive(tmp_path):
    data = json.loads(EXAMPLE.read_bytes())
    settings = data["settings"]
    assert settings["time_step"] == 100e-6
    assert settings["controller_time_step"] == 200e-6
    assert settings["end_time"] == 0.1
    ProjectStore(tmp_path).create("", "motor", data)
    result = run(tmp_path / "motor")
    t, y = result.time, result.variables
    assert_allclose(t, np.arange(1001) * 100e-6)
    rpm = y["PMSM1_w"] * 30 / np.pi
    reference = 300 * (1 - np.cos(np.pi * np.minimum(t / 0.060, 1)))
    assert_allclose(rpm, reference, atol=1)
    assert_allclose(rpm[t >= 0.08], 600, atol=0.01)
    assert_allclose(y["PMSM1_id"], 0, atol=0.05)
    assert_allclose(y["PMSM1_i0"], 0, atol=1e-10)
    assert 60 < np.max(y["PMSM1_iq"]) < 70
    assert_allclose(y["PMSM1_Te"][-1], 0.02 * 600 * np.pi / 30, atol=1e-4)

    # Only the source parameters are held between samples. The voltages
    # continue to rotate at the sampled electrical angular velocity.
    assert np.max(y["Vac1_V"]) <= 24
    for n, phase in enumerate("abc", 1):
        source = f"Vac{n}_"
        assert_allclose(y[source + "v"], y["PMSM1_v" + phase], atol=1e-10)
        assert_allclose(y[source + "i"], -y["PMSM1_i" + phase], atol=1e-10)
        assert_allclose(y[source + "f"][::2], 6 * rpm[::2] / 60)
        for key in ("V", "f", "phase"):
            command = y[source + key]
            assert_allclose(command[1::2], command[:-1:2])
    assert_allclose(y["Vac2_phase"] - y["Vac1_phase"], -2 * np.pi / 3)
    assert_allclose(y["Vac3_phase"] - y["Vac1_phase"], 2 * np.pi / 3)


def test_speed_recovers_when_damper_load_quadruples(tmp_path):
    data = json.loads(EXAMPLE.read_bytes())
    damper = next(b for b in data["blocks"] if b["name"] == "RDamp1")
    damper["controller"] = {"write": ["d"]}
    data["controller_code"] += "\nRDamp1_d = 0.02 if time < 0.065 else 0.08"
    ProjectStore(tmp_path).create("", "motor", data)
    result = run(tmp_path / "motor")
    rpm = result.variables["PMSM1_w"] * 30 / np.pi
    assert 590 < rpm[result.time > 0.065].min() < 598
    assert_allclose(rpm[-1], 600, atol=0.1)
    assert_allclose(result.variables["PMSM1_Te"]
                    [-1], 0.08 * 20 * np.pi, atol=0.02)


def test_controller_compensates_measured_phase_voltage_error(tmp_path):
    data = json.loads(EXAMPLE.read_bytes())
    ProjectStore(tmp_path).create("", "motor", data)
    controller = run_path(
        str(tmp_path / "motor/controller.py"))["Controller"]()
    spec = controller_spec(data)
    assert set(spec.reads) == {
        "Vac1_v", "Vac1_i", "Vac2_v", "Vac2_i", "Vac3_v", "Vac3_i",
        "PMSM1_phi", "PMSM1_w",
    }
    inputs = {key: 0.0 for key in spec.reads}
    # At rest, with zero speed and current errors, only voltage feedback acts.
    error = np.array([1.0, -0.25, -0.75])
    for n, value in enumerate(error, 1):
        inputs[f"Vac{n}_v"] = value
    _, *output = controller.step(0.0, **inputs)
    command = dict(zip(spec.writes, output, strict=True))
    voltage = [command[f"Vac{n}_V"] *
               np.sin(command[f"Vac{n}_phase"]) for n in (1, 2, 3)]
    assert_allclose(voltage, -0.25 * error)
