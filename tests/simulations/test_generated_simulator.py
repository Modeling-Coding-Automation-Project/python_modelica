"""Check generated electrical models and the shared numerical runtime."""

import ast
import os
import runpy
import subprocess
import sys
from unittest.mock import patch

import pytest
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from src.python_modelica.blocks import diode
from src.python_modelica.simulations import simulator, solver
from src.python_modelica.simulations.runner import project_signature
from src.python_modelica.simulations.settings import DEFAULT_SETTINGS
from src.python_modelica.simulations.solver import NonExplicitSystemError, SimulationSettings
from tests import ROOT
from tests.support.circuits import series
from tests.support.models import load_model, solve


def generate(tmp_path, diagram):
    project = tmp_path / "回路 A"
    model = load_model(tmp_path, diagram, project.name)
    subprocess.run([sys.executable, "-X", "utf8", "src/solve_sympy_physical.py", project],
                   cwd=ROOT, check=True, timeout=30)

    # Only the generated file moves. The shared src package stays importable.
    detached = tmp_path / "detached"
    detached.mkdir()
    script = project / "sympy_physical_simulator.py"
    script = script.rename(detached / script.name)
    generated = runpy.run_path(str(script))
    cls = generated["SympyPhysicalSimulator"]
    assert "step" not in vars(
        cls) and cls.step.__module__ == simulator.__name__

    imports = set()
    for node in ast.walk(ast.parse(script.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imports.add(node.module or "")
    shared = {simulator.__name__}
    if any(block["type"] in ("Diode", "IdealDiode") for block in diagram["blocks"]):
        shared.add(diode.__name__)
    standard = sys.stdlib_module_names | {"numpy"}
    assert {name for name in imports if name.split(
        ".")[0] not in standard} == shared
    return model, cls()


@pytest.mark.parametrize("method", ["euler", "rk4"])
def test_rc_step_with_live_resistance_and_short_final_step(tmp_path, method):
    diagram = series("R1", "C1")
    diagram["settings"] = {"time_step": 0.001,
                           "end_time": 0.0025, "solver": method}
    diagram["blocks"][-1]["initial"] = {"v": 1.5, "i": 0}
    _, sim = generate(tmp_path, diagram)
    assert not hasattr(sim, "solver")
    assert (sim.time, sim.time_step, sim.end_time) == (0, 0.001, 0.0025)
    assert (sim.V1_V, sim.R1_R, sim.C1_C, sim.C1_v) == (12, 100, 1e-4, 1.5)
    assert_allclose(sim.R1_i, (12 - 1.5) / 100)

    voltage = 1.5
    for time, resistance in [(0.001, 100), (0.002, 80), (0.0025, 80)]:
        sim.R1_R = resistance
        z = (time - sim.time) / (resistance * 1e-4)
        decay = 1 - z
        if method == "rk4":
            decay += z**2 / 2 - z**3 / 6 + z**4 / 24
        voltage = 12 + (voltage - 12) * decay
        assert sim.step() is True
        assert_allclose([sim.time, sim.C1_v, sim.R1_i], [
                        time, voltage, (12 - voltage) / resistance])
    assert sim.step() is False
    assert sim.time == sim.end_time
    assert_allclose(sim.C1_v, voltage)


def test_diode_rc_matches_solver_across_linearization_limit(tmp_path):
    diagram = series("D1", "R1", "C1")
    diagram["settings"] = {"time_step": 0.001,
                           "end_time": 0.012, "solver": "rk4"}
    part = next(
        block for block in diagram["blocks"] if block["type"] == "Diode")
    part["parameters"]["Maxexp"] = 11
    model, sim = generate(tmp_path, diagram)
    expected = solve(model, SimulationSettings(**diagram["settings"]))
    assert sim.D1_v > sim.D1_Vt * sim.D1_Maxexp
    for index, time in enumerate(expected.time):
        if index:
            assert sim.step() is True
        assert_allclose(sim.time, time)
        for name, values in expected.variables.items():
            assert_allclose(getattr(sim, name),
                            values[index], atol=1e-10, err_msg=name)
    assert sim.D1_v < sim.D1_Vt * sim.D1_Maxexp
    assert sim.step() is False


def test_ideal_diode_checks_changes_to_voltage_clamp(tmp_path):
    _, sim = generate(tmp_path, series("Did1", "R1"))
    assert_allclose([sim.Did1_i, sim.Did1_v], [0.12, 0], atol=1e-12)
    sim.R1_R, sim.V1_V = 0, -12
    assert sim.step()
    assert_allclose([sim.Did1_i, sim.Did1_v], [0, -12], atol=1e-12)
    # A clamp at zero leaves the current undetermined.
    sim.V1_V = 0
    with pytest.raises(ValueError, match="理想ダイオード"):
        sim.step()


def test_generated_run_delegates_to_shared_runner(tmp_path, monkeypatch):
    project = tmp_path / "回路 A"
    ProjectStore(tmp_path).create("", project.name, series("R1"))
    monkeypatch.delenv("OPENBLAS_NUM_THREADS", raising=False)
    with patch("src.python_modelica.simulations.runner.run", autospec=True) as shared_run:
        run = runpy.run_path(str(project / "run.py"))["run"]
        assert "OPENBLAS_NUM_THREADS" not in os.environ
        shared_run.assert_not_called()
        assert run() is shared_run.return_value
        shared_run.assert_called_once_with(project)


@pytest.mark.parametrize("mode, expected_numba", [("normal", "0"), ("numba", "1"), ("cpp", "0")])
def test_generated_main_overrides_inherited_numba_flag(tmp_path, monkeypatch, mode, expected_numba):
    project = tmp_path / "project"
    diagram = series("R1")
    diagram["settings"]["simulation_mode"] = mode
    ProjectStore(tmp_path).create("", project.name, diagram)
    assert SimulationSettings.from_json(
        project / "diagram.json").simulation_mode == mode
    monkeypatch.setenv("PYTHON_MODELICA_NUMBA",
                       "0" if expected_numba == "1" else "1")
    monkeypatch.setenv("OPENBLAS_NUM_THREADS", "3")
    with patch("src.python_modelica.simulations.runner.main", autospec=True) as main:
        runpy.run_path(str(project / "run.py"), run_name="__main__")
        main.assert_called_once_with(project)
    assert os.environ["PYTHON_MODELICA_NUMBA"] == expected_numba
    assert os.environ["OPENBLAS_NUM_THREADS"] == "3"


def test_standalone_scripts_set_openblas_before_first_numpy_import(tmp_path, monkeypatch):
    ProjectStore(tmp_path).create("", "project", series("R1"))
    folder = tmp_path / "project"
    solver.generate_simulator(folder)
    monkeypatch.delenv("OPENBLAS_NUM_THREADS", raising=False)
    # A settings import may itself load NumPy. Check the first import in a fresh interpreter.
    probe = """
import os, runpy, sys
def observe(event, args):
    if event == "import" and args[0] == "numpy":
        print("OpenBLAS=" + os.environ["OPENBLAS_NUM_THREADS"])
sys.addaudithook(observe)
runpy.run_path(sys.argv[1], run_name="__main__")
"""
    for script in ("run.py", "sympy_physical_simulator.py"):
        result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", probe, script],
                                cwd=folder, check=True, stdout=subprocess.PIPE)
        assert b"OpenBLAS=1" in result.stdout.splitlines()


@pytest.mark.parametrize("loads", [("R1",), ("R1", "C1"), ("L1", "C1")], ids=["dc", "rc", "lc"])
def test_shared_runner_matches_solve_for_zero_one_and_two_states(tmp_path, loads):
    diagram = series(*loads)
    diagram["settings"] = {"time_step": 1e-4,
                           "end_time": 2.5e-4, "solver": "rk4"}
    model = load_model(tmp_path, diagram)
    expected = solve(model, SimulationSettings(**diagram["settings"]))
    run = runpy.run_path(str(tmp_path / "project/run.py"))["run"]
    actual = run()
    assert_allclose(actual.time, expected.time)
    assert actual.variables.keys() == expected.variables.keys()
    for name, values in expected.variables.items():
        assert_allclose(actual.variables[name],
                        values, atol=1e-10, err_msg=name)


def test_new_project_defaults_do_not_change_saved_model_signature(tmp_path, monkeypatch):
    store = ProjectStore(tmp_path)
    diagram = series("R1")
    store.create("", "explicit", diagram)
    explicit = project_signature(tmp_path / "explicit")
    monkeypatch.setitem(DEFAULT_SETTINGS, "time_step", 1e-5)
    assert project_signature(tmp_path / "explicit") == explicit


def test_runner_regenerates_changed_method_and_reuses_the_current_file(tmp_path, monkeypatch):
    store = ProjectStore(tmp_path)
    diagram = series("R1", "C1")
    diagram["settings"] = {"time_step": 0.001,
                           "end_time": 0.001, "solver": "euler"}
    saved = store.create("", "rc", diagram)
    folder = tmp_path / "rc"
    path = folder / "sympy_physical_simulator.py"
    run = runpy.run_path(str(folder / "run.py"))["run"]
    assert_allclose(run().variables["C1_v"], [0, 1.2])
    euler = runpy.run_path(str(path))["SympyPhysicalSimulator"]

    diagram["settings"]["solver"] = "rk4"
    store.save(**saved)
    expected = run().variables["C1_v"]
    assert_allclose(expected, [0, 1.14195])
    rk4 = runpy.run_path(str(path))["SympyPhysicalSimulator"]
    assert euler.step is rk4.step
    # The previously generated class still uses its original integration method.
    original = euler()
    assert original.step() is True
    assert_allclose(original.C1_v, 1.2)
    monkeypatch.setattr(solver, "generate_simulator",
                        lambda *_: pytest.fail("unchanged model was regenerated"))
    assert_allclose(run().variables["C1_v"], expected)


def test_dc_and_zero_duration(tmp_path):
    diagram = series("R1")
    diagram["settings"] = {"time_step": 0.01, "end_time": 0, "solver": "rk4"}
    _, sim = generate(tmp_path, diagram)
    assert sim.time == 0 and sim.step() is False
    assert_allclose([sim.V1_i, sim.R1_v, sim.GND1_v], [-0.12, 12, 0])


def test_failed_generation_never_runs_the_previous_model(tmp_path):
    store = ProjectStore(tmp_path)
    diagram = series("R1")
    saved = store.create("", "dc", diagram)
    folder = tmp_path / "dc"
    run = runpy.run_path(str(folder / "run.py"))["run"]
    run()
    files = [folder / "result.npz", folder / "sympy_physical_simulator.py"]
    before = [file.read_bytes() for file in files]
    diagram["connections"].pop(0)  # Disconnect ground.
    store.save(**saved)
    with pytest.raises(NonExplicitSystemError, match="GND"):
        run()
    assert [file.read_bytes() for file in files] == before


def test_numerical_model_skips_symbolic_imports(tmp_path):
    diagram = series("D1", "R1", "C1")
    diagram["settings"] = {"time_step": 1e-4,
                           "end_time": 2e-4, "solver": "rk4"}
    ProjectStore(tmp_path).create("", "diode", diagram)
    folder = tmp_path / "diode"
    path = folder / "sympy_physical_simulator.py"
    runpy.run_path(str(folder / "run.py"))["run"]()

    # Import the numerical model in a fresh process, outside the repository.
    program = """
import runpy
import sys
model = runpy.run_path(sys.argv[1])['SympyPhysicalSimulator']()
assert model.step() and model.time == 1e-4
assert not {'flask', 'jinja2', 'sympy', 'scipy'}.intersection(sys.modules)
"""
    subprocess.run([sys.executable, "-I", "-B", "-c", program, path],
                   cwd=tmp_path, check=True, timeout=15)
