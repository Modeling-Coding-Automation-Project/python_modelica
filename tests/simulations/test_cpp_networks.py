"""Check generated sparsity and products against the numerical network operators."""

import shutil
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pytest
import sympy as sp

from src.python_modelica.blocks.igbt import fet_gaps, semiconductor_gaps
from src.python_modelica.blocks.liquid_flow import liquid_balance
from src.python_modelica.blocks.liquid_symbolic import _LiquidBalance
from src.python_modelica.blocks.radiation import radiation_temperatures
from src.python_modelica.blocks.radiation_symbolic import _RadiationTemperatures
from src.python_modelica.blocks.thermal_liquid import ThermalLiquidNetwork
from src.python_modelica.blocks.two_phase_flow import two_phase_functions
from src.python_modelica.simulations.cpp import MatrixProgram
from src.python_modelica.simulations.cpp_networks import network_masks, network_products
from src.python_modelica.simulations.simulator import rk4
from src.python_modelica.simulations.solver import (
    _NETWORK, _FetGaps, _GapAt, _StepCoefficient, _SwitchingGaps, _numpy_code, _pattern, _rate_matrix,
)


def test_state_matrix_distinguishes_structural_zeros_from_live_coefficients():
    angle, current, speed = sp.symbols("y[0] y[1] y[2]")
    gain = sp.Symbol("self.Motor_k")
    rates = [speed, -current + gain *
             sp.sin(angle) * speed, current * sp.cos(angle)]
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


@pytest.mark.skipif(not shutil.which("cmake"), reason="CMake is optional")
def test_native_rk4_groups_recompute_each_stage_and_share_immutable_factors(tmp_path):
    pytest.importorskip("pybind11")
    x, y, angle, speed = sp.symbols("y[0] y[1] y[2] y[4]")
    t, gain, tau = sp.symbols("t self.gain self.tau")
    affine, steps = {}, {}
    matrix = sp.ImmutableMatrix([[gain, 1], [0, 1]])
    rhs = (x * t, y)
    rates = [_GapAt(_NETWORK, 0), _GapAt(_NETWORK, 1)]
    _numpy_code(rates, {}, (tuple(matrix), rhs), cpp=affine, cpp_steps=steps,
                name="_rates_0", group=(0, 1))
    # A state in the matrix can change between stages, so the LU cannot be frozen.
    _numpy_code(rates, {}, (tuple(matrix.subs(gain, x)), rhs), cpp=affine, cpp_steps=steps,
                name="_unsafe", group=(0, 1))
    assert "_unsafe" not in steps
    inverse = _StepCoefficient(sp.Piecewise((1 / tau, tau > 0), (0, True)))
    # Non-contiguous group with a held state and a negative angle (reverse drive).
    _numpy_code([speed, speed * sp.Mod(angle, 4) + x + inverse], {}, cpp=affine,
                cpp_steps=steps, name="_rates_1", group=(2, 4))
    assert steps["_rates_1"].inputs == ("self.tau", "full[0]")
    bindings = {name: dict(n=s.size, count=len(s.inputs), varying=False, code=s.code, network=bool(s.setup))
                for name, s in steps.items()}
    program = MatrixProgram(tmp_path, _pattern(matrix),
                            {}, affine, rk4=bindings)
    program.compile(None, None)
    module = program.module
    state = np.array([-1., .4])
    end = .03
    with patch.object(module, "network", wraps=module.network) as factor:
        for a in (2., 2., 3.):
            lu = program.network_factor((a, 1., 1.))
            result = module.rk4_rates_0(0., state, end, (), lu)
            expected = rk4(lambda t, z: np.array(
                [(t * z[0] - z[1]) / a, z[1]]), 0., state, end)
            np.testing.assert_allclose(result, expected, rtol=1e-14)
            # Output evaluation reuses the factor used by the four native solves.
            np.testing.assert_allclose(program.network(
                (a, 1., 1.), [2., 1.]), [1 / a, 1.])
        assert factor.call_count == 2
    for lag in (0., .2):
        result = module.rk4_rates_1(0., state, end, (lag, .7))
        bias = .7 + (1 / lag if lag else 0.)
        expected = rk4(lambda t, z: np.array(
            [z[1], z[1] * (z[0] % 4) + bias]), 0., state, end)
        np.testing.assert_allclose(result, expected, rtol=1e-14)


