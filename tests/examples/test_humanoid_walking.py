"""Exercise the floating-base robot, its floor contacts and joint drives."""

import shutil

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from src.python_modelica.app import _load_example
from src.python_modelica.blocks.electrical import physical_blocks
from src.python_modelica.simulations import runner


def test_humanoid_walks_six_steps_and_stops(tmp_path):
    diagram = _load_example("humanoid_walking")
    blocks = list(physical_blocks(diagram))
    bodies = [b for b in blocks if b["type"] == "Body" and "mesh" in b]
    assert len({b["mesh"] for b in bodies}) == 33
    assert sum(b["type"] == "DCMotor" for b in blocks) == 18
    contacts = {b["name"] for b in blocks if b["type"] == "ContactForce"}
    assert len(contacts) == 20
    # The only fixed frame belongs to the floor.
    assert [b["name"] for b in blocks if b["type"] == "Fixed"] == ["Base"]
    if not shutil.which("cmake"):
        diagram["settings"]["simulation_mode"] = "numba"
    ProjectStore(tmp_path).create("", "walk", diagram)
    result = runner.run(tmp_path / "walk")
    t, y = result.time, result.variables
    assert_allclose(t[-1], 6.0)
    assert all(np.isfinite(values).all() for values in y.values())
    assert_allclose(y["Pelvis_x"][-1], 1., atol=.03)
    assert_allclose(y["Pelvis_y"], 0., atol=.06)
    assert_allclose(y["Pelvis_z"], .756, atol=.015)
    assert np.min(y["Pelvis_qw"]) > .995
    assert abs(y["Pelvis_vx"][-1]) < .04

    # The head, pelvis and limbs stay clear of the floor throughout the walk.
    soles = {side + "Leg." + pad + "Contact" for side in ("Left", "Right") for pad in ("Heel", "Toe")}
    for contact in contacts - soles:
        assert_allclose(y[contact + "_fn"], 0.)

    # Halfway through each swing the other foot should carry the robot.
    midpoints = np.searchsorted(t, .81 + .56*np.arange(6))
    loads = []
    for i, side in enumerate(("Left", "Right")):
        leg = side + "Leg."
        swing, stance = midpoints[i::2], midpoints[1-i::2]
        load = y[leg + "HeelContact_fn"] + y[leg + "ToeContact_fn"]
        loads.append(load)
        assert_allclose(y["controller_log:" + side + "Load"], load)
        assert_allclose(load[swing], 0.)
        assert np.all(load[stance] > 150)
        assert 70 < load[-1] < 140
        for pad in ("Heel", "Toe"):
            assert np.all(y[leg + pad + "_z"][swing] > .035)
            assert np.min(y[leg + pad + "Contact_gap"]) > -.006
        assert_allclose(y[leg + "AnkleRollLink_x"][-1], 1., atol=.03)
        assert np.ptp(y[side + "Arm.ShoulderPitch.Axis_phi"]) > .5

        # The electrical drive turns the knee and loads the real linear spring.
        knee = leg + "Knee."
        assert np.ptp(y[knee + "Motor_i"]) > 5
        assert np.max(np.abs(y[knee + "Drive_V"])) <= 60
        angle = y[knee + "Axis_phi"]
        assert np.ptp(angle) > .45
        assert_allclose(y[knee + "Motor_phi"], angle, atol=1e-8)
        assert_allclose(y[knee + "Rack_sR"], .02*angle)
        assert_allclose(y[knee + "Spring_f"], 7500*.02*angle)

    assert_allclose(np.mean(sum(loads)), 21*diagram["settings"]["gravity"], rtol=.01)
