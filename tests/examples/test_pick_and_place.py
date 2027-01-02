"""Exercise the arm servos, two independent contacts and a free payload."""

import shutil

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from src.python_modelica.app import _load_example
from src.python_modelica.blocks.electrical import physical_blocks
from src.python_modelica.simulations import runner
from tests import ROOT


def test_saved_controller_matches_the_bundled_controller(tmp_path):
    ProjectStore(tmp_path).create("", "arm", _load_example("pick_and_place"))
    original = ROOT / "src/python_modelica/examples/pick_and_place/controller.py"
    saved = tmp_path / "arm/controller.py"
    assert saved.read_bytes() == original.read_bytes()


def test_arm_grips_transfers_and_releases_workpiece(tmp_path):
    diagram = _load_example("pick_and_place")
    if not shutil.which("cmake"):
        diagram["settings"]["simulation_mode"] = "numba"
    ProjectStore(tmp_path).create("", "arm", diagram)
    folder = tmp_path / "arm"
    parts = list(physical_blocks(diagram))
    meshes = {b["mesh"] for b in parts if "mesh" in b}
    assert len(meshes) == 10
    assert all((folder / mesh).is_file() for mesh in meshes)
    fingers = {b["name"]: b["parameters"]
               for b in parts if b["type"] == "FlexibleBeam"}
    assert set(fingers) == {"Gripper.Left.Finger", "Gripper.Right.Finger"}

    result = runner.run(folder)
    t, y = result.time, result.variables
    assert_allclose(t[-1], 5.2)
    assert all(np.isfinite(values).all() for values in y.values())
    assert_allclose(y["Arm.Joint1.Axis_phi"],
                    y["controller_log:TargetQ1"], atol=.01)
    assert_allclose(y["controller_log:ToolZ"],
                    y["controller_log:TargetZ"], atol=.005)
    for index in range(1, 8):
        joint = f"Arm.Joint{index}."
        assert np.max(np.abs(y[joint + "Drive_tau0"])
                      ) <= (87 if index <= 4 else 12)
        assert np.max(np.abs(y[joint + "Axis_w"])
                      ) <= (2.175 if index <= 4 else 2.61)

    # The bench carries the weight before pickup and after release.
    resting = (t < .75) | (t > 4.6)
    carrying = (t > 1.9) & (t < 3.1)
    support = y["Support_fn"]
    assert_allclose(support[resting], .15 *
                    diagram["settings"]["gravity"], atol=.02)
    assert_allclose(support[carrying], 0.)
    assert np.max(support) < 8
    landed = np.flatnonzero((t > 3.1) & (support > .6))[0]
    # Unloading the bent fingers should not pick the box back up.
    assert np.max(y["Workpiece_z"][landed:]) < .0001
    for side, direction in (("Left", -1), ("Right", 1)):
        jaw = f"Gripper.{side}."
        force = y[jaw + "Contact_fn"]
        assert_allclose(force[resting], 0.)
        # The position servo opposes the force command as the flexible fingers bend.
        assert_allclose(force[carrying], 3.8, atol=.3)
        assert_allclose(y[jaw + "Axis_s"][resting], .037, atol=.0001)
        assert_allclose(y[jaw + "Axis_s"][carrying], .0194, atol=.0005)
        assert np.max(np.abs(y[jaw + "Axis_v"])) < .2

        # Each plate bends away from the box under load and straightens on release.
        beam = jaw + "Finger"
        p = fingers[beam]
        assert p["displayWidth"] > p["displayThickness"] > 0
        assert p["EI1"] < p["EI2"] and not p["tensionOnly"]
        tip = y[f"{beam}.node{p['elements']}_y"]
        deflection = direction * (tip - y[beam + ".node0_y"])
        assert_allclose(deflection[carrying], .0031, atol=.0005)
        assert_allclose(deflection[t > 5.1], 0., atol=.0001)

    # Compare the box with the pads, independently of the controller and arm motion.
    # The frame origins move slightly as the pads and box tilt.
    pad_z = (y["Gripper.Left.Pad_z"] + y["Gripper.Right.Pad_z"]) / 2
    assert np.ptp((y["Workpiece_z"] - pad_z)[carrying]) < .0002
    assert np.min(y["Workpiece_z"][carrying]) > .16
    assert_allclose(y["Workpiece_z"][resting], 0., atol=.0001)
    assert_allclose(y["Workpiece_x"][resting] + .029, .47, atol=.002)
    assert_allclose(y["Workpiece_y"][[0, -1]] + .023, [-.215, .215], atol=.002)
    assert np.min(y["Workpiece_qw"]) > .999
    assert np.max(np.abs(y["Workpiece_vz"][t > 4.6])) < .001
    assert y["Gripper.Hand_z"][-1] > .29