@pytest.mark.skipif(not shutil.which("cmake"), reason="CMake is optional")
def test_generated_network_refactors_only_when_live_entries_change(tmp_path):
    pytest.importorskip("pybind11")
    gate, gain, source = sp.symbols("gate gain source")
    matrix = sp.ImmutableMatrix([[gain, gate], [0, 2]])
    network = tuple(matrix), (source, sp.Integer(4))
    temps, _ = _numpy_code([_NETWORK], {}, network, name="_rates", cpp={})
    evaluate = compile(
        "\n".join(f"{target} = {expr}" for target, expr in temps), "<network>", "exec")

    def program():
        instance = MatrixProgram(tmp_path, _pattern(matrix), {
                                 2: _pattern(matrix)}, {})
        instance.compile(None, None)
        return instance

    first, second = program(), program()
    # The binary is shared but solver state must be private to each run.
    assert first.module.__file__ == second.module.__file__
    assert first.module.balance_2 is not second.module.balance_2

    def solve(instance, gate, gain, source):
        scope = dict(self=SimpleNamespace(_cpp=instance),
                     gate=gate, gain=gain, source=source)
        exec(evaluate, scope)
        return scope["network"]

    with patch.object(first.module, "network", wraps=first.module.network) as factor:
        np.testing.assert_array_equal(solve(first, 0., 1., 4.), [4., 2.])
        np.testing.assert_array_equal(solve(second, 2., 1., 4.), [0., 2.])
        np.testing.assert_array_equal(solve(first, 0., 1., 6.), [6., 2.])
        assert factor.call_count == 1
        np.testing.assert_array_equal(solve(first, 2., 1., 6.), [2., 2.])
        np.testing.assert_array_equal(solve(first, 2., 2., 6.), [1., 2.])
        assert factor.call_count == 3
        with pytest.raises(np.linalg.LinAlgError, match="Singular matrix"):
            solve(first, 2., 0., 6.)
        np.testing.assert_array_equal(solve(first, 2., 2., 8.), [2., 2.])
        assert factor.call_count == 4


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
        np.testing.assert_allclose(
            function(*args, solve=solve), function(*args))
    assert calls == masks.keys()
    return masks


def test_switches_liquid_and_radiation_share_a_solver_by_size():
    x = sp.Symbol("x")
    switches = _SwitchingGaps(2, 0, 0, 0, 2, x, .001,
                              x, .001, 0, .1, -.2, 0, 0, -.1)
    liquid = _LiquidBalance(2, 0, 2, 0, 6, x, 1, 4)
    radiation = _RadiationTemperatures(2, 1, 0, 0, 1e-9, x, 0, 1, 0, 0, 300)
    upper = [[True, True], [False, True]]
    assert check_matrices(switches, semiconductor_gaps,
                          x, [-1, 1]) == {2: upper}
    assert check_matrices(liquid, liquid_balance, x, [0, 1]) == {
        2: [[True, False], [True, True]]}
    assert check_matrices(radiation, radiation_temperatures, x, [
                          330, 350]) == {2: upper}
    nested = sp.Function("_LiquidAt")(liquid, 0)
    assert network_masks([switches, nested, radiation]) == {
        2: [[True, True], [True, True]]}


def test_gate_feedback_adds_a_channel_coupling_to_the_cpp_solve():
    x = sp.Symbol("x")
    # The only off-diagonal entry comes from Vgs of the second FET.
    channels = _FetGaps(0, 0, 0, 0, 0, 2, 2, 1, -2, .001, 0, 1, -2, .001, 0,
                        0, 0, x, .1, 0, 0, .1, 0, -1, 0, .1, -1)
    assert network_products([channels])["gates_2_2"] == [
        [False, False], [True, False]]
    assert check_matrices(channels, fet_gaps, x,
                          [-3., 1.]) == {2: [[True, False], [True, True]]}


def test_thermal_liquid_flow_reversal_and_storage():
    flow = sp.Symbol("flow")
    streams = sp.Function("_TLStreams")(
        3, 0, -1, -flow, 1, 300, 0, 0, 0, 1, flow, 0, 0, 0, 0,
        1, 2, flow, 1, 330, 0, 0, 2, -1, flow, 1, 310, 0, 0)
    liquid = ThermalLiquidNetwork("ConstantWater", None, "mass")
    masks = check_matrices(streams, liquid.streams, flow, [.001, 0, -.001])
    assert masks[3] == [[True, True, False], [
        True, True, False], [False, False, True]]


def test_two_phase_chamber_adds_a_flow_unknown_only_to_pressure_solve():
    pressure = sp.Symbol("pressure")
    network = sp.Function("_TPNetwork")(
        3, 0, -1, 0, 0, pressure, 1, 83600, 0, 1, 0, 0, 0, 1, 200000,
        1, 2, 1e-7, 0, 0, 0, 0, 2, -1, 0, 0, 151325, 1, 300000)
    evaluate, _ = two_phase_functions("Water")
    masks = check_matrices(network, evaluate, pressure, [201325, 101325])
    assert masks[3] == [[True, False, False], [
        False, True, True], [False, True, True]]
    assert masks[4][3] == [True, True, False, False]


@pytest.mark.skipif(not shutil.which("cmake"), reason="CMake is optional")
def test_compiled_network_products_preserve_device_iterations(tmp_path):
    pytest.importorskip("pybind11")
    x = sp.Symbol("x")
    switches = _SwitchingGaps(2, 0, 0, 0, 2, x, .001,
                              x, .001, 0, .1, -.2, 0, 0, -.1)
    radiation = _RadiationTemperatures(
        2, 1, 0, 1e-9, -1e-9, x, 0, 1, -1e-9, 1e-9, 300)
    # A closed branch leaves an undetermined pressure. Check the residual
    # after the least-squares fallback, as well as two reversible orifices.
    closed = _LiquidBalance(2, 0, 2, 0, x, 0, 0, 0)
    orifices = _LiquidBalance(1, 2, 0, -1, 1, 0,
                              -1, x, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0)
    expressions = [switches, radiation, closed, orifices]
    products = network_products(expressions)
    assert products["drops_1_2"] == [[True], [False], [True], [False]]
    assert products["residual_1_2"] == [[False, True, True]]
    program = MatrixProgram(tmp_path, [], network_masks(
        expressions), {}, products=products)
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
