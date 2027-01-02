"""Clutch slip, synchronization, breakaway and lock-up with two moving shafts."""

import numpy as np
from numpy.testing import assert_allclose, assert_array_equal
import pytest

from src.python_modelica.simulations.runner import run
from tests.simulations.test_mechanics import simulate
from tests.support.circuits import circuit
from tests.support.models import load_model


def shafts(load=0, base=0, follower=0, **settings):
    data = circuit("Clutch1", "J1", "J2", "Torque1", "RRef1", wires=[
        ("Clutch1.p", "J1.p"), ("Clutch1.n", "J2.p"),
        ("J1.n", "Torque1.p"), ("Torque1.n", "RRef1.p"),
    ])
    clutch, b, f, torque, _ = data["blocks"]
    clutch["parameters"].update(settings)
    b["initial"] = {"w": base}
    f.update(parameters={"J": 3}, initial={"w": follower})
    torque["parameters"]["tau0"] = load
    data["settings"].update(time_step=.013, end_time=.52)
    return data


@pytest.mark.parametrize("solver,sign", [("rk4", 1), ("euler", -1), ("rk45", -1), ("radau", 1)])
def test_slip_stops_between_samples_conserving_angular_momentum(tmp_path, solver, sign):
    data = shafts(base=4 * sign)
    data["settings"].update(solver=solver, output_interval=.013)
    t, x = simulate(tmp_path, data)
    # Synchronized at t = 4 / (10 * (1 + 1/3)) = .3 s.
    slip = sign * np.maximum(4 - (40 / 3) * t, 0)
    assert_allclose(x["J1_w"] + 3 * x["J2_w"], 4 * sign, atol=1e-11)
    assert_allclose(x["Clutch1_S"], -slip, atol=1e-11)
    assert_allclose(x["Clutch1_w"], slip, atol=1e-11)
    assert_array_equal(x["Clutch1_M"], -np.sign(slip))
    assert_allclose(x["Clutch1_tau"], sign * np.where(t < .3, 10, 0))
    assert_allclose(x["Clutch1_lossPower"], 10 * np.abs(slip), atol=1e-11)
    held = t > .3
    assert_array_equal(x["J1_w"][held], x["J2_w"][held])
    assert_allclose(x["Clutch1_phi"][held], x["Clutch1_phi"]
                    [-1], atol=1e-12, rtol=0)
    if solver != "euler":
        assert_allclose(x["Clutch1_phi"][-1], sign * .6)


@pytest.mark.parametrize("load,expected", [(20, 15), (21, 10), (-16, -12), (-17, -10)])
def test_limits_apply_to_follower_to_base_torque(tmp_path, load, expected):
    # The locked reaction at B is 3/4 of the external torque. The static
    # bounds include the endpoints, independently in each direction.
    t, x = simulate(tmp_path, shafts(load, 7, 7, tP=12, tM=-15))
    assert_allclose(x["Clutch1_tau"], expected)
    assert_allclose(x["J1_w"], 7 + (load - expected) * t)
    assert_allclose(x["J2_w"], 7 + expected * t / 3)
    if abs(expected) > 10:
        assert_array_equal(x["Clutch1_S"], 0)
        assert_array_equal(x["Clutch1_lossPower"], 0)


@pytest.mark.parametrize("kinetic,load,locks", [(10, 0, True), (0, 0, False), (10, 24, False)])
def test_capture_inside_tolerance_requires_engagement_and_available_static_torque(tmp_path, kinetic, load, locks):
    t, x = simulate(tmp_path, shafts(load, 3.01, 3, wTol=.02, tK=kinetic))
    assert_allclose(x["J1_w"] + 3 * x["J2_w"], 12.01 + load * t)
    if locks:
        assert_allclose(x["J1_w"], 3.0025)
        assert_array_equal(x["Clutch1_S"], 0)
    else:
        assert np.all(x["Clutch1_S"] < 0)


@pytest.mark.parametrize("load", [100, -100])
def test_one_way_constraint_prevents_only_negative_slip_even_with_open_plates(tmp_path, load):
    t, x = simulate(tmp_path, shafts(
        load, 4, 0, tK=0, tM=0, tP=0, unidirectional=1))
    # The initial forbidden slip is captured at the momentum-weighted speed.
    assert_allclose(x["J1_w"], 1 + t * (load / 4 if load > 0 else load))
    assert_allclose(x["Clutch1_tau"], 75 if load > 0 else 0)
    assert np.all(x["Clutch1_S"] >= 0)
    assert_array_equal(x["Clutch1_lossPower"], 0)


