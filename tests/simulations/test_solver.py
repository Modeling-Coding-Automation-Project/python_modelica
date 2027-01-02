"""Numerical checks using equations from saved electrical diagrams."""

import runpy
import subprocess
import sys

import numpy as np
import pytest
import sympy as sp
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from src.python_modelica.simulations.runner import run
from src.python_modelica.simulations.solver import (
    NonExplicitSystemError, SimulationSettings, SympyPhiscalSolver,
)
from tests.support.circuits import circuit, series
from tests.support.models import load_model, solve


def test_saved_runner_uses_its_own_project_and_latest_settings(tmp_path):
    store = ProjectStore(tmp_path)
    (tmp_path / "lab").mkdir()
    diagram = series("R1", "C1")
    diagram["settings"] = {"time_step": 0.001,
                           "end_time": 0.002, "solver": "euler"}
    project = store.create("lab", "回路 A", diagram)
    runner = tmp_path / "lab/回路 A/run.py"
    # Run in isolation, outside both the project and repository directories.
    output = subprocess.check_output(
        [sys.executable, "-I", "-B", "-X", "utf8", runner], cwd=tmp_path, encoding="utf-8", timeout=20)
    assert "0.002 s" in output and "計算点数 3" in output
    assert "C1_v = 2.28" in output
    archive = runner.with_name("result.npz")
    with np.load(archive, allow_pickle=False) as saved:
        assert_allclose(saved["time"], [0, 0.001, 0.002])
        assert_allclose(saved["C1_v"], [0, 1.2, 2.28])
    assert not (tmp_path / "result.npz").exists()

    run = runpy.run_path(str(runner))["run"]
    assert_allclose(run().variables["C1_v"], [0, 1.2, 2.28])
    diagram["settings"]["end_time"] = 0.001
    diagram["blocks"][-1]["initial"] = {"v": 2, "i": 0}
    store.save(**project)
    result = run()
    assert_allclose(result.time, [0, 0.001])
    assert_allclose(result.variables["C1_v"], [2, 3])
    with np.load(archive, allow_pickle=False) as saved:
        assert set(saved.files) == {"time", *result.variables}
        assert_allclose(saved["time"], result.time)
        for name, values in result.variables.items():
            assert_allclose(saved[name], values)


def test_failed_archive_write_preserves_previous_result(tmp_path, monkeypatch):
    model = load_model(tmp_path, series("R1"))
    result = solve(model, SimulationSettings(end_time=0))
    archive = tmp_path / "result.npz"
    result.save_npz(archive)
    original = archive.read_bytes()

    def fail_write(path, **arrays):
        path.write_bytes(b"incomplete")
        raise OSError("disk full")

    monkeypatch.setattr(np, "savez_compressed", fail_write)
    with pytest.raises(OSError, match="disk full"):
        result.save_npz(archive)
    assert archive.read_bytes() == original


@pytest.mark.parametrize("solver", ["rk4", "euler"])
def test_rc_with_changed_resistance_and_partial_last_step(tmp_path, solver):
    diagram = series("R1", "C1")
    diagram["settings"] = {"time_step": 0.0002,
                           "end_time": 0.0021, "solver": solver}
    diagram["blocks"][-1]["initial"] = {"v": 1.5, "i": 0}
    model = load_model(tmp_path, diagram)
    model.parameters.R1.R = 80
    settings = SimulationSettings.from_json(tmp_path / "project/diagram.json")
    result = solve(model, settings)
    t = np.append(np.arange(11) * 0.0002, 0.0021)
    assert_allclose(result.time, t)
    tau = 80 * 0.0001
    if solver == "rk4":
        decay = np.exp(-t / tau)
    else:
        decay = np.cumprod(1 - np.diff(t, prepend=0) / tau)
    v = result.variables
    assert_allclose(v["C1_v"], 12 + (1.5 - 12) * decay, atol=2e-8, rtol=0)
    assert_allclose(v["R1_i"], (12 - v["C1_v"]) / 80)
    assert_allclose(v["C1_i"], v["R1_i"])
    assert_allclose(v["V1_v"], 12)
    assert_allclose(v["R1_v"] + v["C1_v"], v["V1_v"])
    assert "u0" not in v and "u2" not in v


