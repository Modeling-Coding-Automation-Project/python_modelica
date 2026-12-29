"""Column EPS response to steering torque and rack disturbances."""

import json

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from src.python_modelica.simulations.runner import run
from tests import ROOT


def test_eps_assist_and_road_feedback(tmp_path):
    diagram = json.loads((ROOT / "src/python_modelica/examples/eps.json").read_bytes())
    ProjectStore(tmp_path).create("", "eps", diagram)
    result = run(tmp_path / "eps")
    t, v = result.time, result.variables
    assert_allclose(t[[0, -1]], [0, 7.5])
    assert all(np.isfinite(values).all() for values in v.values())
    for sheet in diagram["waveforms"]["sheets"]:
        assert sheet["x"] == "time" or sheet["x"] in v
        for signal in sheet["selected"]:
            assert signal["key"] in v

    # The same steering effort drives both cycles. Only the second has assist.
    manual = t < 2
    assisted = (t >= 3) & (t < 5)
    torque = v["Driver_tau0"]
    assert_allclose(torque[manual], 2 * np.sin(np.pi * t[manual]), atol=1e-12)
    assert_allclose(torque[assisted], torque[manual], atol=1e-12)
    assert np.abs(v["Motor_i"][manual]).max() < .01
    assert np.abs(v["Drive_V"]).max() <= 12
    for key in ("Wheel_phi", "Rack_s"):
        assert v[key][assisted].max() > 2.5 * v[key][manual].max() > 0
        assert v[key][assisted].min() < 2.5 * v[key][manual].min() < 0

    # The torsion bar senses the relative wheel angle. Motor torque after
    # reduction tracks the requested assist in both steering directions.
    twist = v["Wheel_phi"] - v["Column_phi"]
    assert_allclose(v["Torsion_tau"], 130 * twist)
    sensed = v["Torsion_tau"][assisted]
    requested = 3 / (1 + (10 / 50)**2) * (sensed - np.clip(sensed, -.12, .12))
    assert_allclose(.048 * 16 * v["Motor_i"][assisted], requested, atol=.1)
    assert_allclose(v["Worm_wW"], 16 * v["Worm_wG"])
    assert_allclose(v["Pinion_vR"], .008 * v["Pinion_wP"])
    for key in ("Worm_lossPower", "Pinion_lossPower"):
        assert v[key].min() >= 0 and v[key].max() > 0
    assert np.trapezoid(v["Guide_F"] * v["Rack_v"], t) < 0

    # The rack disturbance reaches the held wheel and dies out after release.
    kick = (t >= 6) & (t < 7)
    assert_allclose(v["Road_F"], np.where(kick, 250 * np.sin(10 * np.pi * t), 0), atol=1e-10)
    assert_allclose(torque[kick], -40 * v["Wheel_phi"][kick] - 1.5 * v["Wheel_w"][kick])
    assert np.ptp(torque[kick]) > .5
    assert np.ptp(v["Torsion_tau"][kick]) > .5
    assert abs(v["Wheel_w"][-1]) < .01
    assert abs(v["Rack_v"][-1]) < 1e-5
