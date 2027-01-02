"""Flyballs and a sliding collar govern a hot-water motor without a controller."""

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica.app import _load_example
from src.python_modelica.simulations.runner import run
from tests.support.models import load_model


def test_flyballs_close_the_throttle_and_reopen_it_under_heavier_load(tmp_path):
    diagram = _load_example("centrifugal_governor")
    assert not diagram.get("controller_code")
    load_model(tmp_path, diagram)
    assert not (tmp_path / "project/controller.py").exists()
    y = run(tmp_path / "project").variables
    speed, travel = y["Shaft_w"], y["Sleeve_s"]
    opening = y["Throttle_liftFraction"]
    assert_allclose(opening, np.clip(1 - y["Throttle_s"] / .1, 0, 1))
    assert speed[0] == 0 and opening[0] == 1
    assert speed.max() > 1.04 * speed[-1]
    assert_allclose(speed[-100:] * 30 / np.pi, 60, atol=.1)
    assert .03 < travel[-1] < .032
    # Both pairs of 180 mm links must close on the same moving collar.
    for side in ("Left", "Right"):
        angle = y[f"{side}.Pivot_phi"]
        assert_allclose(
            travel, .36 * (np.cos(angle[0]) - np.cos(angle)), atol=1e-9)
    assert_allclose(y["Throttle_s"], travel)
    assert_allclose(y["Throttle_qA"], opening *
                    (y["Throttle_pA"] - y["Throttle_pB"]) / 1.5e9)
    assert_allclose(y["Motor_w"], speed)
    assert_allclose(y["Motor_qA"], -y["Throttle_qB"])
    assert_allclose(y["Motor_HA"], 4.18e6 * (333.15 - 273.15) * y["Motor_qA"])
    assert_allclose(y["Motor_tau"][-1], -.09 * speed[-1], atol=1e-5)

    # A 50% increase in viscous load opens the valve with a small speed droop.
    load = next(b for b in diagram["blocks"] if b["name"] == "Load")
    load["parameters"]["d"] *= 1.5
    diagram["settings"]["end_time"] = 3
    load_model(tmp_path, diagram, "loaded")
    loaded = run(tmp_path / "loaded").variables
    assert .95 * speed[-1] < loaded["Shaft_w"][-1] < speed[-1]
    assert loaded["Throttle_liftFraction"][-1] > opening[-1] + .1
    assert loaded["Motor_pA"][-1] > y["Motor_pA"][-1]
