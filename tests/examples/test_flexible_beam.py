"""A weighted horizontal cantilever bends and rebounds under its own weight."""

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica.app import _load_example
from src.python_modelica.projects import ProjectStore
from src.python_modelica.simulations import runner


def test_flexible_cantilever_bends_without_losing_its_payload(tmp_path):
    data = _load_example("flexible_beam")
    ProjectStore(tmp_path).create("", "example", data)
    result = runner.run(tmp_path / "example")
    assert_allclose(result.time, np.arange(2001)*.001)
    y = result.variables
    assert_allclose(y["Beam.node0_z"], 1.12)
    tip = y["Beam.node10_z"]
    assert_allclose(tip[0], 1.12)
    assert 0.2 < tip.min() < 0.4
    assert tip[1200] > 1
    assert_allclose(y["Beam_arcLength"], 1, atol=.02)
    assert y["Beam_energy"].max() > 1
    # Weight's origin follows a fixed offset from the last beam section.
    distance = np.linalg.norm([y["Weight_" + k] - y["Beam.node10_" + k] for k in "xyz"], axis=0)
    assert_allclose(distance, np.linalg.norm([.085, .085, .045]))
