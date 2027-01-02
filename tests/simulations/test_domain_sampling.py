"""Base clocks, partial intervals and sampled 1D/3D coupling."""

from unittest.mock import patch

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.blocks.electrical import validate_diagram
from src.python_modelica.simulations import runner, simulator
from src.python_modelica.simulations.settings import SimulationSettings, domain_strides
from tests.simulations.test_multibody_interfaces import simulate
from tests.simulations.test_sampled_interfaces import torque_drive
from tests.support.circuits import circuit, series
from tests.support.models import load_model


@pytest.mark.parametrize("periods", [
    None, [], 1, {"unknown": .002}, {"thermal": True}, {"electrical": 0},
    {"threePhase": -.001}, {"thermal": .0005}, {"rotational": .0015},
    {"translational": np.nan}, {"multibody": np.inf}, {"multibody": "0.002"},
])
def test_invalid_domain_steps(periods):
    data = circuit()
    data["settings"]["domain_time_steps"] = periods
    with pytest.raises(ValueError):
        validate_diagram(data)


def test_domain_periods_use_exact_decimal_ratios():
    assert domain_strides(SimulationSettings()) == {}
    assert domain_strides(SimulationSettings(time_step=.0001, domain_time_steps={
        "electrical": .0001, "thermal": .0003, "multibody": .002,
    })) == {"electrical": 1, "thermal": 3, "multibody": 20}
    with pytest.raises(ValueError):
        SimulationSettings(time_step=.0001, domain_time_steps={
                           "thermal": .00030000000000001})


def check_parallel(tmp_path, monkeypatch, serial, expected):
    """Record the (base tick, number of worker jobs) for each barrier."""
    monkeypatch.setenv("PYTHON_MODELICA_PARALLEL", "1")
    sim = runner._load_simulator(tmp_path / "project")
    pool = simulator._workers()
    assert pool._max_workers == 8
    submit, wait = pool.submit, simulator.wait
    submitted, waited = [], []

    def track_submit(*args):
        submitted.append(sim._index + 1)
        return submit(*args)

    def track_wait(jobs):
        waited.append((sim._index + 1, len(jobs)))
        return wait(jobs)

    monkeypatch.setattr(pool, "submit", track_submit)
    monkeypatch.setattr(simulator, "wait", track_wait)
    actual = runner.record(sim)
    assert submitted == [tick for tick,
                         count in expected for _ in range(count)]
    assert waited == expected
    for key, values in serial.items():
        np.testing.assert_array_equal(
            actual.variables[key], values, err_msg=key)


@pytest.mark.parametrize("method", ["rk4", "rk45", "radau"])
def test_decoupled_domains_have_independent_clocks_and_partial_last_step(tmp_path, method, monkeypatch):
    data = series("R1", "C1")
    data["blocks"].extend(circuit("Body1")["blocks"])
    data["settings"].update(solver=method, time_step=.001, end_time=.0075, gravity=10,
                            domain_time_steps={"electrical": .003, "multibody": .004})
    monkeypatch.setenv("PYTHON_MODELICA_PARALLEL", "0")
    t, y = simulate(tmp_path, data)
    # The two clocks coincide only at the last partial interval.
    check_parallel(tmp_path, monkeypatch, y, [(8, 1)])
    assert_allclose(t, np.r_[np.arange(8) * .001, .0075])
    electrical = np.array([0, 0, 0, 3, 3, 3, 6, 6, 7.5]) * .001
    spatial = np.array([0, 0, 0, 0, 4, 4, 4, 4, 7.5]) * .001
    assert_allclose(y["C1_v"], -12 * np.expm1(-electrical / .01), atol=.0005)
    assert_allclose(y["Body1_z"], -5 * spatial**2, atol=1e-13)
    assert_allclose(y["Body1_vz"], -10 * spatial, atol=1e-13)