def test_controller_engages_then_releases_a_loaded_clutch(tmp_path):
    data = shafts(load=4)
    data["blocks"][1]["parameters"]["J"] = 3
    data["blocks"][0]["controller"] = {"write": ["tK", "tP", "tM"]}
    data["controller_code"] = """
Clutch1_tK = 10 if .1 <= time < .3 else 0
Clutch1_tP = 1.5 * Clutch1_tK
Clutch1_tM = -Clutch1_tP
"""
    data["settings"].update(time_step=.01, end_time=.4)
    load_model(tmp_path, data)
    result = run(tmp_path / "project")
    t, x = result.time, result.variables
    # After engagement the initial slip closes in 4*.1/(2*10-4) = .025 s.
    assert_allclose(x["Clutch1_tau"], np.select(
        [t < .1, t < .125, t < .3], [0, 10, 2], default=0))
    assert_array_equal(x["Clutch1_S"][(.125 < t) & (t <= .3)], 0)
    assert_allclose(x["Clutch1_S"][-1], -4 * .1 / 3)
    assert_allclose(3 * (x["J1_w"] + x["J2_w"]), 4 * t)


def test_parallel_clutch_locks_up_converter_and_carries_the_load(tmp_path):
    data = circuit("Clutch1", "Converter1", "J1", "J2", "Torque1", "RRef1", wires=[
        ("Clutch1.p", "J1.p"), ("Clutch1.n", "J2.p"),
        ("Converter1.p", "J1.p"), ("Converter1.n", "J2.p"),
        ("Torque1.p", "J1.n"), ("Torque1.n", "RRef1.p"),
    ])
    data["blocks"][2]["initial"] = {"w": 15}
    data["blocks"][4]["parameters"]["tau0"] = 4
    data["settings"].update(time_step=.01, end_time=1.2)
    _, x = simulate(tmp_path, data)
    assert x["Converter1_tau"][0] > 0
    assert x["Converter1_lossPower"][0] > 0
    for key in ("Clutch1_S", "Clutch1_lossPower", "Converter1_tau", "Converter1_tauT", "Converter1_lossPower"):
        assert_array_equal(x[key][-10:], 0)
    assert_allclose(x["Clutch1_tau"][-10:], 2)


@pytest.mark.parametrize("load", [4, 24])
def test_initial_lock_synchronizes_once_then_applies_the_static_limits(tmp_path, load):
    t, x = simulate(tmp_path, shafts(load, 4, 0, initialLocked=1))
    # A start in lock conserves angular momentum even outside wTol.
    assert_allclose(x["J1_w"] + 3 * x["J2_w"], 4 + load * t)
    torque = 3 if load == 4 else 10
    assert_allclose(x["J1_w"], 1 + (load - torque) * t)
    assert_allclose(x["J2_w"], 1 + torque * t / 3)
    assert_allclose(x["Clutch1_tau"], torque)


def test_rotating_motor_support_does_not_trigger_spurious_unlocks(tmp_path):
    data = circuit("Motor1", "J1", "J2", "Clutch1", "Converter1", "V1", "GND1", wires=[
        ("Motor1.p", "V1.p"), ("Motor1.n", "GND1.p"), ("V1.n", "GND1.p"),
        ("Motor1.support", "J2.p"), ("Motor1.flange",
                                     "Clutch1.p"), ("Clutch1.n", "J1.p"),
        ("Motor1.flange", "Converter1.p"), ("Converter1.n", "J1.p"),
    ])
    data["blocks"][0].update(parameters=dict(
        k=.5, R=1, L=.02, J=.1), initial=dict(i=1, w=3))
    data["blocks"][1]["parameters"]["J"] = .3
    data["blocks"][2]["parameters"]["J"] = .2
    data["settings"].update(time_step=.001, end_time=.2)
    t, x = simulate(tmp_path, data)
    held = t >= .04
    # Motor1.w is relative to its rotating support, J1.w is absolute.
    assert_allclose(x["Motor1_w"][held] + x["J2_w"]
                    [held], x["J1_w"][held], atol=1e-13)
    assert_array_equal(x["Clutch1_M"][held], 0)
    assert_array_equal(x["Clutch1_S"][held], 0)
    assert_array_equal(x["Clutch1_lossPower"][held], 0)
    assert_allclose(x["Clutch1_tau"][held], .75 * .5 * x["Motor1_i"][held])


def test_stepper_remains_locked_when_relative_acceleration_is_within_roundoff(tmp_path):
    data = circuit("Stepper1", "J1", "Clutch1", "Converter1", "J2", wires=[
        ("Stepper1.R", "Clutch1.p"), ("Stepper1.R",
                                      "Converter1.p"), ("Stepper1.C", "J2.p"),
        ("J1.p", "Clutch1.n"), ("J1.p", "Converter1.n"),
    ])
    data["blocks"][0]["initial"] = {"w": 10}
    data["blocks"][0]["parameters"]["J"] = .01
    data["settings"].update(time_step=.0001, end_time=.025)
    t, x = simulate(tmp_path, data)
    assert x["Clutch1_M"][0] == -1
    assert_array_equal(x["Clutch1_M"][t > .01], 0)
    assert_array_equal(x["Clutch1_lossPower"][t > .01], 0)