@pytest.mark.parametrize("duration, samples", [(0, 1), (0.0001, 41)])
def test_rl_initial_current_and_decay(tmp_path, duration, samples):
    model = load_model(tmp_path, series("R1", "L1"))
    model.parameters.L1.i = 0.02
    settings = SimulationSettings(
        time_step=2.5e-6, end_time=duration, solver="rk4")
    result = solve(model, settings)
    assert_allclose(result.time, np.linspace(0, duration, samples))
    current = 0.12 + (0.02 - 0.12) * np.exp(-result.time * 100 / 0.01)
    assert_allclose(result.variables["L1_i"], current)
    assert_allclose(result.variables["L1_v"], 12 - 100 * current)


def test_lc_coupled_states(tmp_path):
    model = load_model(tmp_path, series("L1", "C1"))
    settings = SimulationSettings(time_step=2e-5, end_time=0.005, solver="rk4")
    result = solve(model, settings)
    phase = result.time / np.sqrt(0.01 * 0.0001)
    assert_allclose(result.variables["C1_v"],
                    12 * (1 - np.cos(phase)), atol=1e-7)
    assert_allclose(result.variables["L1_i"], 1.2 * np.sin(phase), atol=1e-8)


def test_diode_rc_current_voltage_and_both_diode_branches(tmp_path):
    model = load_model(tmp_path, series("D1", "R1", "C1"))
    diode = model.parameters.D1
    # Charging takes the diode across the linearization boundary.
    diode.Maxexp = 11
    settings = SimulationSettings(
        time_step=0.0005, end_time=0.012, solver="rk4")
    v = solve(model, settings).variables
    assert np.all(np.diff(v["C1_v"]) > 0)
    assert_allclose(v["D1_i"], -v["V1_i"])
    assert_allclose(v["D1_i"], v["R1_i"])
    assert_allclose(v["D1_i"], v["C1_i"])
    assert_allclose(v["R1_v"], 100 * v["R1_i"])
    assert_allclose(v["D1_v"] + v["R1_v"] + v["C1_v"], 12)
    z = v["D1_v"] / diode.Vt
    assert z[0] > diode.Maxexp > z[-1]
    limited = np.minimum(z, diode.Maxexp)
    exponential = np.exp(limited) * (1 + z - limited)
    expected = diode.Ids * (exponential - 1) + v["D1_v"] / diode.R
    assert_allclose(v["D1_i"], expected, rtol=1e-6, atol=1e-9)


def test_ideal_diode_half_wave_rectification(tmp_path):
    diagram = series("Did1", "R1", source="Vac1")
    diagram["settings"] = {"time_step": 0.001,
                           "end_time": 0.02, "solver": "rk4"}
    diagram["blocks"][0]["parameters"].update(f=50, V=12)
    model = load_model(tmp_path, diagram)
    for result in (solve(model, SimulationSettings(**diagram["settings"])), run(tmp_path / "project")):
        v = result.variables
        source = 12 * np.sin(2 * np.pi * 50 * result.time)
        assert_allclose(v["Did1_i"], np.maximum(source, 0) / 100, atol=1e-12)
        assert_allclose(v["Did1_v"], np.minimum(source, 0), atol=1e-12)
        assert_allclose(v["Did1_i"], v["R1_i"], atol=1e-12)


@pytest.mark.parametrize("voltage", [0, 12])
def test_ideal_diode_rejects_undetermined_or_inconsistent_clamp(tmp_path, voltage):
    diagram = series("Did1")
    diagram["blocks"][0]["parameters"]["V"] = voltage
    model = load_model(tmp_path, diagram)
    with pytest.raises(ValueError, match="理想ダイオード"):
        solve(model, SimulationSettings(end_time=0))
    with pytest.raises(ValueError, match="理想ダイオード"):
        run(tmp_path / "project")


def test_series_ideal_diodes_with_indeterminate_reverse_voltage_are_not_integrated(tmp_path):
    model = load_model(tmp_path, series("Did1", "Did2", "R1"))
    with pytest.raises(NonExplicitSystemError, match="理想ダイオード"):
        solve(model, SimulationSettings(end_time=0))


