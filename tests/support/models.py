"""Load generated models and check their equation and solution formats."""

import inspect
import runpy

import numpy as np
import sympy as sp

from src.python_modelica import ProjectStore
from src.python_modelica.simulations import runner
from src.python_modelica.simulations.solver import SympyPhiscalSolver


def load_model(tmp_path, diagram, project="project"):
    ProjectStore(tmp_path).create("", project, diagram)
    module = runpy.run_path(
        str(tmp_path / project / "diagram_to_sympy_physical.py"))
    return module["DiagramToSympyPhysical"]()


def generate(model):
    assert not inspect.signature(model.generate).parameters
    result = model.generate()
    assert isinstance(result, tuple)
    dae, auxiliary = result
    assert isinstance(dae, list) and isinstance(auxiliary, list)
    assert all(isinstance(eq, sp.Equality) for eq in dae + auxiliary)
    definitions = {eq.lhs: eq.rhs for eq in auxiliary}
    assert len(definitions) == len(auxiliary)
    assert all(not eq.has(*definitions) for eq in dae)
    assert all(not rhs.has(*definitions) for rhs in definitions.values())
    return dae, definitions


def solve(model, settings):
    result = SympyPhiscalSolver().solve(model.generate(), settings, model.parameters)
    return _check_solution(result)


def inspect_solution(model, settings):
    """Inspect internal equation results in physics tests without publishing them."""
    result = SympyPhiscalSolver()._solve(
        model.generate(), settings, model.parameters, logged=None)
    return _check_solution(result)


def inspect_steps(folder):
    """Inspect the same internal variables on the generated model, without an NPZ."""
    simulator = runner._load_simulator(folder)
    return runner._sample(simulator, simulator._computed_names)


def _check_solution(result):
    assert isinstance(result.time, np.ndarray)
    for values in result.variables.values():
        assert isinstance(
            values, np.ndarray) and values.shape == result.time.shape
        assert np.isfinite(values).all()
    return result
