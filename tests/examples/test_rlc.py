"""Check the AC series RLC example against its steady-state impedance."""

import json

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica.simulations.runner import run
from tests import ROOT
from tests.support.models import load_model


def test_ac_series_rlc_current_lags_the_source(tmp_path):
    sample = ROOT / "src/python_modelica/examples/rlc.json"
    load_model(tmp_path, json.loads(sample.read_bytes()))
    result = run(tmp_path / "project")
    t, y = result.time, result.variables
    assert_allclose(t, np.linspace(0, .2, 4001))
    omega = 2 * np.pi * 50
    assert_allclose(y["Vac1_v"], 10 * np.sin(omega * t), atol=1e-12)
    assert_allclose(y["Vac1_v"], y["R1_v"] + y["L1_v"] + y["C1_v"], atol=1e-12)
    assert_allclose(y["L1_i"], y["C1_i"])
    assert_allclose(y["L1_i"], y["R1_i"])
    assert_allclose(y["L1_i"], -y["Vac1_i"])
    assert_allclose([y["L1_i"][0], y["C1_v"][0]], 0)

    # After nine cycles the startup transient is below 0.1 mA.
    impedance = 10 + 1j * (omega * .1 - 1 / (omega * 150e-6))
    last_cycle = t >= .18
    current = np.imag(10 / impedance * np.exp(1j * omega * t[last_cycle]))
    assert_allclose(y["R1_i"][last_cycle], current, atol=1e-4)
