"""Two-mode shaft torques, speed ratios and converter dissipation."""

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.blocks.torque_converter import VECTORS, make_lookup, parameters, torque_converter, validate


RPM = np.pi / 30
DEFAULTS = {key: value for key, _, value, _ in parameters()}
TABLES = tuple(tuple(DEFAULTS[key]) for key in VECTORS)


def test_default_drive_and_coast_curves_at_1000_rpm():
    validate("TC1", DEFAULTS)
    speed = np.array([0, .5, .6, .7, .8, .87, .92, .94, .96, .97, 1])
    torque = np.array([2.232, 1.5462, 1.4058, 1.2746,
                      1.1528, 1.0732, 1.0192, 1, 1, 1, 1])
    drive = np.array([72.558, 66.322, 63.463, 59.042, 51.331,
                     41.44, 29.287, 22.444, 12.186, 4.386, 0])
    coast = np.array([50.79, 46.43, 44.42, 41.33, 35.93,
                     29.01, 20.5, 15.71, 8.53, 3.07, 0])
    w = 1000 * RPM
    assert_allclose(torque_converter(w, w * speed, 1, *TABLES),
                    (drive, -drive * torque, speed, torque))
    assert_allclose(torque_converter(w * speed, w, 1, *TABLES),
                    (-coast, coast, speed, np.ones_like(speed)))


def test_custom_tables_interpolate_capacity_and_torque_ratio_before_multiplication():
    tables = ((0, .4, 1), (2, 1.3, 1), (.0001, .00008, 0), (.00006, .00003, 0))
    validate("TC1", dict(zip(VECTORS, tables)))
    evaluate = make_lookup((TABLES, tables))
    w = 2000 * RPM
    # Half capacity at 2000 rpm gives twice the torque of full capacity at 1000 rpm.
    assert_allclose(evaluate(1, w, .2 * w, .5), (180, -297, .2, 1.65))
    assert_allclose(evaluate(1, .7 * w, w, .5), (-30, 30, .7, 1))
    assert_allclose(evaluate(1, w, .2 * w, 0), (0, 0, .2, 1.65))
    assert_allclose(evaluate(0, w, 0, 1), torque_converter(w, 0, 1, *TABLES))


@pytest.mark.parametrize("w", [0, 100, -100])
def test_synchronous_shafts_transmit_no_torque(w):
    assert torque_converter(w, w, 1, *TABLES) == (0, 0, 1, 1)


def test_counter_rotation_combines_stall_torques_and_dissipates_power_on_both_shafts():
    w = 1000 * RPM
    i, t, sr, tr = torque_converter(w, -w, 1, *TABLES)
    assert_allclose([i, t], [72.558 + 50.79, -72.558 * 2.232 - 50.79])
    assert sr == 0
    assert_allclose(tr, -t / i)
    assert_allclose(torque_converter(-w, w, 1, *TABLES), (-i, -t, sr, tr))


@pytest.mark.parametrize("tables", [
    TABLES,
    # All knots are passive but the straight line between .5 and 1 would
    # exceed unity efficiency, e.g. .75 * 1.5 = 1.125.
    ((0, .5, 1), (2, 2, 1), (.0001, .0001, 0), (.0001, .0001, 0)),
])
def test_no_net_power_generation_in_any_quadrant(tables):
    speed = np.linspace(-100, 100, 81)
    wi, wt = speed[:, None], speed[None, :]
    i, t, sr, tr = torque_converter(wi, wt, 1, *tables)
    assert np.all((0 <= sr) & (sr <= 1))
    assert np.all(tr >= 1)
    assert np.all(wi * i + wt * t >= 0)
    reverse = wi * wt < 0
    assert np.all((wi * i)[reverse] >= 0)
    assert np.all((wt * t)[reverse] >= 0)


@pytest.mark.parametrize("key, value", [
    ("speedRatioTable", None), ("speedRatioTable",
                                [.1, 1]), ("speedRatioTable", [0, .9]),
    ("torqueRatioTable", [1.5, .9]), ("torqueRatioTable", [1.5, 1.1]),
    ("driveCapacityTable", [-.01, 0]), ("coastCapacityTable", [1, 1]),
    ("driveCapacityTable", [1, .5, 0]), ("torqueRatioTable", [np.inf, 1]),
    ("coastCapacityTable", [np.nan, 0]), ("torqueRatioTable", [True, 1]),
    ("coastCapacityTable", ["1", 0]),
])
def test_invalid_characteristics_identify_the_component(key, value):
    params = dict(zip(VECTORS, ([0, 1], [2, 1], [1, 0], [1, 0])))
    params[key] = value
    with pytest.raises(ValueError, match="TC1"):
        validate("TC1", params)


def test_speed_axis_must_be_strictly_increasing():
    params = dict(zip(VECTORS, ([0, .5, .5, 1], [2, 1.5, 1.2, 1], [
                  1, .6, .4, 0], [1, .5, .3, 0])))
    with pytest.raises(ValueError, match="TC1"):
        validate("TC1", params)
