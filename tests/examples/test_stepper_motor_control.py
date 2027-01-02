"""Exercise the position and speed commands through the generated controller."""

import json

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica import ProjectStore
from src.python_modelica.simulations.runner import run
from tests import ROOT


@pytest.mark.parametrize("mode", ["position", "speed"])
def test_stepper_full_steps_and_hold(tmp_path, mode):
    data = json.loads(
        (ROOT / "src/python_modelica/examples/stepper_motor_control.json").read_bytes())
    if mode == "speed":
        data["controller_code"] = data["controller_code"].replace(
            'mode = "position"', 'mode = "speed"')
    ProjectStore(tmp_path).create("", "motor", data)
    result = run(tmp_path / "motor")
    t, y = result.time, result.variables
    a, b = y["PhaseA_V"], y["PhaseB_V"]
    assert_allclose(y["Stepper1_va"], a)
    assert_allclose(y["Stepper1_vb"], b)
    # Only one winding is excited at a time. Decode signed steps from the
    # actual drive voltages, independently of the simulated shaft position.
    assert_allclose(np.abs(a) + np.abs(b), 5)
    steps = np.unwrap(np.arctan2(b, a)) / (np.pi / 2)
    edges = np.flatnonzero(np.abs(np.diff(steps)) > 0.5)
    if mode == "position":
        forward = 0.025 + np.arange(10) * 0.05
        assert_allclose(t[edges + 1], np.r_[forward, 1 + forward])
        assert_allclose(np.diff(steps)[edges], [1] * 10 + [-1] * 10)
        hold = (t >= 0.7) & (t <= 1)
        assert_allclose(np.rad2deg(y["Stepper1_phi"][hold]), 18, atol=1e-5)
        assert_allclose(y["Stepper1_w"][hold], 0, atol=1e-5)
        end_angle = 0
    else:
        assert_allclose(t[edges + 1], 0.05 + np.arange(10) * 0.1)
        assert_allclose(np.diff(steps)[edges], 1)
        end_angle = 18
    assert_allclose(np.rad2deg(y["Stepper1_phi"]
                    [t >= 1.8]), end_angle, atol=1e-5)
    assert_allclose(y["Stepper1_w"][t >= 1.8], 0, atol=1e-5)
