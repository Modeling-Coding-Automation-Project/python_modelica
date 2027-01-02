"""Variable integration stays inside the project's output and control intervals."""

from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from numpy.testing import assert_allclose
import pytest
from scipy.integrate import solve_ivp

from src.python_modelica.blocks.electrical import validate_diagram
from src.python_modelica.simulations.runner import run
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit, series
from tests.support.models import load_model, solve


@pytest.mark.parametrize("key", ["max_step", "rtol", "atol", "output_interval"])
@pytest.mark.parametrize("value", [0, -1, True, None, "1e-6", np.nan, np.inf])
def test_adaptive_options_require_positive_finite_numbers(key, value):
    data = circuit()
    data["settings"].update(solver="rk45", **{key: value})
    with pytest.raises(ValueError, match=key):
        validate_diagram(data)


@pytest.mark.parametrize("method", ["RK45", "Radau"])
def test_adaptive_rc_with_partial_interval_in_direct_and_generated_solvers(tmp_path, method):
    diagram = series("R1", "C1")
    options = dict(max_step=.003, rtol=2e-9, atol=3e-12)
    diagram["settings"].update(
        time_step=.02, end_time=.055, solver=method.lower(), **options)
    model = load_model(tmp_path, diagram)
    settings = SimulationSettings.from_json(tmp_path / "project/diagram.json")
    with patch("scipy.integrate.solve_ivp", wraps=solve_ivp) as integrate:
        direct = solve(model, settings)
        generated = run(tmp_path / "project")
    assert integrate.call_count == 6
    for call in integrate.call_args_list:
        assert call.kwargs["method"] == method
        assert {key: call.kwargs[key] for key in options} == options
    for result in direct, generated:
        assert_allclose(result.time, [0, .02, .04, .055])
        expected = 12 * (1 - np.exp(-result.time / .01))
        assert_allclose(result.variables["C1_v"], expected, rtol=1e-8)
        assert_allclose(result.variables["R1_i"],
                        (12 - expected) / 100, atol=1e-9)


@pytest.mark.parametrize("method", ["rk45", "radau"])
def test_controller_writes_once_per_period_with_variable_internal_steps(tmp_path, method):
    diagram = series("L1")
    diagram["blocks"][0]["controller"] = {"write": ["V"]}
    diagram["controller_code"] = "self.count = getattr(self, 'count', 0) + 1\nV1_V = self.count"
    diagram["settings"].update(time_step=.01, controller_time_step=.02, end_time=.045,
                               solver=method, max_step=.001)
    load_model(tmp_path, diagram)
    run(tmp_path / "project")
    with np.load(tmp_path / "project/result.npz", allow_pickle=False) as result:
        assert_allclose(result["time"], [0, .01, .02, .03, .04, .045])
        assert_allclose(result["V1_V"], [1, 1, 2, 2, 3, 3])
        assert_allclose(result["L1_i"], [0, 1, 2, 4, 6, 7.5])


@pytest.mark.parametrize("method", ["rk45", "radau"])
def test_body_falls_on_same_output_grid_as_circuit(tmp_path, method):
    diagram = series("R1", "C1")
    diagram["blocks"].extend(circuit("Body1")["blocks"])
    diagram["settings"].update(time_step=.01, end_time=.025, solver=method)
    model = load_model(tmp_path, diagram)
    settings = SimulationSettings(**diagram["settings"])
    for result in solve(model, settings), run(tmp_path / "project"):
        assert_allclose(result.time, [0, .01, .02, .025])
        assert_allclose(
            result.variables["Body1_z"], -.5 * settings.gravity * result.time**2)
        assert_allclose(
            result.variables["Body1_vz"], -settings.gravity * result.time)
        assert_allclose(
            result.variables["C1_v"], 12 * (1 - np.exp(-result.time / .01)), rtol=1e-6)


def test_adaptive_failure_does_not_publish_incomplete_archive(tmp_path):
    diagram = series("R1", "C1")
    diagram["settings"].update(solver="rk45", end_time=.001)
    load_model(tmp_path, diagram)
    failure = SimpleNamespace(success=False, message="No convergence")
    with patch("scipy.integrate.solve_ivp", return_value=failure), pytest.raises(ValueError, match="No convergence"):
        run(tmp_path / "project")
    assert not (tmp_path / "project/result.npz").exists()
