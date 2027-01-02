"""Logging samples the adaptive trajectory without feeding it back to the model."""

import json
from unittest.mock import Mock, call, patch

import numpy as np
from numpy.testing import assert_allclose, assert_array_equal
import pytest
from scipy.integrate import solve_ivp

from src.python_modelica.simulations import runner
from src.python_modelica.simulations.settings import SimulationSettings
from tests import ROOT
from tests.support.circuits import circuit, series
from tests.support.models import load_model, solve


@pytest.mark.parametrize("method", ["rk45", "radau"])
def test_dense_output_between_solver_steps_and_partial_last_step(tmp_path, method):
    data = series("R1", "C1")
    data["blocks"].extend(circuit("Body1")["blocks"])
    data["settings"].update(solver=method, time_step=.02, end_time=.053, output_interval=.003,
                            max_step=.007, rtol=1e-9, atol=1e-11, gravity=10)
    model = load_model(tmp_path, data)
    settings = SimulationSettings(**data["settings"])
    with patch("scipy.integrate.solve_ivp", wraps=solve_ivp) as integrate:
        direct = solve(model, settings)
        generated = runner.run(tmp_path / "project")
    # Three intervals each for circuit and body, in each solver path.
    assert integrate.call_count == 12
    for result in (direct, generated):
        t = result.time
        assert_allclose(t, np.r_[np.arange(18) * .003, .053])
        voltage = 12 * (1 - np.exp(-t / .01))
        assert_allclose(result.variables["C1_v"], voltage, rtol=1e-8)
        assert_allclose(result.variables["R1_i"],
                        (12 - voltage) / 100, atol=1e-9)
        assert_allclose(result.variables["Body1_z"], -5 * t**2, atol=1e-12)
        assert_allclose(result.variables["Body1_vz"], -10 * t, atol=1e-12)


@pytest.mark.parametrize("period", [.003, .02, .125])
def test_held_controller_writes_and_automatic_period_do_not_follow_logging(tmp_path, period):
    data = series("L1")
    data["blocks"][0]["controller"] = {"write": ["V"]}
    data["controller_code"] = "self.count = getattr(self, 'count', 0) + 1\nV1_V = self.count"
    data["settings"].update(time_step=.01, end_time=.055,
                            solver="rk45", output_interval=period)
    load_model(tmp_path, data)
    progress = Mock()
    result = runner.run(tmp_path / "project", progress=progress)
    assert progress.report.call_args_list == [call(i, 6) for i in range(7)]
    t = result.time
    assert_allclose(t, np.r_[np.arange(0, .055, period), .055])
    ticks = np.floor(t / .01 + 1e-12)
    assert_array_equal(result.variables["V1_V"], 1 + ticks)
    assert_array_equal(result.variables["L1_v"], 1 + ticks)
    expected = ticks * (ticks + 1) / 2 + (t / .01 - ticks) * (ticks + 1)
    assert_allclose(result.variables["L1_i"], expected, atol=1e-12)


@pytest.mark.parametrize("load", ["L1", "R1"])
def test_log_samples_at_pulse_edges_and_inside_each_level(tmp_path, load):
    data = series(load, source="Pulse1")
    data["settings"].update(time_step=.023, solver="rk45",
                            end_time=.041, output_interval=.001)
    data["blocks"][0]["parameters"] = dict(V=2, f=100, duty=.3)
    model = load_model(tmp_path, data)
    for result in (solve(model, SimulationSettings(**data["settings"])), runner.run(tmp_path / "project")):
        ticks = np.arange(42)
        voltage = np.where(ticks % 10 < 3, 2., 0.)
        assert_allclose(result.variables["Pulse1_v"], voltage)
        if load == "R1":
            assert_allclose(result.variables["R1_i"], voltage / 100)
        else:
            assert_allclose(
                result.variables["L1_i"], .2 * (ticks // 10 * 3 + np.minimum(ticks % 10, 3)))


@pytest.mark.parametrize("step", [.001, .01])
def test_fractional_period_records_each_control_tick_and_endpoint_once(tmp_path, step):
    data = series("R1")
    data["blocks"][0]["controller"] = {"write": ["V"]}
    data["controller_code"] = "V1_V = 1 + time"
    data["settings"].update(time_step=step, end_time=6 *
                            step, solver="rk45", output_interval=step / 3)
    load_model(tmp_path, data)
    result = runner.run(tmp_path / "project")
    assert_allclose(result.time, np.arange(19) * step / 3)
    assert_array_equal(
        result.variables["V1_V"], 1 + (np.arange(19) // 3) * step)


@pytest.mark.parametrize("delay", [0, 1])
def test_pendulum_logging_cannot_change_feedback_or_motion(tmp_path, delay):
    data = json.loads(
        (ROOT / "src/python_modelica/examples/rotary_inverted_pendulum.json").read_bytes())
    child = next(b["diagram"]
                 for b in data["blocks"] if b["name"] == "PendulumModel")
    arm = next(b for b in child["blocks"] if b["name"] == "Arm")
    arm["parameters"]["delaySteps"] = delay
    # Use every 1 ms base tick as the reference for both logging grids.
    data["settings"].update(
        end_time=.021, output_interval=.001, simulation_mode="numba")
    load_model(tmp_path, data)
    folder = tmp_path / "project"
    reference = runner.run(folder)
    for period, a, b in [(.0025, 5, 2), (.0005, 1, 2)]:
        sim = runner._load_simulator(folder)
        sim.output_interval = period
        result = runner.record(sim)
        assert result.time[-1] == .021
        assert_allclose(result.time[:-1:b], reference.time[:-1:a])
        for key, values in reference.variables.items():
            assert_array_equal(
                result.variables[key][:-1:b], values[:-1:a], err_msg=key)
            assert result.variables[key][-1] == values[-1], key
        assert_allclose(result.variables["DCMotorModel.Motor_w"],
                        result.variables["PendulumModel.Arm_w"], atol=1e-11)
        # The controller holds its last command across intermediate log samples.
        ticks = np.floor(result.time / .005 + 1e-12).astype(int) * 5
        assert_array_equal(result.variables["DCMotorModel.Drive_V"],
                           reference.variables["DCMotorModel.Drive_V"][ticks])


@pytest.mark.parametrize("solver, end, times", [
    ("rk45", 0, [0.]), ("euler", .005, [0., .002, .004, .005]
                        ), ("rk4", .005, [0., .002, .004, .005]),
])
def test_zero_length_run_and_fixed_grid(tmp_path, solver, end, times):
    data = series("R1")
    data["settings"].update(solver=solver, time_step=.002,
                            output_interval=.003, end_time=end)
    model = load_model(tmp_path, data)
    for result in (solve(model, SimulationSettings(**data["settings"])), runner.run(tmp_path / "project")):
        assert_allclose(result.time, times)
        assert_allclose(result.variables["R1_v"], 12)
