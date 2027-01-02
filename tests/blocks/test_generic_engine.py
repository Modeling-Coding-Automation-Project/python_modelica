"""Steady engine characteristics, governor derivatives and calibration maps."""

import math

import numpy as np
from numpy.testing import assert_allclose
import pytest
from scipy.interpolate import PchipInterpolator

from src.python_modelica.blocks import generic_engine as engine
from src.python_modelica.blocks.electrical import validate_parameters


RPM = math.pi / 30


def configuration(**changes):
    return {key: value for key, _, value, _ in engine.parameters()} | changes


def run(rpm, *, lag=0., idle=0., redline=1., **changes):
    p = configuration(**changes)
    engine.validate("Engine1", p)
    evaluate = engine.make_lookup([("Engine1", p)])
    return evaluate(0, rpm * RPM, p["throttle"], p["torqueCommand"], p["torqueLoss"],
                    p["idleSpeed"], p["redlineSpeed"], lag, idle, redline)


@pytest.mark.parametrize("changes", [
    dict(inputMode=2), dict(model=3), dict(
        engineType=.5), dict(fuelModel=5), dict(revolutions=3),
    dict(inertiaEnabled=-
         1), dict(interpolation=2), dict(fuelInterpolation=2), dict(throttle=1.01),
    dict(torqueLoss=-.01), dict(torqueCommand=-
                                1), dict(initialThrottle=1.1), dict(J=0), dict(initialSpeed=-1),
    dict(timeConstant=0), dict(displacement=0), dict(fuelPerRev=-1),
    dict(maxSpeed=500), dict(stallThreshold=500), dict(
        engineType=2, maxPower=100000),
    dict(idleEnabled=1, redlineEnabled=1, idleSpeed=5500),
    dict(speedTable=[0, 500, 500]), dict(speedTable=[0, 500], torqueTable=[200, 100], powerTable=[0, 500],
                                         model=1, interpolation=1),
    dict(torqueTable=[250] * 7), dict(powerTable=[-1]
                                      * 8), dict(fuelSpeedTable=[2000, 1000]),
    dict(pressureTable=[0, 1, 2, 3, 4, 5, 6, np.nan]), dict(
        fuelTable=[[1] * 8] * 5),
    dict(bsfcTable=[[1] * 7] * 6), dict(pressureBsfcTable=[[1]
                                                           * 8] * 5 + [[1] * 7 + [np.inf]]),
    dict(fuelTable=[[1] * 8] * 5 + [None]), dict(pressureTable=None),
])
def test_invalid_engine_parameters_report_name(changes):
    with pytest.raises(ValueError, match="Engine1"):
        validate_parameters("GenericEngine", "Engine1",
                            configuration(**changes))


@pytest.mark.parametrize("kind", [0, 1])
def test_peak_power_and_torque_of_fixed_polynomials(kind):
    _, torque, _, power, *_ = run(6858, engineType=kind)
    assert_allclose(power, 230000)
    assert_allclose(torque, power / (6858 * RPM))
    # At half the power-peak speed, spark ignition reaches peak torque.
    _, half, *_ = run(3429, engineType=kind)
    assert_allclose(
        half / torque, 1.25 if not kind else .6526 + .5 * 1.6948 - .25 * 1.3474)


def test_generic_polynomial_matches_both_independently_specified_peaks():
    # Choose a peak-torque speed of 1/2 the power-peak speed.
    settings = dict(engineType=2, torqueSpeed=3000, maxTorque=200,
                    maxPower=6000 * RPM * 160, powerSpeed=4000)
    assert_allclose(run(3000, **settings)[0], 200)
    assert_allclose(run(6000, **settings)[3], settings["maxPower"])
    for sign in (-1, 1):
        assert run(3000 + sign, **settings)[0] < 200
        assert run(6000 + sign, **settings)[3] < settings["maxPower"]


@pytest.mark.parametrize("rpm,factor", [
    (-1000, 0), (0, 0), (400, 0), (450, .5), (500,
                                              1), (7000, 1), (7050, .5), (7100, 0), (7600, 0),
])
def test_stall_and_overspeed_cutoff_including_fuel(rpm, factor):
    trq, available, _, power, flow, * \
        _ = run(rpm, model=1, torqueTable=[200] * 8, fuelModel=1)
    assert_allclose([trq, available, power, flow],
                    np.array([200, 200, 200 * rpm * RPM, 25e-6 * rpm / 60]) * factor, atol=1e-12)
    assert run(rpm, model=2)[0] >= 0


