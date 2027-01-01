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
from tests.support.circuits import series
from tests.support.models import load_model, solve

pytest.importorskip("pybind11")
pytestmark = pytest.mark.skipif(not shutil.which("cmake"), reason="CMake is optional")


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
    assert_allclose(result.time, np.r_[np.arange(18)*.003, .053])
    assert_allclose(result.variables["C1_v"], 12 * (1 - np.exp(-result.time / .01)), rtol=1e-8)


@pytest.mark.parametrize("method", ["RK45", "Radau"])
def test_adaptive_steps_tolerance_and_interpolation(native, method):
    # The callback sees individual trial states, including rejected stages.
    # Both methods solve the same ODE with arbitrary state dimension.
    calls = []

    def rate(t, y):
        calls.append(t)
        return np.array([y[1], -y[0], -20*y[2]])

    y = np.array([1., 0., 1.])
    end = 8.125
    times = np.linspace(0, end, 302)
    solver = AdaptiveIntegrator(method, .23, 1e-9, 1e-11, native)
    expected = np.column_stack((np.cos(times), -np.sin(times), np.exp(-20*times)))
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
        transfer = .04*y[0] - 1e4*y[1]*y[2]
        reaction = 3e7*y[1]**2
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
        assert_allclose(result.variables["L1_i"], .2*(ticks//10*3 + np.minimum(ticks % 10, 3)), atol=1e-12)
