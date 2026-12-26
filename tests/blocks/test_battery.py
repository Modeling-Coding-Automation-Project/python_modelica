"""Check cell calibration independently of the pack and its solver."""

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.blocks.battery import coefficient, properties


# Reference points from the unrounded 31 Ah calibration, including the
# initial state of the demonstration and a point above room temperature.
@pytest.mark.parametrize("soc, temperature, expected", [
    (0, 278.15, (3.495875961, .009999981169, .0049994777, 9.915886619)),
    (.6168084, 293.15, (3.757732636, .007966577728, .001918547811, 29.60350797)),
    (1, 323.15, (4.191672066, .007610306242, .002187277493, 3.763930905)),
    (.78, 288.15, (3.923559387, .008919418219, .002732559066, 43.39606291)),
    (.4, 308.15, (3.651937697, .008597268601, .001919403865, 60.56074987)),
])
def test_cell_property_interpolation(soc, temperature, expected):
    actual = properties(soc, temperature)
    assert_allclose(actual, expected, rtol=1e-7)
    for index, value in enumerate(actual):
        scalar = coefficient(index, soc, temperature)
        assert isinstance(scalar, float)
        assert scalar == value


def test_vectorized_cell_properties_clamp_each_axis_independently():
    charge = np.array([[-.1], [.78], [1.1]])
    temperature = np.array([260., 288.15, 310., 480.])
    result = properties(charge, temperature)
    assert all(column.shape == (3, 4) for column in result)
    for i, soc in enumerate((0., .78, 1.)):
        for j, kelvin in enumerate((278.15, 288.15, 310., 323.15)):
            assert_allclose([column[i, j] for column in result], properties(soc, kelvin))
    assert_allclose(coefficient(3, charge, temperature), result[3])
