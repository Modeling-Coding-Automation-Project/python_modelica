"""Run the complete six-switch drive with its generated speed controller."""

import json

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from src.python_modelica.simulations.runner import run
from tests import ROOT


def test_six_step_bridge_tracks_two_bldc_speed_commands(tmp_path):
    data = json.loads(
        (ROOT / "src/python_modelica/examples/bldc_speed_control.json").read_bytes())
    ProjectStore(tmp_path).create("", "motor", data)
    result = run(tmp_path / "motor")
    t, y = result.time, result.variables
    assert_allclose(t, np.linspace(0, 0.6, 60001))
    assert np.all((0 <= y["V1_V"]) & (y["V1_V"] <= 24))
    high = np.array([y[f"SW{j}_control"] for j in (1, 3, 5)])
    low = np.array([y[f"SW{j}_control"] for j in (2, 4, 6)])
    assert_allclose(high.sum(axis=0), 1)
    assert_allclose(low.sum(axis=0), 1)
    assert not np.any(high * low)
    assert len(np.unique((high - low).T, axis=0)) == 6

    # At each 100 µs sample, connect the positive and negative flat tops
    # of the phase EMFs. Inductor current can freewheel between samples.
    emf = np.array([y[f"BLDC1_e{p}"] for p in "abc"])
    peak = 0.05 * y["BLDC1_w"]
    for side, sign in [(high, 1), (low, -1)]:
        assert_allclose((side * emf).sum(axis=0)
                        [::10], sign * peak[::10], atol=1e-10)
    for phase, j in zip("abc", (1, 3, 5), strict=True):
        incoming = y[f"SW{j}_i"] - y[f"Did{j}_i"]
        outgoing = y[f"SW{j + 1}_i"] - y[f"Did{j + 1}_i"]
        assert_allclose(y[f"BLDC1_i{phase}"], incoming - outgoing, atol=1e-10)
    assert_allclose(y["BLDC1_ia"] + y["BLDC1_ib"] +
                    y["BLDC1_ic"], 0, atol=1e-11)

    rpm = y["BLDC1_w"] * 30 / np.pi
    for start, target in [(0.2, 600), (0.5, 1200)]:
        steady = rpm[(t >= start) & (t < start + 0.1)]
        assert_allclose(steady.mean(), target, atol=0.5)
        assert np.ptp(steady) < 5
