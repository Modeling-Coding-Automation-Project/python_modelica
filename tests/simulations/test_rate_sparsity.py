"""Structural dependencies of the scalar Radau stages."""

from unittest.mock import patch

import pytest
import sympy as sp

from src.python_modelica.codegen import load_script
from src.python_modelica.simulations import solver
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit, series
from tests.support.models import load_model


def test_network_inputs_and_inactive_branches_are_included():
    t = sp.Symbol("t", real=True)
    x, y, z, w = states = [sp.Function(name)(t) for name in "xyzw"]
    # The first two unknowns share a balance whose coefficient vanishes at
    # x=0. The third belongs to a different subsystem in a permuted row.
    matrix = sp.Matrix([[1, x**2, 0], [0, 0, 1], [-1, 2, 0]])
    network = tuple(matrix), (y, w, sp.S.One)
    a, b, c = [solver._GapAt(solver._NETWORK, i) for i in range(3)]
    rates = [a, b + z, c, sp.Piecewise((y, z > 0), (x, True))]
    assert solver._rate_dependencies(states, rates, (), network) == (
        ((0, 1), (0, 1, 2), (3,), (0, 1, 2)),
    )
    # A common branch influenced by every state has a dense inverse response.
    assert solver._rate_dependencies(
        states, [a] * 4, (), ((sp.S.One,), (sum(states),))) == (None,)


def test_direct_and_generated_multirate_use_group_local_indices(tmp_path):
    data = circuit("Pulse1", "C1", "Rheat1", "Mass1", "GND1", wires=[
        ("Pulse1.p", "Rheat1.p"), ("Rheat1.n", "C1.p"), ("C1.n", "Pulse1.n"),
        ("Pulse1.n", "GND1.p"), ("Rheat1.heatPort", "Mass1.p"),
    ])
    data["blocks"][2]["parameters"].update(R=100, delaySteps=0, tau=.01)
    data["settings"].update(solver="radau", simulation_mode="cpp",
                            domain_time_steps={"electrical": .002, "thermal": .003})
    model = load_model(tmp_path, data)
    generated = load_script(solver.generate_simulator(
        tmp_path / "project"))["SympyPhysicalSimulator"]
    # Inspect the in-memory simulator before stepping or compiling native code.
    with patch("src.python_modelica.simulations.cpp.standalone_integrator", return_value=None), \
            patch.object(solver, "record", lambda simulator: simulator):
        direct = solver.SympyPhiscalSolver().solve(
            model.generate(), SimulationSettings(**data["settings"]), model.parameters)
    for sim in (direct, generated):
        assert sim.state_names == ("C1_v", "Mass1_T", "Rheat1_filtered")
        assert sim.rate_groups == ((0, 2), (1,))
        # The thermal rate reads held electrical power, so it has no local columns.
        assert sim._rate_dependencies == (((0,), (0, 1)), ((),))


@pytest.mark.parametrize("method, mode", [
    ("radau", "cpp"), ("rk45", "cpp"), ("rk4", "cpp"), ("radau", "normal"),
])
def test_ungrouped_dependencies_only_generated_for_native_radau(tmp_path, method, mode):
    data = series("L1", "R1", "C1")
    data["settings"].update(solver=method, simulation_mode=mode)
    load_model(tmp_path, data)
    sim = load_script(solver.generate_simulator(
        tmp_path / "project"))["SympyPhysicalSimulator"]
    if (method, mode) == ("radau", "cpp"):
        assert sim._rate_dependencies == (((1,), (0, 1)),)
    else:
        assert "_rate_dependencies" not in vars(sim)