def test_opposed_ideal_diodes_clamp_both_polarities_and_release_between_rails(tmp_path):
    diagram = circuit("Vac1", "V1", "R1", "Did1", "Did2", "GND1", wires=[
        ("Vac1.n", "GND1.p"), ("V1.n", "GND1.p"), ("Vac1.p", "R1.p"),
        ("R1.n", "Did1.p"), ("Did1.n", "V1.p"), ("Did2.p",
                                                 "GND1.p"), ("Did2.n", "R1.n"),
    ])
    diagram["blocks"][0]["parameters"].update(V=20, f=50)
    diagram["settings"] = {"time_step": 0.001,
                           "end_time": 0.02, "solver": "rk4"}
    model = load_model(tmp_path, diagram)
    for result in (solve(model, SimulationSettings(**diagram["settings"])), run(tmp_path / "project")):
        source = 20 * np.sin(2 * np.pi * 50 * result.time)
        node = np.clip(source, 0, 12)
        v = result.variables
        assert_allclose(v["Did1_v"], node - 12, atol=1e-12)
        assert_allclose(v["Did2_v"], -node, atol=1e-12)
        assert_allclose(v["Did1_i"], np.maximum(
            source - 12, 0) / 100, atol=1e-12)
        assert_allclose(v["Did2_i"], np.maximum(-source, 0) / 100, atol=1e-12)


def test_independent_ideal_diodes_on_opposite_branches(tmp_path):
    diagram = circuit("V1", "GND1", "Did1", "Did2", "R1", "R2", wires=[
        ("V1.n", "GND1.p"), ("V1.p", "Did1.p"), ("V1.p", "Did2.n"),
        ("Did1.n", "R1.p"), ("Did2.p", "R2.p"), ("R1.n", "V1.n"), ("R2.n", "V1.n"),
    ])
    model = load_model(tmp_path, diagram)
    v = solve(model, SimulationSettings(end_time=0)).variables
    assert_allclose([v["Did1_i"], v["Did1_v"]], [[0.12], [0]], atol=1e-12)
    assert_allclose([v["Did2_i"], v["Did2_v"]], [[0], [-12]], atol=1e-12)


def test_static_dc(tmp_path):
    settings = SimulationSettings(
        time_step=0.001, end_time=0.002, solver="euler")
    dc = solve(load_model(tmp_path, series("R1")), settings)
    assert_allclose(dc.time, [0, 0.001, 0.002])
    assert_allclose(dc.variables["R1_i"], 0.12)
    assert_allclose(dc.variables["V1_i"], -0.12)


@pytest.mark.parametrize("source", ["I1", "Vac1", "Iac1"])
def test_source_and_resistor_share_voltage_and_balance_current(tmp_path, source):
    diagram = series("R1", source=source)
    settings = diagram["settings"] = {
        "time_step": 0.001, "end_time": 0.021, "solver": "rk4"}
    parameters = diagram["blocks"][0]["parameters"]
    parameters[source[0]] = 2.5
    if "ac" in source:
        parameters.update(f=50, phase=-0.3)
    model = load_model(tmp_path, diagram)
    for result in (solve(model, SimulationSettings(**settings)), run(tmp_path / "project")):
        signal = 2.5 * np.sin(2 * np.pi * 50 * result.time -
                              0.3) if "ac" in source else 2.5
        voltage = signal if source == "Vac1" else -100 * signal
        v = result.variables
        assert_allclose(v[f"{source}_v"], voltage)
        assert_allclose(v[f"{source}_i"], -voltage / 100)
        assert_allclose(v["R1_v"], voltage)
        assert_allclose(v["R1_i"], voltage / 100)


@pytest.mark.parametrize("source, load", [("Vac1", "L1"), ("Iac1", "C1")])
def test_rk4_evaluates_the_sine_at_each_stage(tmp_path, source, load):
    diagram = series(load, source=source)
    diagram["settings"] = {"time_step": 1e-4,
                           "end_time": 0.02105, "solver": "rk4"}
    diagram["blocks"][0]["parameters"].update(f=50, phase=0.4)
    load_model(tmp_path, diagram)
    result = run(tmp_path / "project")
    omega = 2 * np.pi * 50
    integral = (np.cos(0.4) - np.cos(omega * result.time + 0.4)) / omega
    if source == "Vac1":
        assert_allclose(result.variables["L1_i"], integral / 0.01, atol=1e-9)
    else:
        assert_allclose(result.variables["C1_v"], -integral / 1e-4, atol=1e-7)


