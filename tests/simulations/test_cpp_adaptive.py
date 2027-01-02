"""Variable-step native integration, including models with no other C++ kernel."""

from dataclasses import replace
from pathlib import Path
import shutil
from unittest.mock import patch

import numpy as np
import pytest
from numpy.testing import assert_allclose, assert_array_equal

from src.python_modelica.projects import ProjectStore
from src.python_modelica.simulations.cpp import standalone_integrator
from src.python_modelica.simulations.runner import _load_simulator, record
from src.python_modelica.simulations.settings import SimulationSettings
from src.python_modelica.simulations.simulator import AdaptiveIntegrator
from tests.support.circuits import circuit, series
from tests.support.models import load_model, solve

pytest.importorskip("pybind11")
pytestmark = pytest.mark.skipif(
    not shutil.which("cmake"), reason="CMake is optional")


@pytest.fixture(scope="module")
def native(tmp_path_factory):
    with patch.object(Path, "home", return_value=tmp_path_factory.mktemp("home")):
        yield standalone_integrator()


@pytest.mark.parametrize("method", ["rk45", "radau"])
def test_direct_equation_solve_reuses_common_integrator(tmp_path, native, method):
    data = series("R1", "C1")
    model = load_model(tmp_path, data)
    settings = SimulationSettings(simulation_mode="cpp", solver=method, time_step=.02,
                                  end_time=.053, output_interval=.003, rtol=1e-9, atol=1e-12)
    with patch("scipy.integrate.solve_ivp", side_effect=AssertionError), \
            patch.object(native, "integrate", wraps=native.integrate) as integrate:
        result = solve(model, settings)
    assert integrate.call_count == 3
    assert_allclose(result.time, np.r_[np.arange(18) * .003, .053])
    assert_allclose(result.variables["C1_v"], 12 *
                    (1 - np.exp(-result.time / .01)), rtol=1e-8)


@pytest.mark.parametrize("method", ["RK45", "Radau"])
def test_adaptive_steps_tolerance_and_interpolation(native, method):
    # The callback sees individual trial states, including rejected stages.
    # Both methods solve the same ODE with arbitrary state dimension.
    calls = []

    def rate(t, y):
        calls.append(t)
        return np.array([y[1], -y[0], -20 * y[2]])

    y = np.array([1., 0., 1.])
    end = 8.125
    times = np.linspace(0, end, 302)
    solver = AdaptiveIntegrator(method, .23, 1e-9, 1e-11, native)
    expected = np.column_stack(
        (np.cos(times), -np.sin(times), np.exp(-20 * times)))
    dense = []
    final = solver(rate, 0., y, end, times=times, observe=dense.append)
    assert_allclose(dense[0], expected, atol=3e-9)
    assert_array_equal(final, dense[0][-1])
    assert_array_equal(y, [1., 0., 1.])
    interactive = calls.copy()
    calls.clear()
    assert_array_equal(solver(rate, 0., y, end), final)
    assert calls == interactive
    calls.clear()
    replace(solver, rtol=1e-3, atol=1e-6)(rate, 0., y, end)
    assert len(calls) < len(interactive)
    assert np.diff(calls).max() <= .23 + 1e-12


def test_radau_stiff_relaxation_and_nonlinear_coupling(native):
    # Robertson kinetics spans several time scales and conserves total mass.
    def rate(t, y):
        transfer = .04 * y[0] - 1e4 * y[1] * y[2]
        reaction = 3e7 * y[1]**2
        return [-transfer, transfer - reaction, reaction]

    steps = AdaptiveIntegrator("Radau", 1e4, 1e-8, 1e-12, native)
    samples = []
    final = steps(rate, 0., np.array([1., 0., 0.]), 1e4,
                  times=np.logspace(-6, 4, 101), observe=samples.append)
    assert_allclose(samples[0].sum(axis=1), 1., atol=1e-12, rtol=0)
    assert_allclose(final, [.107300429, 4.80016697e-7, .892699091], rtol=2e-7)


@pytest.mark.parametrize("method", ["RK45", "Radau"])
def test_adaptive_failure_and_callback_errors(native, method):
    solver = AdaptiveIntegrator(method, .1, 1e-6, 1e-9, native)
    with pytest.raises(ValueError, match=method):
        solver(lambda t, y: [np.nan], 0., np.ones(1), 1.)
    with pytest.raises(ValueError, match="derivative"):
        solver(lambda t, y: np.zeros(2), 0., np.ones(1), 1.)
    with pytest.raises(ZeroDivisionError):
        solver(lambda t, y: 1 / 0, 0., np.ones(1), 1.)


