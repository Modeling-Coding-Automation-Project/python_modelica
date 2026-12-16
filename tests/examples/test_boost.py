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

    def pulses(voltage):
        pi = controller()
        commands = [pi.step(index * 50e-6, R1_v=voltage) for index in range(2000)]
        assert set(commands) <= {0, 1}
        return np.array(commands).reshape(-1, 10).sum(axis=1)

    # A persistent positive error widens the PWM pulse until the duty limit.
    # At the fixed 20 V target the integrator stays zero for the full 100 ms.
    below = pulses(10)
    assert 0 < below[0] < below[20] < below[-1] == 7
    assert not pulses(20).any()


def test_boost_reaches_and_holds_20_v_with_ideal_switch(tmp_path):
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
        assert_allclose(result["L1_i"], result["SW1_i"] + result["D1_i"], atol=1e-10)
        assert_allclose(result["D1_i"], result["C1_i"] + result["R1_i"], atol=1e-10)

        # The closed switch clamps the diode anode, while the open switch
        # carries no current. Both modes must work with Ron = Goff = 0.
        closed = np.isclose(result["SW1_v"], 0, atol=1e-10)
        assert_allclose(result["SW1_i"][~closed], 0, atol=1e-10)
        assert_allclose(result["D1_v"][closed], -voltage[closed], atol=1e-10)
        assert_allclose(result["D1_i"][closed], 0, atol=1e-12)
        assert_allclose(result["D1_v"][~closed], 0, atol=1e-12)
        assert np.all(result["L1_i"] > 0)

        # After startup, check every 10 ms window (20 PWM periods) until the end.
        settled = (result["time"] >= 0.04) & (result["time"] < 0.1)
        windows = voltage[settled].reshape(-1, 200)
        assert_allclose(windows.mean(axis=1), 20, atol=0.25)
        assert np.all(np.ptp(windows, axis=1) < 2)
        # Boosting 12 V to 20 V requires a 40% duty cycle (4 of 10 steps).
        assert np.all(closed[settled].reshape(-1, 10).sum(axis=1) == 4)