@pytest.mark.parametrize("closed", [0, 1])
def test_switch_uses_on_resistance_and_off_conductance(tmp_path, closed):
    diagram = series("SW1", "R1")
    diagram["settings"] = {"time_step": 0.01, "end_time": 0, "solver": "euler"}
    switch = diagram["blocks"][2]["parameters"]
    switch.update(control=closed, Ron=0.2, Goff=1e-4)
    model = load_model(tmp_path, diagram)
    resistance = 0.2 if closed else 1e4
    current = 12 / (100 + resistance)
    for result in (solve(model, SimulationSettings(end_time=0)), run(tmp_path / "project")):
        assert_allclose(result.variables["SW1_i"], current)
        assert_allclose(result.variables["SW1_v"], current * resistance)
        assert_allclose(result.variables["R1_i"], current)


def test_switch_can_clamp_diode_voltage_without_dividing_by_zero(tmp_path):
    diagram = series("SW1", "D1")
    diagram["settings"] = {"time_step": 0.01,
                           "end_time": 0.02, "solver": "rk4"}
    diagram["blocks"][0]["parameters"]["V"] = 0.4
    diagram["blocks"][2]["parameters"].update(Ron=0, Goff=0, control=1)
    diagram["blocks"][2]["controller"] = {"write": ["control"]}
    load_model(tmp_path, diagram)
    path = tmp_path / "project"
    (path / "controller.py").write_text(
        "class Controller:\n    def step(self, time):\n        return time != 0.01\n")
    result = run(path)
    current = 1e-6 * np.expm1(10) + 0.4 / 1e8
    assert_allclose(result.variables["D1_v"], [0.4, 0, 0.4], atol=1e-12)
    assert_allclose(result.variables["SW1_i"], [
                    current, 0, current], atol=1e-12)


@pytest.mark.parametrize("grounded_elsewhere", [False, True])
def test_solver_rejects_floating_circuit(tmp_path, grounded_elsewhere):
    names = ["V1", "R1", "C1"]
    wires = [("V1.p", "R1.p"), ("R1.n", "C1.p"), ("C1.n", "V1.n")]
    if grounded_elsewhere:
        names.extend(["V2", "R2", "GND1"])
        wires.extend([("V2.p", "R2.p"), ("V2.n", "R2.n"), ("V2.n", "GND1.p")])
    model = load_model(tmp_path, circuit(*names, wires=wires))
    equations = model.generate()
    with pytest.raises(NonExplicitSystemError, match="グラウンド"):
        SympyPhiscalSolver().solve(equations, SimulationSettings(), model.parameters)


def test_shorted_resistor_still_has_a_free_node_potential(tmp_path):
    model = load_model(tmp_path, circuit("R1", wires=[("R1.p", "R1.n")]))
    equations = model.generate()
    for system in (equations, equations[0]):
        with pytest.raises(NonExplicitSystemError, match="グラウンド"):
            SympyPhiscalSolver().solve(system, SimulationSettings(), model.parameters)


def test_one_reference_equation_fixes_only_the_common_voltage_offset(tmp_path):
    circuit_data = circuit(
        "V1", "R1", wires=[("V1.p", "R1.p"), ("V1.n", "R1.n")])
    model = load_model(tmp_path, circuit_data)
    dae, auxiliary = model.generate()
    source = model.blocks["V1"]
    solver = SympyPhiscalSolver()
    settings = SimulationSettings(end_time=0)
    with pytest.raises(NonExplicitSystemError, match="グラウンド"):
        solver.solve((dae, auxiliary), settings, model.parameters)

    # Fixing a single potential in the equations is sufficient for uniqueness.
    for reference in (0, 5):
        constrained = [*dae, sp.Eq(source.n.v, reference)]
        result = solver._solve((constrained, auxiliary),
                               settings, model.parameters, logged=None)
        assert_allclose(result.variables["u0"], reference + 12)
        assert_allclose(result.variables["u1"], reference)
        assert_allclose(result.variables["R1_v"], 12)
        assert_allclose(result.variables["R1_i"], 0.12)


def test_undetermined_parallel_current(tmp_path):
    parallel = circuit("V1", "V2", "GND1", wires=[
        ("V1.p", "V2.p"), ("V1.n", "V2.n"), ("V1.n", "GND1.p"),
    ])
    model = load_model(tmp_path, parallel)
    assert issubclass(NonExplicitSystemError, ValueError)
    with pytest.raises(NonExplicitSystemError):
        solve(model, SimulationSettings())


