"""Sampled electromechanical coupling in the symbolic and generated models."""

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.simulations import runner
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit
from tests.support.models import generate, load_model, solve


def locked_motor(steps, tau):
    data = circuit("Motor1", "RRef1", "RRef2", "GND1", wires=[
        ("Motor1.p", "GND1.p"), ("Motor1.n", "GND1.p"),
        ("Motor1.flange", "RRef1.p"), ("Motor1.support", "RRef2.p"),
    ])
    motor = data["blocks"][0]
    motor["initial"] = dict(i=2)
    motor["parameters"].update(
        R=0, L=1, k=3, delaySteps=steps, timeConstant=tau)
    data["settings"].update(time_step=.01, end_time=.053)
    return data


@pytest.mark.parametrize("method, steps, tau", [
    ("euler", 1, 0), ("rk4", 0, .015), ("rk45", 2, .02), ("radau", 2, .02),
])
def test_torque_lag_and_opposite_housing_reaction(tmp_path, method, steps, tau):
    data = locked_motor(steps, tau)
    data["settings"].update(solver=method, max_step=.002)
    model = load_model(tmp_path, data)
    generate(model)
    for result in (solve(model, SimulationSettings(**data["settings"])), runner.run(tmp_path / "project")):
        # A short-circuited lossless winding at rest retains its initial current.
        age = result.time - .01 * steps
        torque = -6 * np.expm1(-np.maximum(age, 0) /
                               tau) if tau else 6 * (age >= 0)
        assert_allclose(result.variables["Motor1_i"], 2)
        assert_allclose(result.variables["Motor1_tau"], -torque)
        assert_allclose(result.variables["RRef1_tau"], torque)
        assert_allclose(result.variables["RRef2_tau"], -torque)


def test_moving_housing_feedback_and_parallel_rate_groups(tmp_path, monkeypatch):
    data = circuit("Motor1", "J1", "J2", "GND1", wires=[
        ("Motor1.p", "GND1.p"), ("Motor1.n", "GND1.p"),
        ("Motor1.support", "J1.p"), ("Motor1.flange", "J2.p"),
    ])
    data["settings"].update(time_step=.01, end_time=.1)
    motor = data["blocks"][0]
    motor["initial"] = dict(i=1)
    motor["parameters"].update(R=0, L=1, k=1, J=1, delaySteps=2)
    data["blocks"][1]["parameters"]["J"] = 2
    model = load_model(tmp_path, data)
    direct = solve(model, SimulationSettings(**data["settings"]))
    for parallel in ("0", "1"):
        monkeypatch.setenv("PYTHON_MODELICA_PARALLEL", parallel)
        simulator = runner._load_simulator(tmp_path / "project")
        mechanical, winding = simulator.rate_groups
        assert {simulator.state_names[i] for i in winding} == {"Motor1_i"}
        assert set(mechanical).isdisjoint(winding)
        y = runner.record(simulator).variables
        for key, values in direct.variables.items():
            assert_allclose(y[key], values, atol=1e-12)
        # Inertia 2 on both sides. Back EMF uses the latest relative speed
        # throughout the interval. Only the forward torque has a two-tick delay.
        assert_allclose(y["J1_w"], -y["J2_w"], atol=1e-12)
        assert_allclose(y["Motor1_w"], 2 * y["J2_w"], atol=1e-12)
        assert_allclose(np.diff(y["Motor1_i"]), -.01 *
                        y["Motor1_w"][:-1], atol=1e-12)
        assert_allclose(-y["J1_tau"], np.r_[0., 0., y["Motor1_i"][:-2]])
        assert_allclose(np.diff(y["Motor1_w"]), -.01 *
                        y["J1_tau"][:-1], atol=1e-12)


def test_delayed_drive_samples_controller_write_once_per_step(tmp_path):
    data = locked_motor(1, 0)
    data["blocks"][0]["controller"] = {
        "read": ["delaySteps", "timeConstant"], "write": ["k"]}
    data["controller_code"] = """
        assert Motor1_delaySteps == 1 and Motor1_timeConstant == 0
        Motor1_k = 1 + 100 * time
    """
    load_model(tmp_path, data)
    y = runner.run(tmp_path / "project").variables
    assert_allclose(y["Motor1_k"], [1, 2, 3, 4, 5, 6, 6])
    assert_allclose(y["RRef1_tau"], np.r_[0., 2 * y["Motor1_k"][:-1]])