def test_project_switches_solver_without_rebuilding_or_scipy(tmp_path):
    data = series("L1", source="Pulse1")
    data["blocks"][0]["parameters"] = dict(V=2, f=100, duty=.3)
    data["settings"].update(simulation_mode="cpp", solver="rk45", time_step=.023,
                            end_time=.041, max_step=.004, output_interval=.001)
    store = ProjectStore(tmp_path)
    project = store.create("", "pulse", data)
    folder = tmp_path / "pulse"
    first = _load_simulator(folder)
    assert first._integrate.native is first._cpp.module
    project["diagram"]["settings"]["solver"] = "radau"
    store.save(**project)
    with patch("src.python_modelica.simulations.cpp_build._compile", side_effect=AssertionError):
        second = _load_simulator(folder)
    assert first._cpp.module.__file__ == second._cpp.module.__file__
    for sim, method in [(first, "RK45"), (second, "Radau")]:
        assert sim._integrate.method == method
        with patch("scipy.integrate.solve_ivp", side_effect=AssertionError), \
                patch.object(sim._cpp.module, "integrate", wraps=sim._cpp.module.integrate) as advance:
            result = record(sim)
        assert advance.call_count > sim.step_count
        ticks = np.arange(42)
        assert_allclose(result.time, ticks / 1000)
        assert_allclose(
            result.variables["L1_i"], .2 * (ticks // 10 * 3 + np.minimum(ticks % 10, 3)), atol=1e-12)


def test_native_radau_prepares_separate_scalar_and_motion_plans(tmp_path, native):
    data = series("L1", "R1", "C1")
    data["blocks"].extend(circuit("Body1", "Body2")["blocks"])
    model = load_model(tmp_path, data)
    settings = SimulationSettings(
        simulation_mode="cpp", solver="radau", time_step=.001, end_time=.003)
    with patch.object(native, "integrate", wraps=native.integrate) as advance:
        result = solve(model, settings)
    plans = [call.args[-1] for call in advance.call_args_list]
    assert len(plans) == 6 and len({id(p) for p in plans}) == 2
    scalar, spatial = sorted(set(plans), key=lambda p: p.size)
    assert scalar.size == 2 and not scalar.sparse
    assert spatial.size == 26 and spatial.sparse and spatial.colors == 13
    for key in ("Body1_z", "Body2_z"):
        assert_allclose(
            result.variables[key], -.5 * settings.gravity * result.time**2, atol=1e-12)


def test_radau_coloring_and_sparse_solve_across_intervals(native):
    n = 96
    rows = [range(max(i - 1, 0), min(i + 2, n)) for i in range(n)]
    dense = AdaptiveIntegrator("Radau", .025, 1e-8, 1e-11, native)
    sparse = dense.with_dependencies(rows)
    plan = sparse.plan
    assert (plan.size, plan.nnz, plan.colors,
            plan.sparse) == (n, 3 * n - 2, 3, True)
    initial = np.linspace(.5, 1.5, n)
    probes = []

    def rate(t, y):
        if t == start:
            probes.append(np.flatnonzero(y != initial))
        f = -(150 + y**2) * y
        f[1:] += 90 * y[:-1]
        f[:-1] += 50 * y[1:]
        return f

    for start in (0., .1):
        times = np.linspace(start, start + .1, 17)
        expected, actual = [], []
        dense(rate, start, initial, times[-1],
              times=times, observe=expected.append)
        probes.clear()
        final = sparse(rate, start, initial,
                       times[-1], times=times, observe=actual.append)
        # One base evaluation, then three simultaneous differences.
        assert len(probes) == 4
        assert_array_equal(np.sort(np.concatenate(probes)), np.arange(n))
        for columns in probes[1:]:
            assert np.all(np.diff(columns) >= 3)
        assert sparse.plan is plan
        assert_allclose(actual[0], expected[0], rtol=2e-8, atol=1e-11)
        initial = final


def test_radau_sparse_pivoting_and_missing_diagonal(native):
    # A scaled pair of oscillators forces off-diagonal pivots. Include
    # structural zeros and an entirely constant row and column.
    n = 33
    rows = [[i ^ 1] for i in range(n - 1)] + [[]]
    sparse = AdaptiveIntegrator(
        "Radau", .05, 1e-9, 1e-12, native).with_dependencies(rows)
    assert sparse.plan.sparse and sparse.plan.colors == 1
    y = np.zeros(n)
    y[1::2] = 1.

    def rate(t, state):
        result = np.ones(n)
        result[:-1:2] = 1e5 * state[1::2]
        result[1::2] = -1e-5 * state[:-1:2]
        return result

    final = sparse(rate, 0., y, 1.)
    assert_allclose(final[:-1:2], 1e5 * np.sin(1.), rtol=1e-9)
    assert_allclose(final[1::2], np.cos(1.), rtol=1e-9)
    assert_allclose(final[-1], 1., rtol=1e-12)


def test_radau_contact_coloring_changes_without_replacing_lu_pattern(native):
    rows = [[0], [1], [2], [0, 3]] + [[j] for j in range(4, 32)]
    gates = [(0, (x, 0., 0.), 1., (3,), (0,)) for x in (-3., 3.)]
    solver = AdaptiveIntegrator(
        "Radau", .01, 1e-8, 1e-11, native).with_dependencies(rows, gates)

    def rate(t, state):
        f = -state
        f[3] += max(0., 1. - abs(abs(state[0]) - 3.))
        return f

    for x, colors in ((10., 1), (3.5, 2), (-3.5, 2), (1.9999, 2), (0., 1)):
        y = np.zeros(32)
        y[0], y[3] = x, 1.
        dense = replace(solver, plan=None)
        assert_allclose(solver(rate, 0., y, .02),
                        dense(rate, 0., y, .02), atol=1e-12)
        assert solver.plan.colors == colors
        assert solver.plan.nnz == 33


def test_radau_plan_bounds_and_constant_system(native):
    dense = AdaptiveIntegrator("Radau", .1, 1e-6, 1e-9, native)
    assert dense.with_dependencies([[0, 1], [0, 1]]) is dense
    with pytest.raises(ValueError, match="dependency"):
        native.RadauPlan([[2], []])
    with pytest.raises(ValueError, match="dimension"):
        dense.with_dependencies([[], []])(lambda t, y: y, 0., np.ones(1), .2)
    constant = dense.with_dependencies([[]] * 128)
    assert constant.plan.sparse and constant.plan.nnz == constant.plan.colors == 0
    assert_allclose(constant(lambda t, y: np.ones_like(y),
                    0., np.zeros(128), .25), .25)
