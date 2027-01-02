"""Check the transient and steady state of the heat sink example."""

import json

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica.simulations.runner import run
from tests import ROOT
from tests.support.models import load_model


def test_heatsink_example_warms_up_to_steady_state(tmp_path):
    sample = ROOT / "src/python_modelica/examples/heatsink.json"
    load_model(tmp_path, json.loads(sample.read_bytes()))
    result = run(tmp_path / "project")
    t, v = result.time, result.variables
    assert_allclose(t, np.linspace(0, 100, 10001))
    # 10 V across 5 ohms supplies 20 W. The contact drops 10 K and the sink
    # rises 20 K with a time constant of 8 J/K * 1 K/W.
    assert_allclose(v["Rheat1_Q_flow"], 20)
    assert_allclose(v["Rth1_Q_flow"], 20)
    assert_allclose(v["Rheat1_T"] - v["Mass1_T"], 10)
    assert_allclose(v["Mass1_T"], 298.15 + 20 *
                    (1 - np.exp(-t / 8)), rtol=1e-12)
    assert_allclose(v["Mass1_Q_flow"] + v["Rth2_Q_flow"], 20)
    assert abs(v["Mass1_Q_flow"][-1]) < 1e-4
