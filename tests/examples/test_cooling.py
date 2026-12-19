"""The cooling example loses heat to an environment at constant temperature."""

import json

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica.simulations.runner import run
from tests import ROOT
from tests.support.models import load_model


def test_cooling_example_approaches_room_temperature(tmp_path):
    sample = ROOT / "src/python_modelica/examples/cooling.json"
    load_model(tmp_path, json.loads(sample.read_bytes()))
    result = run(tmp_path / "project")
    t, v = result.time, result.variables
    assert_allclose(t, np.linspace(0, 60, 6001))
    # The initial 60 K temperature difference decays with R*m*c = 10 s.
    excess = 60 * np.exp(-t / 10)
    assert_allclose(v["Tsrc1_T"], 293.15)
    assert_allclose(v["Mass1_T"], 293.15 + excess, rtol=1e-12)
    # For a 1 K/W thermal resistance each kelvin drives one watt outward.
    assert_allclose(v["Rth1_Q_flow"], excess, atol=1e-10)
    assert_allclose(v["Mass1_Q_flow"], -v["Rth1_Q_flow"])
