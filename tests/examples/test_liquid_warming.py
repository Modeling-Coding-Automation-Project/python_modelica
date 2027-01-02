"""The thermal liquid example replaces a litre of water in ten seconds."""

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica.app import _load_example
from src.python_modelica.simulations.runner import run
from tests.support.models import load_model


def test_hot_water_warms_mixed_tank(tmp_path):
    load_model(tmp_path, _load_example("liquid_warming"))
    result = run(tmp_path / "project")
    t, y = result.time, result.variables
    assert_allclose(t, np.linspace(0, 60, 601))
    assert_allclose(y["Hot1_qA"], -1e-4)
    assert_allclose(y["Restriction1_qA"], 1e-4)
    assert_allclose(y["Restriction1_qB"], -1e-4)
    assert_allclose(y["Tank1_qA"], 1e-4)
    assert_allclose(y["Tank1_qB"], -1e-4)
    assert_allclose(y["Tank1_Q_flow"], 0)
    assert_allclose(y["Tank1_HA"], 418 * (333.15 - 273.15))
    assert_allclose(y["Tank1_T"], 333.15 - 40 * np.exp(-t / 10), rtol=1e-10)
    assert_allclose(y["Drain1_HA"], -y["Tank1_HB"])
    assert_allclose(y["Tank1_HA"] + y["Tank1_HB"], 418 *
                    (333.15 - y["Tank1_T"]), atol=1e-9)
    with np.load(tmp_path / "project/result.npz", allow_pickle=False) as archive:
        assert not {"Tank1_TA", "Tank1_TB",
                    "Drain1_TA"}.intersection(archive.files)
        for key in ("Tank1_T", "Tank1_pA", "Tank1_qA", "Tank1_HA", "Tank1_Q_flow"):
            assert_allclose(archive[key], y[key])