def test_throttle_and_torque_commands_are_limited_before_torque_loss():
    trq, available, actual, power, flow, * \
        _ = run(4300, model=1, throttle=.3, torqueLoss=.25)
    assert_allclose([trq, available, actual, power, flow],
                    [85.5, 380, .3, 85.5 * 4300 * RPM, 0])
    assert_allclose(run(4300, model=1, inputMode=1,
                    torqueCommand=190)[:3], [190, 380, .5])
    assert_allclose(run(4300, model=1, inputMode=1,
                    torqueCommand=500)[:3], [380, 380, 1])
    assert_allclose(run(0, model=2, inputMode=1,
                    torqueCommand=500)[:3], [0, 0, 0])


def test_governors_clamp_command_before_throttle_lag():
    settings = dict(lagEnabled=1, initialThrottle=.1,
                    idleEnabled=1, redlineEnabled=1)
    assert engine.state_initials(configuration(
        **settings)) == {"lagState": .1, "idleState": 0., "redlineState": 1.}
    assert engine.state_initials(configuration()) == {}
    trq, available, actual, _, _, lag, idle, redline = run(
        1000, **settings, throttle=.2, lag=.1, idle=.4, redline=.8)
    assert_allclose([actual, trq / available, lag, idle,
                    redline], [.1, .1, 1.5, .1, .2])
    assert_allclose(run(5000, **settings, throttle=.9, lag=.2,
                    idle=.1, redline=.6)[5:], [2, -.1, -.1])


@pytest.mark.parametrize("smooth", [0, 1])
def test_interpolate_power_before_conversion_to_torque(smooth):
    speed = [1000, 2500, 5000]
    power = [10000, 60000, 80000]
    expected = PchipInterpolator(speed, power)(3750) if smooth else 70000
    p = dict(model=2, interpolation=smooth, speedTable=speed,
             powerTable=power, torqueTable=[100, 200, 300])
    assert_allclose(run(3750, **p)[:2], [expected / (3750 * RPM)] * 2)
    assert_allclose(run(6000, **p)[3], 80000)


def test_fuel_flow_and_specific_consumption_have_different_units():
    settings = dict(inputMode=1, torqueCommand=40, fuelSpeedTable=[1000, 3000], fuelTorqueTable=[0, 100],
                    pressureTable=[0, 1000], fuelTable=[[.5, 1.5], [1, 3]], bsfcTable=[[350, 250], [450, 250]],
                    pressureBsfcTable=[[400, 300], [300, 200]])
    # Halfway along speed, 40 percent along load.
    assert_allclose(run(2000, **settings, fuelModel=2)[4], 1.35e-3)
    p = 2000 * RPM * 40
    assert_allclose(run(2000, **settings, fuelModel=3)[4], 340 * p / 3.6e9)
    # BMEP is 2π * torque * revolutions per cycle / volume, here 500 kPa.
    volume = math.tau * 40 * 2 / 500000 * 1e6
    assert_allclose(run(2000, **settings, fuelModel=4,
                    displacement=volume)[4], 300 * p / 3.6e9)
    assert_allclose(run(2000, **settings, fuelModel=4,
                    displacement=volume, revolutions=1)[4], 325 * p / 3.6e9)


def test_smooth_fuel_map_matches_two_successive_shape_preserving_interpolations():
    speed = [1000, 2000, 3500, 5000, 6000]
    torque = [0, 80, 150, 320]
    flow = [[1, 2, 3, 6], [2, 4, 6, 9], [
        3, 5, 6, 7], [2, 3, 4, 7], [4, 4, 5, 10]]
    p = dict(fuelModel=2, fuelInterpolation=1, inputMode=1, fuelSpeedTable=speed, fuelTorqueTable=torque,
             fuelTable=flow, bsfcTable=[[300] * 4] * 5, pressureBsfcTable=[[300] * 8] * 5)
    for load in (15, 140, 200):
        curve = PchipInterpolator(
            speed, PchipInterpolator(torque, flow, axis=1)(load))
        for rpm in (800, 1200, 1800, 2700, 4200, 5500, 6500):
            result = run(rpm, **p, torqueCommand=load)
            assert_allclose(result[4], curve(np.clip(rpm, 1000, 6000)) * 1e-3)
