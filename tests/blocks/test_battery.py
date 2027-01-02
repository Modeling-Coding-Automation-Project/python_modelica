"""Check cell calibration independently of the pack and its solver."""

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.blocks.battery import coefficient, properties


# Check the 31 Ah cell at the table boundaries, the example's initial
# state and intermediate temperatures.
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
            assert_allclose([column[i, j]
                            for column in result], properties(soc, kelvin))
    assert_allclose(coefficient(3, charge, temperature), result[3])


def test_custom_calibrations_interpolate_and_share_only_equal_data():
    from src.python_modelica.blocks.battery import make_lookup, table_pool

    params = dict(socTable=[0, .4, 1], temperatureTable=[280, 320],
                  EmTable=[[2, 3, 4], [3, 4, 5]], R0Table=[[1, 2, 3], [2, 3, 4]],
                  R1Table=[[2, 4, 6], [4, 6, 8]], tauTable=[[10, 20, 30], [20, 30, 40]])
    other = dict(params, EmTable=[[3, 4, 5], [4, 5, 6]])
    tables, indices = table_pool([params, other, dict(params)])
    assert len(tables) == 2 and indices == (0, 1, 0)
    lookup = make_lookup(tables, indices)
    assert_allclose([lookup(i, .7, 290, 0)
                    for i in range(4)], [3.75, 2.75, 5.5, 27.5])
    assert_allclose([lookup(0, .7, 290, c)
                    for c in range(3)], [3.75, 4.75, 3.75])
    assert_allclose(
        lookup(0, np.array([-.1, .7, 1.1]), [260, 290, 480], 1), [3, 4.75, 6])


@pytest.mark.parametrize("name,value", [
    ("socTable", [0]), ("socTable", [.5, .5]), ("socTable", [0, 2]),
    ("temperatureTable", [-1, 290]), ("temperatureTable", [300, 290]),
    ("EmTable", [[1, 2], [3]]), ("EmTable", [[1, 2], [3, np.inf]]),
    ("EmTable", [[True, 1], [2, 3]]), ("EmTable", "[[1,2],[3,4]]"),
    ("R0Table", [[0, 1], [2, 3]]), ("R1Table", [[1, -1], [2, 3]]),
    ("tauTable", [[1, 2], [3, 0]]),
])
def test_diagram_rejects_invalid_cell_tables(name, value):
    from src.python_modelica.blocks.electrical import validate_diagram
    from tests.support.circuits import circuit

    data = circuit("Cell1")
    params = data["blocks"][0]["parameters"]
    params.update(socTable=[0, 1], temperatureTable=[280, 300])
    for key in ("EmTable", "R0Table", "R1Table", "tauTable"):
        params[key] = [[1, 2], [3, 4]]
    validate_diagram(data)
    params[name] = value
    with pytest.raises(ValueError, match=name):
        validate_diagram(data)
