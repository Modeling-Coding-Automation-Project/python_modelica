"""Check sensible heat, latent heat and superheat separately in the beginner demo."""

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica.app import _load_example
from src.python_modelica.simulations.runner import run
from tests.support.models import load_model


def test_constant_pressure_boiling(tmp_path):
    load_model(tmp_path, _load_example("water_boiling"))
    run(tmp_path / "project")
    with np.load(tmp_path / "project/result.npz", allow_pickle=False) as result:
        t = result["time"]
        assert_allclose(t, np.linspace(0, 265, 1061))
        assert_allclose(result["Boiler_pA"], 101325)
        assert_allclose(result["Boiler_Q_flow"], 1000)
        assert_allclose(result["Boiler_mA"], 0)
        h = result["Boiler_h"]
        assert_allclose(.1 * (h - h[0]), 1000 * t)
        T, x = result["Boiler_T"], result["Boiler_x"]
        assert_allclose(T[0], 293.15, atol=.15)
        wet = (x > 0) & (x < 1)
        assert_allclose(t[wet][[0, -1]], [33.75, 259])
        assert_allclose(T[wet], 373.1243, atol=.001)
        assert_allclose(x, np.clip((h - 418990.72) / 2256540.75, 0, 1))
        assert 401 < T[-1] < 403
        assert_allclose(result["Boiler_TB"], T)
        assert_allclose(result["Boiler_xB"], x)
