"""A slewing crane stops before its suspended ball knocks down a free wall."""

import shutil

import numpy as np
from numpy.testing import assert_allclose
from scipy.spatial.transform import Rotation

from src.python_modelica.app import _load_example
from src.python_modelica.projects import ProjectStore
from src.python_modelica.simulations import runner


def test_wrecking_ball_rebounds_and_slackens_rope(tmp_path):
    data = _load_example("flexible_beam")
    assert data["settings"]["simulation_mode"] == "cpp"
    if not shutil.which("cmake"):
        data["settings"]["simulation_mode"] = "numba"
    params = {b["name"]: b["parameters"] for b in data["blocks"]}
    ProjectStore(tmp_path).create("", "example", data)
    result = runner.run(tmp_path / "example")
    t, y = result.time, result.variables
    assert_allclose(t, np.arange(6001) * .001)

    # The hanging load starts under tension, without a visible axial bounce.
    length = y["Rope_arcLength"]
    assert np.ptp(length[t <= .2]) < .0001
    assert_allclose(length, params["Rope"]["length"], atol=.02)

    def position(name):
        return np.column_stack([y[f"{name}_{axis}"] for axis in "xyz"])

    def center(name):
        # Body frames are at the corner of the bounding box.
        rotation = Rotation.from_quat(np.column_stack(
            [y[f"{name}_q{axis}"] for axis in "xyzw"]))
        return position(name) + rotation.apply([params[name][f"r_CM_{axis}"] for axis in "xyz"])

    # The boom slews at fixed elevation, then holds still while the ball keeps moving.
    start = position("Rope.node0")
    assert_allclose(start[:, 2], start[0, 2])
    assert_allclose(y["Slew_phi"][0], -.7)
    assert_allclose(y["Slew_phi"][t >= 2], 0, atol=1e-6)
    assert_allclose(y["Slew_w"][t >= 2], 0, atol=1e-6)
    impact = np.flatnonzero(y["BallWall_fn"] > 0)
    assert impact.size and 2 < t[impact[0]] < 2.4
    vx = np.gradient(center("Ball")[:, 0], t)
    assert vx[impact[0]] > 2
    assert vx[impact[-1]] < -.5
    assert y["BallFloor_gap"].min() > 0

    # A bowed centerline is longer than the chord, even when the rope stretches.
    tip = position(f"Rope.node{params['Rope']['elements']}")
    slack = length - np.linalg.norm(tip - start, axis=1)
    assert slack[impact[0]] < .02
    assert slack[(t > t[impact[-1]]) & (t < t[impact[-1]] + .3)].max() > .07

    # Floor contact alone supports the upright wall and later its broad side.
    wall = params["Wall"]
    z = center("Wall")[:, 2]
    assert_allclose(z[:impact[0]], wall["lengthZ"] / 2, atol=.002)
    assert_allclose(z[t > 3.9], wall["lengthX"] / 2, atol=.002)
    assert_allclose(y["WallFloor_fn"][[0, -1]], wall["m"]
                    * data["settings"]["gravity"], rtol=.01)
