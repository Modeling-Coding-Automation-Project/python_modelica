"""Thrust and drag use the actual speed at the rotating end of a driven joint."""

import numpy as np
import pytest
from numpy.testing import assert_allclose

from src.python_modelica.blocks.electrical import validate_diagram
from tests.simulations.test_multibody_interfaces import simulate
from tests.support.circuits import circuit


def drive(speed):
    data = circuit("PropellerForce1", "Omega1", "Body1", wires=[
        ("PropellerForce1.p", "Omega1.p"), ("PropellerForce1.n", "Omega1.n"),
        ("PropellerForce1.frame_b", "Body1.frame_a"),
    ])
    data["settings"].update(gravity=0, time_step=.001, end_time=.04)
    prop, source, blade = data["blocks"]
    prop["parameters"].update(CT=.15, CQ=.012, rho=1.2)
    source["parameters"]["w0"] = speed
    blade["parameters"].update(shape=1, lengthX=.25, lengthY=.25, lengthZ=.02,
                               r_CM_x=0, r_CM_y=0, r_CM_z=0, I_33=.001)
    return data


@pytest.mark.parametrize("sign", [1, -1])
def test_drag_opposes_rotation_and_loads_the_shaft(tmp_path, sign):
    data = drive(sign * 2 * np.pi * 50)
    _, y = simulate(tmp_path, data)
    thrust = .15 * 1.2 * 50**2 * .25**4
    drag = .012 * 1.2 * 50**2 * .25**5
    assert_allclose(y["PropellerForce1_D"], .25)
    assert_allclose(y["PropellerForce1_T"], thrust)
    assert_allclose(y["PropellerForce1_Q"], drag)
    assert_allclose(y["PropellerForce1_tau"], sign * drag)
    assert_allclose(y["Omega1_tau"], -sign * drag)
    assert_allclose(y["Body1_wz"], sign * 2 * np.pi * 50)


def test_thrust_follows_tilted_frame_and_acts_at_translated_hub(tmp_path):
    data = drive(2 * np.pi * 50)
    # Rotate local Z to world X, leave Y unchanged. A thrust at local
    # +Y must also accelerate the assembly about its local X axis.
    frame, mount = circuit("Body2", "FixedTranslation1")["blocks"]
    frame["parameters"].update(m=2, r_CM_x=0, r_CM_y=0, r_CM_z=0)
    frame["initial"] = {"qw": 1, "qy": 1}
    mount["parameters"]["offset_y"] = .1
    data["blocks"].extend([frame, mount])
    data["connections"].extend([
        {"id": "base", "from": {"block": "Body2", "pin": "frame_a"},
         "to": {"block": "FixedTranslation1", "pin": "frame_a"}},
        {"id": "hub", "from": {"block": "FixedTranslation1", "pin": "frame_b"},
         "to": {"block": "PropellerForce1", "pin": "frame_a"}},
    ])
    data["blocks"][0]["parameters"]["CQ"] = 0
    data["settings"].update(solver="euler", end_time=.001)
    t, y = simulate(tmp_path, data)
    assert_allclose(y["Body1_y"][0] - y["Body2_y"][0], .1)
    # Linear momentum of the two connected centres of mass.
    for axis in "xyz":
        momentum = 2 * y["Body2_v" + axis] + y["Body1_v" + axis]
        expected = y["PropellerForce1_T"] * t if axis == "x" else 0.
        assert_allclose(momentum, expected, atol=1e-14)
    assert y["Body2_wz"][-1] < 0


@pytest.mark.parametrize("method", ["rk4", "rk45"])
def test_delayed_shaft_uses_filtered_speed_for_both_loads(tmp_path, method):
    data = drive(2 * np.pi * 30)
    data["settings"].update(solver=method)
    if method == "rk45":
        data["settings"]["output_interval"] = .0007
    data["blocks"][0]["parameters"].update(delaySteps=3, timeConstant=.01)
    t, y = simulate(tmp_path, data)
    n = -30 * np.expm1(-np.maximum(t - .003, 0) / .01)
    assert_allclose(y["Body1_wz"], 2 * np.pi * n, atol=1e-12)
    assert_allclose(y["PropellerForce1_T"], .15 *
                    1.2 * n**2 * .25**4, atol=1e-14)
    assert_allclose(y["PropellerForce1_Q"], .012 *
                    1.2 * n**2 * .25**5, atol=1e-14)


def test_delayed_torque_accelerates_a_loaded_rotor(tmp_path):
    data = drive(0)
    data["blocks"][1].update(type="TorqueSource", parameters={"tau0": .1})
    data["blocks"][0]["parameters"].update(delaySteps=2, timeConstant=.005)
    t, y = simulate(tmp_path, data)
    elapsed = np.maximum(t - .002, 0)
    unloaded = .1 / .001 * (elapsed + .005 * np.expm1(-elapsed / .005))
    speed = y["PropellerForce1_w"]
    assert_allclose(speed[:3], 0.)
    assert 0 < speed[-1] < unloaded[-1]
    assert_allclose(y["Body1_wz"], speed)
    assert_allclose(y["PropellerForce1_T"], .15 * 1.2 *
                    (speed / (2 * np.pi))**2 * .25**4)


@pytest.mark.parametrize("powered", [False, True])
def test_missing_blade_does_not_load_the_drive(tmp_path, powered):
    data = drive(20) if powered else circuit("PropellerForce1")
    if powered:
        data["blocks"].pop()
        data["connections"].pop()
    data["settings"].update(end_time=.003)
    _, y = simulate(tmp_path, data)
    for signal in ("T", "Q", "D", "tau"):
        assert_allclose(y[f"PropellerForce1_{signal}"], 0.)
    assert_allclose(y["PropellerForce1_w"], 20 if powered else 0.)


@pytest.mark.parametrize("key, value", [("rho", -1), ("CQ", -1), ("timeConstant", -.1),
                                        ("delaySteps", 1.5), ("nz", 0),
                                        ("offset_x", 0), ("offset_y", 0), ("offset_z", 0)])
def test_invalid_propeller_settings(key, value):
    data = drive(1)
    data["blocks"][0]["parameters"][key] = value
    with pytest.raises(ValueError):
        validate_diagram(data)
