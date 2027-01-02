"""Run the boost example through its generated PI controller and simulator."""

import json
from runpy import run_path

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from tests import ROOT


def create_boost(store):
    example = ROOT / "src/python_modelica/examples/boost.json"
    diagram = json.loads(example.read_bytes())
    return store.create("", "boost", diagram)


def test_boost_pi_responds_to_voltage_and_accumulates_error(tmp_path):
    create_boost(ProjectStore(tmp_path))
    controller = run_path(str(tmp_path / "boost/controller.py"))["Controller"]

    def commands(voltage):
        pi = controller()
        return np.array([pi.step(index * 50e-6, R1_v=voltage)[1] for index in range(2000)])

    # The PI controller outputs a continuous command. Only the source generates pulses.
    below = commands(10)
    assert 0 < below[0] < below[20] < below[-1] == 0.7
    assert np.all(np.diff(below) >= 0)
    assert not commands(20).any()
    assert not commands(25).any()


def test_boost_reaches_and_holds_20_v_with_pulse_driven_mosfet(tmp_path):
    store = ProjectStore(tmp_path)
    project = create_boost(store)
    store.run(project["path"], project["revision"])
    with np.load(tmp_path / "boost/result.npz", allow_pickle=False) as result:
        assert_allclose(result["time"], np.linspace(0, 0.1, 2001))
        voltage = result["R1_v"]
        assert_allclose(result["V1_v"], 12)
        assert_allclose(voltage[0], 12)
        assert_allclose(voltage, result["C1_v"])
        assert_allclose(voltage, 10 * result["R1_i"], atol=1e-10)
        assert_allclose(result["L1_i"], result["Q1_i"] +
                        result["D1_i"], atol=1e-10)
        assert_allclose(result["D1_i"], result["C1_i"] +
                        result["R1_i"], atol=1e-10)

        assert "SW1_control" not in result
        # 1.9 kHz carrier sampled at 20 kHz
        phase = np.arange(2001) * 19 % 200 / 200
        closed = phase < result["Pulse1_duty"]
        np.testing.assert_array_equal(
            result["Pulse1_v"], np.where(closed, 5, 0))
        assert_allclose(result["Pulse1_i"], 0)
        assert_allclose(result["Q1_v"][closed], 0.01 *
                        result["Q1_i"][closed], atol=1e-10)
        assert_allclose(result["Q1_i"][~closed], 1e-8 *
                        result["Q1_v"][~closed], atol=1e-10)
        assert_allclose(result["D1_v"], result["Q1_v"] - voltage, atol=1e-10)
        assert_allclose(result["D1_i"][closed], 0, atol=1e-12)
        assert_allclose(result["D1_v"][~closed], 0, atol=1e-12)
        assert np.all(result["L1_i"] > 0)

        # After startup, check every 10 ms window (19 PWM periods) until the end.
        settled = (result["time"] >= 0.04) & (result["time"] < 0.1)
        windows = voltage[settled].reshape(-1, 200)
        assert_allclose(windows.mean(axis=1), 20, atol=0.25)
        assert np.all(np.ptp(windows, axis=1) < 2)
        # The command approaches 1 - 12/20. The carrier need not align with the time grid.
        assert_allclose(
            result["Pulse1_duty"][settled].reshape(-1, 200).mean(axis=1), 0.4, atol=0.01)