@pytest.mark.parametrize("steps, expected", [
    ({}, [(10, 1), (20, 1), (23, 1)]),
    ({"thermal": .001}, [(5, 1), (10, 2), (15, 1), (20, 2), (23, 2)]),
    ({"thermal": .0006, "electrical": .0006}, [(23, 1)]),
])
def test_workers_only_synchronize_on_coincident_solves(tmp_path, monkeypatch, steps, expected):
    data = circuit("V1", "Rheat1", "C1", "Mass1", "GND1", "Torque1", "RInterface1", "Body1", "RRef1", wires=[
        ("V1.p", "Rheat1.p"), ("Rheat1.n", "C1.p"), ("C1.n", "V1.n"),
        ("V1.n", "GND1.p"), ("Rheat1.heatPort", "Mass1.p"),
        ("Torque1.p", "RInterface1.p"), ("Torque1.n", "RRef1.p"),
        ("RInterface1.n", "RRef1.p"), ("RInterface1.frame_b", "Body1.frame_a"),
    ])
    data["settings"].update(time_step=.0002, end_time=.0045, gravity=0,
                            domain_time_steps={"multibody": .002, **steps})
    data["blocks"][1]["parameters"].update(R=100, delaySteps=1)
    source, port, body = data["blocks"][5:8]
    source["controller"] = {"write": ["tau0"]}
    data["controller_code"] = "Torque1_tau0 = 1 + 5000*time"
    port["parameters"]["delaySteps"] = 1
    body["parameters"].update(I_33=1, r_CM_x=0, r_CM_y=0)
    load_model(tmp_path, data)
    monkeypatch.setenv("PYTHON_MODELICA_PARALLEL", "0")
    serial = runner.record(runner._load_simulator(tmp_path / "project"))
    check_parallel(tmp_path, monkeypatch, serial.variables, expected)
    # Integrate the delayed torque every 200 µs and for 100 µs on the last step.
    assert_allclose(serial.variables["Body1_wz"], [
                    0] * 10 + [.009] * 10 + [.038] * 3 + [.0484])


@pytest.mark.parametrize("steps", [0, 1])
def test_direct_coupling_uses_base_clock_and_delayed_drive_keeps_every_impulse(tmp_path, steps):
    data = torque_drive()
    data["settings"].update(time_step=.01, end_time=.095, gravity=0,
                            domain_time_steps={"multibody": .04})
    source, port, body = data["blocks"][:3]
    source["controller"] = {"write": ["tau0"]}
    port["parameters"]["delaySteps"] = steps
    body["parameters"].update(I_33=1, r_CM_x=0, r_CM_y=0)
    data["controller_code"] = "Torque1_tau0 = 1 + 100*time"
    load_model(tmp_path, data)
    sim = runner._load_simulator(tmp_path / "project")
    assert sim.motion_stride == (4 if steps else 1)
    y = runner.record(sim).variables
    if steps:
        # Torque [0,1,2,3] then [4,5,6,7] then 8 for 10 ms and 9 for 5 ms.
        assert_allclose(y["Body1_wz"], [0] * 4 + [.06]
                        * 4 + [.28] * 2 + [.405])
    else:
        assert_allclose(np.diff(y["Body1_wz"]), np.r_[
                        np.arange(1, 10) * .01, .05])
    assert_allclose(y["Torque1_tau0"], np.r_[np.arange(1, 11), 10])


