"""Coupled axial shifting, cone synchronization and dog engagement."""

import math

import numpy as np
from numpy.testing import assert_allclose, assert_array_equal
import pytest

from src.python_modelica.simulations.runner import run
from tests.simulations.test_mechanics import simulate
from tests.support.circuits import circuit
from tests.support.models import load_model


def shifting(*, speed=1., rate=.05, load=0., **params):
    data = circuit("Sync1", "J1", "J2", "Vel1", "Ref1", "Torque1", "RRef1", wires=[
        ("Sync1.R", "J1.p"), ("Sync1.H", "J2.p"), ("Sync1.S", "Vel1.p"),
        ("Vel1.n", "Ref1.p"), ("J1.n", "Torque1.p"), ("Torque1.n", "RRef1.p"),
    ])
    data["blocks"][0]["parameters"].update(params)
    data["blocks"][1]["initial"] = {"w": speed}
    data["blocks"][3]["parameters"]["v0"] = rate
    data["blocks"][5]["parameters"]["tau0"] = load
    data["settings"].update(end_time=.31)
    return data


def test_disconnected_handle_leaves_shafts_independent(tmp_path):
    data = circuit("Sync1", "J1", "J2", wires=[
                   ("Sync1.R", "J1.p"), ("Sync1.H", "J2.p")])
    data["blocks"][1]["initial"] = {"w": 7}
    data["blocks"][2]["initial"] = {"w": -2}
    data["settings"]["end_time"] = .01
    _, x = simulate(tmp_path, data)
    assert_allclose(x["Sync1_slip"], 9)
    for signal in ("fS", "X1", "X2", "tauR", "tauH", "lossPower"):
        assert_allclose(x["Sync1_" + signal], 0)


@pytest.mark.parametrize("sign", [1, -1])
def test_cone_synchronizes_before_dog_takes_the_load(tmp_path, sign):
    data = shifting(speed=sign, load=2 * sign,
                    rate=sign * .05, reverse=int(sign < 0))
    t, x = simulate(tmp_path, data)
    assert_allclose(x["Sync1_sS"], sign * .05 * t)
    assert_allclose(x["Sync1_X1"], np.minimum(.015, .05 * t))
    assert_allclose(x["Sync1_X2"], np.minimum(.003, .05 * t))
    assert_allclose(x["Sync1_slip"], x["J1_w"] - x["J2_w"])
    assert_allclose(x["Sync1_tauR"], -x["Sync1_tauH"])
    assert_allclose(x["Sync1_tauR"], x["Sync1_coneTorque"] +
                    x["Sync1_dogTorque"])
    assert_allclose(x["J1_w"] + x["J2_w"], sign * (1 + 2 * t))
    assert_allclose(x["Sync1_tauR"][t < .06], 0)
    assert_allclose(x["Sync1_dogTorque"][t < .16], 0)
    assert_allclose(x["Sync1_coneTorque"][(t > .10) & (t < .115)], sign)
    assert_allclose(x["Sync1_coneTorque"][t > .12], 0)
    assert_allclose(x["Sync1_dogTorque"][t > .2], sign)
    assert_array_equal(x["Sync1_slip"][t > .2], 0.)
    assert np.min(x["Sync1_lossPower"]) >= 0


@pytest.mark.parametrize("mass", [True, False])
def test_shift_force_below_peak_holds_on_cone(tmp_path, mass):
    data = circuit("Sync1", "J1", "J2", "F1", "Ref1", *(["M1"] if mass else []), wires=[
        ("Sync1.R", "J1.p"), ("Sync1.H",
                              "J2.p"), ("Sync1.S", "F1.p"), ("F1.n", "Ref1.p"),
    ] + ([("M1.p", "F1.p")] if mass else []))
    data["blocks"][1]["initial"] = {"w": 1}
    data["blocks"][3]["parameters"]["F"] = 30
    data["settings"].update(time_step=.0005, end_time=.32)
    _, x = simulate(tmp_path, data)
    assert_allclose(x["Sync1_fS"][-1], 30)
    assert_allclose(x["Sync1_X1"][-1], .003 + .0015 * 30 / 500)
    assert_allclose(x["Sync1_X2"][-1], .003)
    assert_array_equal(x["Sync1_dogTorque"], 0)
    assert_allclose(x["Sync1_wH"][-1], .5)
    assert_allclose(x["Sync1_slip"][-1], 0)


@pytest.mark.parametrize("speed", [5, -5])
def test_slip_lookup_and_overload_at_full_stroke(tmp_path, speed):
    data = shifting(speed=speed, frictionModel=1, speedTable=[0, 10], frictionTable=[.3, .1],
                    peakForce=5, maxTorque=.2)
    t, x = simulate(tmp_path, data)
    i = np.argmin(abs(t - .09))  # At the peak detent force.
    mu = .3 - .02 * abs(x["Sync1_slip"][i])
    torque = mu * 5 * .0625 / math.sin(math.radians(12))
    assert_allclose(x["Sync1_coneTorque"][i], math.copysign(torque, speed))
    assert_allclose(x["Sync1_dogTorque"][t > .3], math.copysign(.2, speed))
    assert np.all(x["Sync1_slip"] * speed > 0)
    assert np.all(x["Sync1_lossPower"] >= 0)


