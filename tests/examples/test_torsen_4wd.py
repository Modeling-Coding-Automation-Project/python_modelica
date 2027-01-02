"""Torque bias from a planetary center differential on two low-grip strips."""

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from src.python_modelica.app import _load_example
from src.python_modelica.simulations.runner import run


def test_torsen_4wd_bias_and_wheel_slip(tmp_path):
    diagram = _load_example("torsen_4wd")
    store = ProjectStore(tmp_path)
    store.create("", "torsen", diagram)
    result = run(tmp_path / "torsen")
    v = result.variables
    assert_allclose(result.time[[0, -1]], [0, 2])
    assert all(np.isfinite(signal).all() for signal in v.values())

    # Carrier input, sun to the front axle and ring to the rear axle.
    drive, front, rear = v["Center_tauC"], v["Front_tauD"], v["Rear_tauD"]
    carrier, sun, ring = v["Center_wC"], v["Center_wS"], v["Center_wR"]
    assert_allclose(carrier, .4 * sun + .6 * ring)
    assert_allclose(front + rear, drive)
    assert_allclose(v["Center_lossPower"], 0)
    assert_allclose(-v["Center_tauS"], .4 * drive)
    assert_allclose(-v["Center_tauR"], .6 * drive)

    # The sun drives a 1:1 helical stage. Its thrust acts on the clutch
    # at the same instant, including while the input torque is ramping.
    thrust = v["Helical_thrust"]
    assert_allclose(v["Helical_wF"], sun)
    assert_allclose(thrust, -v["Center_tauS"] / .04 * .5)
    assert_allclose(v["Helical_sP"], v["Friction_sP"])
    assert_allclose(v["Helical_vP"], v["Friction_vP"])
    assert_allclose(v["Friction_fP"], -v["Helical_fP"])
    assert_allclose(v["Friction_normalForce"], thrust)
    kinetic = 4 * .15 * .05 * thrust
    static = 4 * .18 * .05 * thrust

    # The clutch transfers torque between the outputs and dissipates power only in slip.
    bias, slip, loss = v["Friction_clutchTorque"], v["Friction_slip"], v["Friction_lossPower"]
    assert_allclose(slip, sun - ring, atol=1e-10)
    assert_allclose(front, .4 * drive - bias)
    assert_allclose(rear, .6 * drive + bias)
    assert_allclose(drive * carrier - front * sun -
                    rear * ring, loss, atol=1e-8)
    assert_allclose(loss, bias * slip, atol=1e-10)
    sliding = slip != 0
    assert_allclose(bias[sliding], np.sign(slip[sliding]) * kinetic[sliding])
    # At strip edges the stationary contact can carry more than the sliding torque.
    assert np.any(~sliding & (abs(bias) > kinetic))
    assert np.all(abs(bias) <= static + 1e-9)

    # All four tire forces accelerate the same mass. Each axle has an open
    # differential with a final drive ratio of four.
    wheels = ("FrontLeft", "FrontRight", "RearLeft", "RearRight")
    force = sum(v[wheel + "_fx"] for wheel in wheels)
    assert_allclose(force - v["Drag_f"], v["Vehicle_f"], atol=1e-8)
    for wheel in wheels:
        assert_allclose(v[wheel + "_vH"], v["Vehicle_v"])
        assert_allclose(v[wheel + "_tauA"], 2 *
                        (front if wheel.startswith("Front") else rear))

    # The same physical strip reaches the rear wheels 2.8 m later. Check
    # both directions of bias at two input torques, away from the edges.
    s = v["Vehicle_s"]
    assert s[-1] > 20
    for center, torque in [(4, 240), (15, 360)]:
        for offset, front_d, rear_d, share in [(0, .25, 1, .25), (2.8, 1, .25, .55), (4.2, 1, 1, .4)]:
            region = abs(s - center - offset) < .2
            assert region.any()
            assert_allclose(drive[region], torque)
            assert_allclose(v["FrontLeft_D"][region], front_d)
            assert_allclose(v["RearLeft_D"][region], rear_d)
            assert_allclose(front[region] / torque, share, atol=.001)

    # Straight teeth produce no clamping force, with identical controller code.
    helical = next(b for b in diagram["blocks"] if b["type"] == "HelicalGear")
    helical["parameters"]["helixAngle"] = 0
    store.create("", "open", diagram)
    baseline = run(tmp_path / "open").variables
    assert_allclose(baseline["Friction_normalForce"], 0)
    assert_allclose(baseline["Friction_clutchTorque"], 0)
    assert_allclose(baseline["Front_tauD"], .4 * baseline["Center_tauC"])
    for wheel in wheels:
        assert v[wheel + "_slip"].max() < .065
        assert baseline[wheel + "_slip"].max() > .15
