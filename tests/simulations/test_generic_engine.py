"""Engine shaft power, governor response and fuel consumption in both solvers."""

import math

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.simulations.runner import run
from tests.simulations.test_mechanics import simulate
from tests.support.circuits import circuit
from tests.support.models import load_model


def dynamometer(rpm, **parameters):
    data = circuit("Engine1", "Omega1", "RRef1", wires=[
        ("Engine1.F", "Omega1.p"), ("Omega1.n", "RRef1.p"),
    ])
    data["blocks"][0]["parameters"].update(parameters)
    data["blocks"][1]["parameters"]["w0"] = rpm * math.pi / 30
    data["settings"]["end_time"] = .05
    return data


def test_full_power_at_rated_speed_and_fuel_per_revolution(tmp_path):
    _, x = simulate(tmp_path, dynamometer(6858, fuelModel=1))
    assert_allclose(x["Engine1_P"], 230000)
    assert_allclose(x["Engine1_FC"], 25e-6 * 6858 / 60)
    torque = 230000 / (6858 * math.pi / 30)
    assert_allclose(x["Engine1_tauB"], torque)
    assert_allclose(x["Engine1_tauF"], -torque)
    assert_allclose(x["Omega1_tau"], torque)
    assert_allclose(x["Engine1_wB"], 0)


def test_floating_engine_case_conserves_angular_momentum(tmp_path):
    data = circuit("Engine1", "J1", "J2", wires=[
                   ("Engine1.B", "J1.p"), ("Engine1.F", "J2.p")])
    engine, case, crank = data["blocks"]
    engine["parameters"].update(inputMode=1, torqueCommand=30)
    case.update(parameters={"J": 2}, initial={"w": 20})
    crank["initial"] = {"w": 100}
    data["settings"]["end_time"] = .1
    t, x = simulate(tmp_path, data)
    assert_allclose(x["J1_w"], 20 - 15 * t)
    assert_allclose(x["J2_w"], 100 + 30 * t)
    assert_allclose(x["Engine1_w"], x["J2_w"] - x["J1_w"])
    assert_allclose(x["Engine1_P"], 30 * (80 + 45 * t))


def test_optional_crank_inertia_and_reflected_load(tmp_path):
    data = circuit("Engine1", "Gear1", "J1", wires=[
                   ("Engine1.F", "Gear1.B"), ("Gear1.F", "J1.p")])
    data["blocks"][0]["parameters"].update(
        inertiaEnabled=1, J=.5, inputMode=1, torqueCommand=60)
    data["settings"]["end_time"] = .05
    t, x = simulate(tmp_path, data)
    # A 2:1 reduction reflects the 1 kg m² load as .25 kg m².
    crank = 800 * math.pi / 30 + 60 / (.5 + .25) * t
    assert_allclose(x["Engine1_wF"], crank)
    assert_allclose(x["J1_w"], -crank / 2)
    assert_allclose(x["Engine1_tauB"], 60)
    assert_allclose(x["Engine1_tauF"], -20)
    assert_allclose(x["Gear1_tauB"], 20)
    assert_allclose(x["Engine1_P"], 60 * crank)


@pytest.mark.parametrize("initial_rpm", [0, 800, 7200])
def test_free_crank_stall_and_overspeed_cutoff(tmp_path, initial_rpm):
    data = circuit("Engine1")
    data["blocks"][0]["parameters"].update(
        inertiaEnabled=1, initialSpeed=initial_rpm, fuelModel=2)
    data["settings"]["end_time"] = .02
    _, x = simulate(tmp_path, data)
    assert_allclose(x["Engine1_tauF"], 0)
    if initial_rpm == 800:
        assert x["Engine1_w"][-1] > x["Engine1_w"][0]
        assert np.all(x["Engine1_FC"] > 0)
    else:
        assert_allclose(x["Engine1_w"], initial_rpm * math.pi / 30)
        assert_allclose(x["Engine1_trq"], 0)
        assert_allclose(x["Engine1_FC"], 0)


@pytest.mark.parametrize("option, rpm, throttle", [("lag", 2000, 1), ("idle", 800, 0), ("redline", 6000, 1)])
def test_throttle_and_speed_control_dynamics(tmp_path, option, rpm, throttle):
    settings = {"lag": {"timeConstant": .1}, "idle": {
        "idleTime": .1}, "redline": {"redlineTime": .1}}
    data = dynamometer(rpm, throttle=throttle, **
                       {option + "Enabled": 1}, **settings[option])
    t, x = simulate(tmp_path, data)
    decay = np.exp(-t / .1)
    expected = decay if option == "redline" else 1 - decay
    assert_allclose(x["Engine1_actualThrottle"], expected, atol=1e-9)
    assert_allclose(x["Engine1_trq"], expected *
                    x["Engine1_availableTorque"], atol=1e-7)


