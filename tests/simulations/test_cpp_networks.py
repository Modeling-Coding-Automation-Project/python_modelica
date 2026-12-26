"""Check generated sparsity and products against the numerical network operators."""

import shutil
from unittest.mock import patch

import numpy as np
import pytest
import sympy as sp

from src.python_modelica.blocks.igbt import semiconductor_gaps
from src.python_modelica.blocks.liquid_flow import liquid_balance
from src.python_modelica.blocks.liquid_symbolic import _LiquidBalance
from src.python_modelica.blocks.radiation import radiation_temperatures
from src.python_modelica.blocks.radiation_symbolic import _RadiationTemperatures
from src.python_modelica.blocks.thermal_liquid import ThermalLiquidNetwork
from src.python_modelica.blocks.two_phase_flow import two_phase_functions
from src.python_modelica.simulations.cpp import MatrixProgram
from src.python_modelica.simulations.cpp_networks import network_masks, network_products
from src.python_modelica.simulations.solver import _SwitchingGaps, _pattern, _rate_matrix


def test_state_matrix_distinguishes_structural_zeros_from_live_coefficients():
    angle, current, speed = sp.symbols("y[0] y[1] y[2]")
    gain = sp.Symbol("self.Motor_k")
    rates = [speed, -current + gain * sp.sin(angle) * speed, current * sp.cos(angle)]
    matrix, states, offset = _rate_matrix(rates)
    assert states == [current, speed]
    assert _pattern(matrix) == [[False, True], [True, True], [True, False]]
    assert matrix[1, 1].subs(angle, 0) == 0
    assert matrix[1, 1].subs(angle, sp.pi / 2) == gain
    assert matrix * sp.Matrix(states) + offset == sp.Matrix(rates)


def test_no_build_for_scalar_equations(tmp_path):
    assert _rate_matrix([sp.sin(sp.Symbol("y[0]"))]) is None
    program = MatrixProgram(tmp_path, [], {}, {})
    program.compile(None, None)
    assert program.module is None
    assert not list(tmp_path.iterdir())


def check_matrices(operator, function, parameter, values):
    masks = network_masks([operator])
    calls = set()

    def solve(matrix, rhs):
        calls.add(len(matrix))
        mask = np.asarray(masks[len(matrix)])
        assert not matrix[~mask].any()
        return np.linalg.solve(matrix, rhs)

    arguments = sp.lambdify(parameter, operator.args, "numpy")
    for value in (values[0], np.asarray(values)):
        args = arguments(value)
        np.testing.assert_allclose(function(*args, solve=solve), function(*args))
    assert calls == masks.keys()
    return masks


def test_switches_liquid_and_radiation_share_a_solver_by_size():
    x = sp.Symbol("x")
    switches = _SwitchingGaps(2, 0, 0, 0, 2, x, .001, x, .001, 0, .1, -.2, 0, 0, -.1)
    liquid = _LiquidBalance(2, 0, 2, 0, 6, x, 1, 4)
    radiation = _RadiationTemperatures(2, 1, 0, 0, 1e-9, x, 0, 1, 0, 0, 300)
    upper = [[True, True], [False, True]]
    assert check_matrices(switches, semiconductor_gaps, x, [-1, 1]) == {2: upper}
    assert check_matrices(liquid, liquid_balance, x, [0, 1]) == {2: [[True, False], [True, True]]}
    assert check_matrices(radiation, radiation_temperatures, x, [330, 350]) == {2: upper}
    nested = sp.Function("_LiquidAt")(liquid, 0)
    assert network_masks([switches, nested, radiation]) == {2: [[True, True], [True, True]]}


def test_thermal_liquid_flow_reversal_and_storage():
    flow = sp.Symbol("flow")
    streams = sp.Function("_TLStreams")(
        3, 0, -1, -flow, 1, 300, 0, 0, 0, 1, flow, 0, 0, 0, 0,
        1, 2, flow, 1, 330, 0, 0, 2, -1, flow, 1, 310, 0, 0)
    liquid = ThermalLiquidNetwork("ConstantWater", None, "mass")
    masks = check_matrices(streams, liquid.streams, flow, [.001, 0, -.001])
    assert masks[3] == [[True, True, False], [True, True, False], [False, False, True]]


def test_two_phase_chamber_adds_a_flow_unknown_only_to_pressure_solve():
    pressure = sp.Symbol("pressure")
    network = sp.Function("_TPNetwork")(
        3, 0, -1, 0, 0, pressure, 1, 83600, 0, 1, 0, 0, 0, 1, 200000,
        1, 2, 1e-7, 0, 0, 0, 0, 2, -1, 0, 0, 151325, 1, 300000)
    evaluate, _ = two_phase_functions("Water")
    masks = check_matrices(network, evaluate, pressure, [201325, 101325])
    assert masks[3] == [[True, False, False], [False, True, True], [False, True, True]]
    assert masks[4][3] == [True, True, False, False]


@pytest.mark.skipif(not shutil.which("cmake"), reason="CMake is optional")
def test_compiled_network_products_preserve_device_iterations(tmp_path):
    pytest.importorskip("pybind11")
    x = sp.Symbol("x")
    switches = _SwitchingGaps(2, 0, 0, 0, 2, x, .001, x, .001, 0, .1, -.2, 0, 0, -.1)
    radiation = _RadiationTemperatures(2, 1, 0, 1e-9, -1e-9, x, 0, 1, -1e-9, 1e-9, 300)
    # A closed branch leaves an undetermined pressure. Check the residual
    # after the least-squares fallback, as well as two reversible orifices.
    closed = _LiquidBalance(2, 0, 2, 0, x, 0, 0, 0)
    orifices = _LiquidBalance(1, 2, 0, -1, 1, 0,
                             -1, x, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0)
    expressions = [switches, radiation, closed, orifices]
    products = network_products(expressions)
    assert products["drops_1_2"] == [[True], [False], [True], [False]]
    assert products["residual_1_2"] == [[False, True, True]]
    program = MatrixProgram(tmp_path, [], network_masks(expressions), {}, products=products)
    program.compile(None, None)
    for op, function, values, kernel in (
        (switches, semiconductor_gaps, [-1, 1], "switch_2"),
        (radiation, radiation_temperatures, [330, 350], "jacobian_2"),
        (closed, liquid_balance, [0, 4], "error_2"),
        (orifices, liquid_balance, [2e5, 0, -2e5], "residual_1_2"),
    ):
        args = sp.lambdify(x, op.args, "numpy")(np.asarray(values))
        expected = function(*args)
        with patch.object(program.module, kernel, wraps=getattr(program.module, kernel)) as operation:
            actual = function(*args, solve=program.solve, products=program)
            operation.assert_called()
        np.testing.assert_allclose(actual, expected, rtol=1e-10, atol=1e-10)