@pytest.mark.parametrize("stride", [2, 5])
def test_shorted_motor_uses_current_shaft_reaction_between_body_samples(tmp_path, stride):
    # The humanoid elbow, reduced to one axis with no contacts or controller.
    data = circuit("Motor1", "RInterface1", "Body1", "GND1", wires=[
        ("Motor1.p", "GND1.p"), ("Motor1.n", "GND1.p"),
        ("Motor1.flange", "RInterface1.p"), ("Motor1.support", "RInterface1.n"),
        ("RInterface1.frame_b", "Body1.frame_a"),
    ])
    data["settings"].update(time_step=.001, end_time=.3, gravity=0)
    motor, port, body = data["blocks"][:3]
    motor["initial"] = dict(i=1)
    motor["parameters"].update(R=.25, L=.00025, k=12 / 7, J=.012)
    port["parameters"]["delaySteps"] = 1
    body["parameters"].update(I_33=.004, r_CM_x=0, r_CM_y=0)
    _, reference = simulate(tmp_path / "base", data)
    period = .001 * stride
    data["settings"]["domain_time_steps"] = {"multibody": period}
    _, y = simulate(tmp_path / "slow", data)
    # For this constant inertia, the reaction estimate is exact. Keep the
    # commanded delay even though the body only advances on the slow clock.
    assert_allclose(y["Motor1_w"][:3], [0, 0, .001 * (12 / 7) / .016])
    samples = np.arange(len(y["Body1_wz"])) // stride * stride
    assert_allclose(y["Body1_wz"], reference["Body1_wz"][samples])
    assert_allclose(y["Motor1_i"], reference["Motor1_i"])
    assert_allclose(y["RInterface1_tau"], reference["RInterface1_tau"])
    assert np.max(np.abs(y["Body1_wz"][-20:])) < .001

    # Check the integration intervals directly. Held output alone cannot
    # distinguish the requested step from a series of shorter steps.
    sim = runner._load_simulator(tmp_path / "slow" / "project")
    sim.end_time = 2 * period + .0015
    system = sim._mechanism
    with patch.object(system, "step", wraps=system.step) as advance:
        previous = system.state.y.copy()
        while sim.step():
            if sim._index % stride and sim.time < sim.end_time:
                np.testing.assert_array_equal(system.state.y, previous)
            else:
                previous = system.state.y.copy()
    assert_allclose([call.args[0] for call in advance.call_args_list], [
                    period, period, .0015])


def test_prescribed_speed_integrates_delayed_filtered_input_and_logging_is_passive(tmp_path):
    data = circuit("Vel1", "TInterface1", "Ref1", "Body1", wires=[
        ("Vel1.p", "TInterface1.p"), ("Vel1.n", "TInterface1.n"),
        ("Ref1.p", "TInterface1.n"), ("TInterface1.frame_b", "Body1.frame_a"),
    ])
    data["settings"].update(time_step=.01, end_time=.095, gravity=0, solver="rk45",
                            domain_time_steps={"multibody": .04})
    data["blocks"][0]["parameters"]["v0"] = 1.5
    data["blocks"][1]["parameters"].update(delaySteps=1, timeConstant=.02)
    t, y = simulate(tmp_path, data)
    elapsed = np.maximum(
        np.r_[np.zeros(4), np.full(4, .04), .08, .08, .095] - .01, 0)
    speed = -1.5 * np.expm1(-elapsed / .02)
    assert_allclose(y["Body1_vx"], speed, atol=1e-12)
    assert_allclose(y["Body1_x"], 1.5 * elapsed - .02 * speed, atol=1e-12)
    sim = runner._load_simulator(tmp_path / "project")
    sim.output_interval = .0025
    result = runner.record(sim)
    for key, values in y.items():
        assert_allclose(
            result.variables[key][np.rint(t / .0025).astype(int)], values)


def test_fast_controller_writes_do_not_change_the_start_of_a_slow_step(tmp_path):
    data = series("R1", "C1")
    data["settings"].update(time_step=.001, end_time=.007, solver="euler",
                            domain_time_steps={"electrical": .003})
    data["blocks"][0]["controller"] = {"write": ["V"]}
    data["controller_code"] = "V1_V = 1 + 1000*time"
    load_model(tmp_path, data)
    y = runner.run(tmp_path / "project").variables
    # RC = 10 ms. The three Euler steps use 1, 4 and 7 V respectively.
    assert_allclose(y["V1_V"], np.arange(1, 9))
    assert_allclose(y["V1_v"], [1, 1, 1, 4, 4, 4, 7, 8])
    assert_allclose(y["C1_v"], [0, 0, 0, .3, .3, .3, 1.41, 1.969])