@pytest.mark.parametrize("model,fuel", [(1, 2), (2, 3), (1, 4)])
def test_tabulated_performance_and_fuel_units(tmp_path, model, fuel):
    rpm = 2000
    speed = rpm * math.pi / 30
    data = dynamometer(rpm, model=model, throttle=.5, fuelModel=fuel,
                       speedTable=[1000, 3000], torqueTable=[150, 250], powerTable=[100 * speed, 300 * speed],
                       fuelSpeedTable=[1000, 3000], fuelTorqueTable=[0, 200], pressureTable=[0, 2000],
                       displacement=400 * math.pi, fuelTable=[[1, 3], [3, 5]],
                       bsfcTable=[[200, 240], [260, 300]], pressureBsfcTable=[[180, 200], [220, 240]])
    _, x = simulate(tmp_path, data)
    assert_allclose(x["Engine1_trq"], 100)
    assert_allclose(x["Engine1_P"], 100 * speed)
    # With two revolutions per cycle the specified displacement gives exactly 1000 kPa.
    expected = .003 if fuel == 2 else (
        250 if fuel == 3 else 210) * 100 * speed / 3.6e9
    assert_allclose(x["Engine1_FC"], expected)


def test_controller_adjusts_torque_request_and_torque_loss(tmp_path):
    data = dynamometer(2000, inputMode=1, model=1, fuelModel=3)
    data["blocks"][0]["controller"] = {
        "write": ["torqueCommand", "torqueLoss"], "read": ["w", "P", "FC"]}
    data["controller_code"] = (
        "Engine1_torqueCommand = 100 if time < .02 else 400\n"
        "Engine1_torqueLoss = 0 if time < .03 else .25"
    )
    load_model(tmp_path, data)
    result = run(tmp_path / "project")
    t, x = result.time, result.variables
    expected = np.where(t < .02, 100, np.where(t < .03, 330, 247.5))
    assert_allclose(x["Engine1_trq"], expected)
    assert_allclose(x["Engine1_P"], expected * 2000 * math.pi / 30)
    assert np.all(x["Engine1_FC"] > 0)


@pytest.mark.parametrize("limit", [5000, 6500])
def test_controller_checks_governor_setpoints_together(tmp_path, limit):
    data = dynamometer(2000, idleEnabled=1, redlineEnabled=1, throttle=0)
    data["blocks"][0]["controller"] = {"write": ["idleSpeed", "redlineSpeed"]}
    data["controller_code"] = f"Engine1_idleSpeed = 5200\nEngine1_redlineSpeed = {limit}"
    load_model(tmp_path, data)
    if limit <= 5200:
        with pytest.raises(ValueError, match="Engine1"):
            run(tmp_path / "project")
    else:
        result = run(tmp_path / "project")
        assert_allclose(
            result.variables["Engine1_actualThrottle"], 1 - np.exp(-result.time), atol=1e-9)


def test_two_engines_and_lossy_gear_use_their_own_tables(tmp_path):
    data = circuit("Engine1", "Gear1", "Engine2", "Omega1", "RRef1", wires=[
        ("Engine1.F", "Gear1.B"), ("Engine2.F",
                                   "Gear1.B"), ("Gear1.F", "Omega1.p"), ("Omega1.n", "RRef1.p"),
    ])
    first, gear, second, load, _ = data["blocks"]
    first["parameters"].update(model=1, fuelModel=1)
    second["parameters"].update(model=2, fuelModel=3)
    gear["parameters"].update(losses=1, efficiency=.9)
    load["parameters"]["w0"] = -1000 * math.pi / 30
    data["settings"]["end_time"] = .01
    _, x = simulate(tmp_path, data)
    assert_allclose(x["Engine1_trq"], 330)
    assert_allclose(x["Engine2_P"], 70000)
    assert_allclose(x["Gear1_tauB"], x["Engine1_trq"] + x["Engine2_trq"])
    power = x["Engine1_P"] + x["Engine2_P"]
    assert_allclose(x["Gear1_lossPower"], .1 * power, rtol=1e-6)
    assert_allclose(x["Omega1_tau"] * x["Omega1_w"], .9 * power, rtol=1e-6)