def test_parallel_loads_preserve_capacitor_state(tmp_path):
    diagram = circuit("R1", "R2", "C1", "GND1", wires=[
        ("R1.p", "C1.p"), ("R2.p", "C1.p"), ("R1.n", "C1.n"), ("R2.n", "C1.n"),
        ("C1.n", "GND1.p"),
    ])
    model = load_model(tmp_path, diagram)
    model.parameters.C1.v = 3
    # Algebraic currents must obey the circuit at t=0.
    model.parameters.R2.i = 5
    result = solve(model, SimulationSettings(time_step=1e-5, end_time=0.001))
    expected = 3 * np.exp(-result.time / 0.005)
    assert_allclose(result.variables["C1_v"], expected)
    assert_allclose(result.variables["R2_i"], expected / 100)
    assert_allclose(result.variables["C1_i"], -expected / 50)


def test_missing_settings_rejected_by_settings_reader_and_runner(tmp_path):
    folder = tmp_path / "project"
    ProjectStore(tmp_path).create("", "project", series("R1"))
    path = folder / "diagram.json"
    path.write_text('{"version": 1, "blocks": [], "connections": []}')
    with pytest.raises(ValueError):
        SimulationSettings.from_json(path)
    with pytest.raises(ValueError, match="settings"):
        run(folder)
    assert not (folder / "result.npz").exists()


def test_series_rlc_with_diode_and_saved_default_settings(tmp_path):
    model = load_model(tmp_path, series("R1", "L1", "C1", "D1"))
    model.parameters.L1.L = 0.2
    model.parameters.C1.C = 0.002
    settings = SimulationSettings.from_json(tmp_path / "project/diagram.json")
    assert settings == SimulationSettings()
    result = solve(model, settings)
    assert_allclose(result.time, np.linspace(0, 1, 1001))
    v = result.variables
    assert set(v) == {
        f"{block}_{key}" for block in model.blocks for key in ("v", "i")}
    assert_allclose(v["GND1_v"], 0)
    assert_allclose(v["GND1_i"], 0)
    assert_allclose(v["L1_i"], v["D1_i"])
    assert_allclose(v["R1_v"] + v["L1_v"] + v["C1_v"] + v["D1_v"], 12)
    assert_allclose(v["D1_i"], 1e-6 * np.expm1(v["D1_v"] / 0.04) + v["D1_v"] / 1e8,
                    atol=1e-14)
    assert 11 < v["C1_v"][-1] < 12


def test_diode_voltage_fixed_by_zero_series_resistance(tmp_path):
    model = load_model(tmp_path, series("D1", "R1", "C1"))
    model.parameters.R1.R = 0
    # exp(100 / 0.04) would overflow on the inactive branch.
    model.parameters.V1.V = 100
    result = solve(model, SimulationSettings(end_time=0))
    assert_allclose(result.variables["D1_v"], 100)
    assert_allclose(result.variables["D1_i"],
                    1e-6 * np.exp(15) * (1 + 2500 - 15))


@pytest.mark.parametrize("voltage", [0, 12])
def test_shorted_source_is_not_explicit(tmp_path, voltage):
    short = circuit("V1", "GND1", wires=[("V1.p", "V1.n"), ("V1.n", "GND1.p")])
    model = load_model(tmp_path, short)
    model.parameters.V1.V = voltage
    with pytest.raises(NonExplicitSystemError):
        solve(model, SimulationSettings())


def test_coupled_implicit_diodes_are_not_integrated(tmp_path):
    model = load_model(tmp_path, series("D1", "D2", "R1", "C1"))
    with pytest.raises(NonExplicitSystemError):
        solve(model, SimulationSettings())


def test_explicit_dae_only_and_validation(tmp_path):
    model = load_model(tmp_path, series("R1", "C1"))
    dae, _ = model.generate()
    settings = SimulationSettings(time_step=0.01, end_time=0.07)
    result = SympyPhiscalSolver().solve(dae, settings, model.parameters)
    assert len(result.time) == 8 and result.time[-1] == 0.07
    assert set(result.variables) == {"C1_v"}
    model.parameters.C1.C = -1
    with pytest.raises(ValueError):
        solve(model, settings)
    for options in ({"time_step": 0}, {"end_time": -1}, {"solver": "unknown"}):
        with pytest.raises(ValueError):
            SimulationSettings(**options)