@pytest.mark.parametrize("steps, tau", [(1, 0), (0, .02)])
def test_massless_damped_mount_cannot_jump_the_rotor_speed(tmp_path, steps, tau):
    data = circuit("Motor1", "RDamp1", "RRef1", "GND1", wires=[
        ("Motor1.p", "GND1.p"), ("Motor1.n", "GND1.p"),
        ("Motor1.support", "RDamp1.p"), ("RDamp1.n", "RRef1.p"),
    ])
    data["settings"].update(time_step=.01, end_time=.02,
                            solver="rk45", rtol=1e-10, atol=1e-12)
    motor = data["blocks"][0]
    motor["initial"] = dict(i=1)
    motor["parameters"].update(
        R=0, L=1, k=1, J=1, delaySteps=steps, timeConstant=tau)
    model = load_model(tmp_path, data)
    for result in (solve(model, SimulationSettings(**data["settings"])), runner.run(tmp_path / "project")):
        y = result.variables
        elapsed = np.maximum(0, result.time - .01 * steps)
        # Support speed = -torque/d. Rotor speed integrates torque/J.
        assert_allclose(y["RDamp1_w"], np.expm1(-elapsed / tau)
                        if tau else [0, -1, -1])
        shaft = y["Motor1_w"] + y["RDamp1_w"]
        assert_allclose(shaft, elapsed + tau * y["RDamp1_w"], atol=1e-11)


def test_motor_lag_with_direct_multibody_interface(tmp_path, monkeypatch):
    data = circuit("RInterface1", "Motor1", "Body1", "GND1", wires=[
        ("Motor1.p", "GND1.p"), ("Motor1.n", "GND1.p"),
        ("Motor1.flange", "RInterface1.p"), ("Motor1.support", "RInterface1.n"),
        ("RInterface1.frame_b", "Body1.frame_a"),
    ])
    data["settings"].update(time_step=.005, end_time=.05, gravity=0)
    motor, body = data["blocks"][1:3]
    motor["initial"] = dict(i=2)
    motor["parameters"].update(R=0, L=1, k=1, J=1, timeConstant=.02)
    body["parameters"].update(I_33=1, r_CM_x=0, r_CM_y=0)
    model = load_model(tmp_path, data)
    direct = solve(model, SimulationSettings(**data["settings"]))
    monkeypatch.setenv("PYTHON_MODELICA_PARALLEL", "1")
    y = runner.run(tmp_path / "project").variables
    for key, values in direct.variables.items():
        assert_allclose(y[key], values, atol=1e-12)
    assert_allclose(y["Body1_wz"], y["Motor1_w"])
    assert_allclose(y["RInterface1_tau"], -y["Motor1_tau"])
    assert_allclose(y["RInterface1_tau"][:2], [0., 1 - np.exp(-.005 / .02)])


def test_direct_motor_on_same_shaft_prevents_independent_integration(tmp_path):
    # A second motor in the same circuit closes a live electromechanical loop.
    data = circuit("Motor1", "Motor2", "RRef1", "V1", "GND1", wires=[
        ("Motor1.p", "V1.p"), ("Motor1.n", "Motor2.p"),
        ("Motor2.n", "V1.n"), ("V1.n", "GND1.p"),
        ("Motor1.flange", "Motor2.flange"),
        ("Motor1.support", "RRef1.p"), ("Motor2.support", "RRef1.p"),
    ])
    data["blocks"][0]["parameters"]["delaySteps"] = 2
    data["settings"].update(time_step=.001, end_time=.01)
    model = load_model(tmp_path, data)
    simulator = runner._load_simulator(tmp_path / "project")
    assert not simulator.rate_groups
    y = runner.record(simulator).variables
    assert_allclose(y["Motor1_i"], y["Motor2_i"])
    assert_allclose(y["Motor1_w"], y["Motor2_w"])
    direct = solve(model, SimulationSettings(**data["settings"]))
    assert_allclose(y["Motor1_w"], direct.variables["Motor1_w"])
