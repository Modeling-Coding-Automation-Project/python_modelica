"""Static balance, breakaway and re-engagement of a hydraulic disc brake."""

import numpy as np
from numpy.testing import assert_allclose, assert_array_equal
import pytest

from src.python_modelica.simulations.runner import run
from tests.simulations.test_liquid_actuators import simulate
from tests.support.circuits import circuit
from tests.support.models import load_model


def rotor(load, *, speed=0, ratio=1, pressure=1e6):
    data = circuit("Brake1", "J1", "Torque1", "RRef1", "Psrc1", wires=[
        ("Brake1.A", "Psrc1.A"), ("Brake1.p", "J1.p"),
        ("J1.n", "Torque1.p"), ("Torque1.n", "RRef1.p"),
    ])
    brake, inertia, drive, _, source = data["blocks"]
    brake["parameters"]["staticFrictionRatio"] = ratio
    inertia["parameters"]["J"] = 3
    inertia["initial"] = {"w": speed, "phi": 1.2}
    drive["parameters"]["tau0"] = load
    source["parameters"]["pressure"] = pressure
    data["settings"].update(time_step=.01, end_time=.1)
    return data


@pytest.mark.parametrize("load", [-250, -215, 0, 215, 250])
def test_static_friction_takes_only_the_required_torque_up_to_the_limit(tmp_path, load):
    # At 1 MPa the kinetic torque is 200 N m and the static limit is 250 N m.
    _, x = simulate(tmp_path, rotor(load, ratio=1.25))
    assert_array_equal(x["Brake1_tau"], load)
    assert_array_equal(x["J1_tau"], 0)
    assert_array_equal(x["J1_w"], 0)
    assert_array_equal(x["J1_phi"], 1.2)


@pytest.mark.parametrize("load,pressure,torque", [(250, 1e6, 200), (-250, 1e6, -200), (50, 0, 0), (-50, -1e4, 0)])
def test_only_unbalanced_torque_accelerates_the_rotor(tmp_path, load, pressure, torque):
    t, x = simulate(tmp_path, rotor(load, pressure=pressure))
    assert_allclose(x["Brake1_tau"], torque)
    assert_allclose(x["J1_w"], t * (load - torque) / 3)


@pytest.mark.parametrize("solver", ["euler", "rk4", "rk45", "radau"])
def test_sliding_stops_between_ticks_and_reverses_static_reaction(tmp_path, solver):
    data = rotor(-100, speed=1.5)
    data["settings"].update(solver=solver, time_step=.02, end_time=.047)
    if solver in ("rk45", "radau"):
        data["settings"]["output_interval"] = .004
    t, x = simulate(tmp_path, data)
    # Initially acceleration is -100 rad/s². Stop inside the very first step.
    assert_allclose(x["J1_w"], np.maximum(1.5 - 100 * t, 0), atol=1e-12)
    assert_allclose(x["Brake1_tau"], np.where(t < .015, 200, -100))
    assert np.all(x["Brake1_tau"] * x["Brake1_w"] >= 0)
    stopped = t > .015
    assert_array_equal(x["J1_phi"][stopped], x["J1_phi"][-1])
    if solver != "euler":
        assert_allclose(x["J1_phi"][-1], 1.2 + .015 * 1.5 / 2)


def test_breakaway_and_relock_after_controller_reverses_the_load(tmp_path):
    data = rotor(0, ratio=1.25)
    data["blocks"][2]["controller"] = {"write": ["tau0"]}
    data["controller_code"] = "Torque1_tau0 = 240 if time < .02 else 300 if time < .05 else -80"
    load_model(tmp_path, data)
    result = run(tmp_path / "project")
    t, x = result.time, result.variables
    assert_array_equal(x["J1_w"][t <= .02], 0)
    assert_array_equal(x["Brake1_tau"][t < .02], 240)
    assert_allclose(x["Brake1_tau"][t == .02], 250)
    assert np.all(x["J1_w"][(t > .02) & (t <= .05)] > 0)
    assert np.all(x["J1_w"] >= 0)
    assert_array_equal(x["J1_w"][t >= .07], 0)
    assert_array_equal(x["Brake1_tau"][t >= .07], -80)


def test_floating_caliper_locks_relative_motion_and_conserves_angular_momentum(tmp_path):
    data = circuit("Brake1", "J1", "J2", "Psrc1", wires=[
        ("Brake1.A", "Psrc1.A"), ("Brake1.p", "J1.p"), ("Brake1.n", "J2.p"),
    ])
    _, a, b, source = data["blocks"]
    a["initial"] = {"w": -4}
    b["parameters"]["J"] = 3
    source["parameters"]["pressure"] = 1e6
    data["settings"].update(time_step=.01, end_time=.05)
    t, x = simulate(tmp_path, data)
    assert_allclose(x["J1_w"] + 3 * x["J2_w"], -4)
    assert_allclose(x["J1_w"][t >= .02], -1)
    assert_array_equal(x["Brake1_w"][t >= .02], 0)
    assert_array_equal(x["Brake1_tau"][t >= .02], 0)


def test_pressure_ramp_stops_a_disc_that_started_slipping_in_the_same_step(tmp_path):
    data = circuit("Brake1", "J1", "Qvol1", "Torque1", "RRef1", wires=[
        ("Brake1.A", "Qvol1.A"), ("Brake1.p", "J1.p"),
        ("J1.n", "Torque1.p"), ("Torque1.n", "RRef1.p"),
    ])
    data["blocks"][2]["parameters"]["flowRate"] = 4e-6
    data["blocks"][3]["parameters"]["tau0"] = 100
    data["settings"].update(solver="rk45", time_step=.01, end_time=.02, output_interval=.001,
                            isothermal_liquid=dict(fluid="Custom", bulk_modulus=1e9, air_fraction=0))
    t, x = simulate(tmp_path, data)
    # p = K Q t/V. The sliding torque rises at 40,000 N m/s.
    assert_allclose(x["J1_w"], np.maximum(0, 100 * t - 2e4 * t**2), atol=1e-12)
    assert_allclose(x["Brake1_tau"], np.where(t < .005, 4e4 * t, 100))


def test_parallel_brakes_share_static_load_in_proportion_to_clamping_force(tmp_path):
    data = circuit("Brake1", "Brake2", "J1", "Torque1", "RRef1", "Psrc1", "Psrc2", wires=[
        ("Brake1.A", "Psrc1.A"), ("Brake2.A", "Psrc2.A"), ("Brake1.p", "J1.p"),
        ("Brake2.n", "J1.n"), ("Brake2.p", "RRef1.p"), ("J1.n",
                                                        "Torque1.p"), ("Torque1.n", "RRef1.p"),
    ])
    data["blocks"][3]["parameters"]["tau0"] = 450
    data["blocks"][5]["parameters"]["pressure"] = 1e6
    data["blocks"][6]["parameters"]["pressure"] = 2e6
    data["settings"]["end_time"] = .01
    _, x = simulate(tmp_path, data)
    assert_array_equal(x["J1_w"], 0)
    assert_allclose(x["Brake1_tau"], 150)
    assert_allclose(x["Brake2_tau"], -300)