def test_controller_retracts_shifter_and_releases_dog(tmp_path):
    data = shifting(load=2)
    data["blocks"][3]["controller"] = {"write": ["v0"]}
    data["blocks"][0]["controller"] = {
        "read": ["X1", "X2", "slip", "coneTorque", "dogTorque"]}
    data["controller_code"] = "Vel1_v0 = .05 if time < .3 else -.05 if time < .6 else 0"
    data["settings"].update(end_time=.7)
    load_model(tmp_path, data)
    result = run(tmp_path / "project")
    t, x = result.time, result.variables
    assert_allclose(x["Sync1_dogTorque"][(t > .2) & (t < .4)], 1.)
    assert_allclose(x["Sync1_tauR"][t > .55], 0)
    assert_allclose(x["Sync1_X1"][-1], 0, atol=1e-12)
    assert x["Sync1_slip"][-1] > .2


def test_backlash_allows_free_travel_then_transmits_torque(tmp_path):
    data = shifting(speed=0., rate=0., load=2., dogModel=1,
                    backlash=.02, dogStiffness=1000, dogDamping=5)
    data["blocks"][3]["initial"] = {"s": .015}
    t, x = simulate(tmp_path, data)
    # With J=1 and two N m applied, the angle reaches half the gap at 0.1 s.
    assert_allclose(x["Sync1_dogTorque"][t < .1], 0)
    assert_allclose(x["Sync1_wR"][t < .1], 2 * t[t < .1])
    assert x["Sync1_dogTorque"][(t > .10) & (t < .12)].max() > 1
    assert_allclose(x["Sync1_wR"] + x["Sync1_wH"], 2 * t)
    assert np.all(x["Sync1_lossPower"] >= 0)


def test_misaligned_teeth_block_the_shift(tmp_path):
    data = shifting(speed=0., dogModel=1)
    data["blocks"][1]["initial"]["phi"] = .2
    data["settings"]["end_time"] = .12
    _, x = simulate(tmp_path, data)
    assert_allclose(x["Sync1_X1"][-1], .005)
    assert x["Sync1_fS"][-1] > 1000
    assert_array_equal(x["Sync1_dogTorque"], 0)


@pytest.mark.parametrize("stroke", [.0045, .015])
def test_live_temperature_changes_cone_and_dog_limits(tmp_path, stroke):
    data = shifting(speed=10., rate=0., frictionModel=2, temperatureTable=[280, 320],
                    frictionTemperatureTable=[.3, .1], staticFrictionTable=[.35, .15], maxTorqueTable=[50, 10])
    data["blocks"][3]["initial"] = {"s": stroke}
    data["blocks"][0]["controller"] = {"write": ["temperature"]}
    data["controller_code"] = "Sync1_temperature = 280 if time < .01 else 300 if time < .02 else 320"
    data["settings"].update(end_time=.03)
    load_model(tmp_path, data)
    result = run(tmp_path / "project")
    t, x = result.time, result.variables
    temperature = np.where(t < .01, 280, np.where(t < .02, 300, 320))
    expected = (500 * .0625 / math.sin(math.radians(12)) * (.3 - .005 * (temperature - 280))
                if stroke == .0045 else 50 - (temperature - 280))
    assert_allclose(x["Sync1_tauR"], expected)
    assert_allclose(x["Sync1_lossPower"], expected * x["Sync1_slip"])


def test_motor_releases_self_locking_screw_through_engaged_dog(tmp_path):
    data = circuit("Sync1", "J1", "J2", "Vel1", "Ref1", "Torque1", "RRef1", "Screw1", "M1", "F1", wires=[
        ("Torque1.p", "J1.p"), ("Torque1.n",
                                "RRef1.p"), ("J1.p", "Sync1.R"), ("Sync1.H", "J2.p"),
        ("Sync1.S", "Vel1.p"), ("Vel1.n", "Ref1.p"), ("J2.n",
                                                      "Screw1.S"), ("Screw1.N", "M1.p"),
        ("F1.p", "M1.n"), ("F1.n", "Ref1.p"),
    ])
    data["blocks"][3].update(initial={"s": .015}, parameters={"v0": 0})
    data["blocks"][5]["controller"] = {"write": ["tau0"]}
    data["controller_code"] = "Torque1_tau0 = 1 if time < .01 else 2"
    data["blocks"][7]["parameters"].update(
        losses=1, leadAngle=math.atan(.05), halfAngle=0, friction=.08)
    data["blocks"][9]["parameters"]["F"] = 1000
    data["settings"]["end_time"] = .03
    load_model(tmp_path, data)
    result = run(tmp_path / "project")
    t, x = result.time, result.variables
    # The motor crosses the 1.43 N m holding limit. Both inertias now
    # accelerate together while the axial force assists the motion.
    travel = .015 / math.tau
    back = (1 - .08 / .05) / (1 + .08 * .05)
    accel = (2 + back * 1000 * travel) / (2 + back * travel**2)
    assert_allclose(x["Sync1_dogTorque"][t < .01], 1.)
    assert_allclose(x["Sync1_slip"], 0., atol=1e-14)
    assert_allclose(x["Screw1_wS"], accel *
                    np.maximum(0., t - .01), atol=1e-12)
