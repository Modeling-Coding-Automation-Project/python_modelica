"""Pulse and triangle sources, event timing, and the three-terminal gate-controlled MOSFET."""

import runpy

import numpy as np
from numpy.testing import assert_allclose
import pytest
import sympy as sp

from src.python_modelica.simulations import runner
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit, series
from tests.support.models import load_model, solve


def compare_solvers(tmp_path, data):
    model = load_model(tmp_path, data)
    direct = solve(model, SimulationSettings(**data["settings"]))
    generated = runner.run(tmp_path / "project")
    assert_allclose(generated.time, direct.time)
    assert generated.variables.keys() == direct.variables.keys()
    for key in generated.variables:
        assert_allclose(
            generated.variables[key], direct.variables[key], atol=1e-10, err_msg=key)
    return model, generated


@pytest.mark.parametrize("duty", [0, 0.1, 0.3, 0.5, 1])
def test_pulse_voltage_across_resistor_including_exact_edges(tmp_path, duty):
    data = series("R1", source="Pulse1")
    data["settings"]["end_time"] = 0.3
    data["blocks"][0]["parameters"] = dict(V=8, f=100, duty=duty)
    model, result = compare_solvers(tmp_path, data)
    expected = np.where(np.arange(301) % 10 < round(10 * duty), 8, 0)
    assert_allclose(result.variables["Pulse1_v"], expected)
    assert_allclose(result.variables["R1_i"], expected / 100)
    assert_allclose(result.variables["Pulse1_i"], -expected / 100)
    source = model.components.Pulse1
    law = source.law()[1].xreplace(model.parameter_values)
    assert law.subs(model.t, sp.Rational(1, 100)) == expected[10]
    assert law.subs(model.t, sp.Rational(3, 1000)) == expected[3]


@pytest.mark.parametrize("method", ["euler", "rk4", "rk45", "radau"])
@pytest.mark.parametrize("step", [0.001, 0.01, 0.023])
def test_pulse_edges_split_integration_without_adding_output_samples(tmp_path, method, step):
    # i(t) = integral of pulse voltage / L. Includes the rounded boundary
    # 0.29 * 100 < 29 and intervals spanning several edges or entire periods.
    data = series("L1", source="Pulse1")
    data["settings"] = dict(time_step=step, solver=method, end_time=0.3025)
    data["blocks"][0]["parameters"] = dict(V=2, f=100, duty=0.35)
    _, result = compare_solvers(tmp_path, data)
    assert len(result.time) == int(np.ceil(0.3025 / step)) + 1
    assert result.time[-1] == 0.3025
    ticks = np.rint(result.time * 10000).astype(int)
    on_time = (ticks // 100 * 35 + np.minimum(ticks % 100, 35)) / 10000
    assert_allclose(result.variables["L1_i"], 2 * on_time / 0.01, atol=1e-10)


def test_triangle_voltage_and_capacitor_current_at_turns(tmp_path):
    data = series("C1", source="Triangle1")
    data["settings"].update(time_step=0.00125, end_time=0.3)
    data["blocks"][0]["parameters"] = dict(Vmin=-2, Vmax=6, f=100)
    model, result = compare_solvers(tmp_path, data)
    ticks = np.arange(241) % 8
    voltage = np.array([-2, 0, 2, 4, 6, 4, 2, 0])[ticks]
    assert_allclose(result.variables["Triangle1_v"], voltage, atol=1e-12)
    assert_allclose(result.variables["C1_v"], voltage, atol=1e-12)
    # C * dV/dt, taking the right-hand slope at each turn.
    assert_allclose(result.variables["Triangle1_i"],
                    np.where(ticks < 4, -0.16, 0.16))
    law = model.components.Triangle1.law()[1].xreplace(model.parameter_values)
    for tick in range(9):
        time = sp.Rational(tick, 800)
        assert law.subs(model.t, time) == law.rewrite(
            sp.Piecewise).subs(model.t, time) == voltage[tick]


@pytest.mark.parametrize("method", ["rk4", "rk45", "radau"])
def test_triangle_turns_and_pulse_edges_inside_one_step(tmp_path, method):
    data = circuit("Triangle1", "Pulse1", "L1", "GND1", wires=[
        ("Triangle1.p", "Pulse1.n"), ("Pulse1.p", "L1.p"),
        ("L1.n", "Triangle1.n"), ("Triangle1.n", "GND1.p"),
    ])
    data["blocks"][1]["parameters"].update(V=2, duty=0.25)
    data["settings"] = dict(time_step=0.02, solver=method, end_time=0.0225)
    _, result = compare_solvers(tmp_path, data)
    # Two periods at mean 3 V, then a quarter period at mean 1.25 + 2 V.
    assert_allclose(result.time, [0, 0.02, 0.0225])
    assert_allclose(result.variables["L1_i"], [0, 6, 6.8125])


def test_rc_response_to_triangle_ramp(tmp_path):
    data = series("R1", "C1", source="Triangle1")
    data["settings"].update(solver="rk4", time_step=0.0005, end_time=0.005)
    _, result = compare_solvers(tmp_path, data)
    # A 1000 V/s ramp through RC = 10 ms. Holding the voltage at a
    # midpoint for all RK stages would give a different capacitor voltage.
    expected = 1000 * (result.time + 0.01 * np.expm1(-result.time / 0.01))
    assert_allclose(result.variables["C1_v"], expected, atol=2e-7)


def test_triangle_drives_comparator_through_both_crossings(tmp_path):
    data = circuit("Triangle1", "Cmp1", "GND1", wires=[
        ("Triangle1.p", "Cmp1.p"), ("Triangle1.n", "GND1.p"),
    ])
    data["blocks"][1]["parameters"]["Vref"] = 2.5
    data["settings"].update(time_step=0.0005, end_time=0.02)
    _, result = compare_solvers(tmp_path, data)
    ticks = np.arange(41) % 20
    assert_allclose(result.variables["Cmp1_vIn"],
                    np.minimum(ticks, 20 - ticks) / 2)
    assert_allclose(result.variables["Cmp1_v"], np.where(
        (ticks > 5) & (ticks < 15), 15, -15))


def test_triangle_simultaneous_voltage_limits_and_frequency_updates(tmp_path):
    data = series("R1", source="Triangle1")
    data["blocks"][0]["controller"] = {"write": ["Vmin", "Vmax", "f"]}
    data["settings"]["end_time"] = 0.004
    data["controller_code"] = "Triangle1_Vmin, Triangle1_Vmax, Triangle1_f = -6, -2, 250"
    load_model(tmp_path, data)
    values = runner.run(tmp_path / "project").variables
    assert_allclose(values["Triangle1_v"], [-6, -4, -2, -4, -6])
    assert_allclose(values["R1_i"], values["Triangle1_v"] / 100)
    data["controller_code"] = "Triangle1_Vmin = Triangle1_Vmax"
    load_model(tmp_path, data, "invalid")
    with pytest.raises(ValueError, match="Triangle1.*Vmax"):
        runner.run(tmp_path / "invalid")


def test_mosfet_uses_gate_source_voltage_not_gate_potential(tmp_path):
    data = circuit("V1", "V2", "Pulse1", "Q1", "R1", "GND1", wires=[
        ("V1.p", "R1.p"), ("R1.n", "Q1.D"), ("Q1.S", "V2.p"), ("Pulse1.p", "Q1.G"),
        ("V1.n", "GND1.p"), ("V2.n", "GND1.p"), ("Pulse1.n", "GND1.p"),
    ])
    data["settings"]["end_time"] = 0.01
    data["blocks"][1]["parameters"]["V"] = 2.5
    _, result = compare_solvers(tmp_path, data)
    # The high level is exactly at threshold. The only path is leakage.
    assert_allclose(result.variables["Q1_i"], (12 - 2.5) / (100 + 1e8))
    assert_allclose(result.variables["Pulse1_i"], 0)

    data["blocks"][2]["parameters"]["V"] = 6
    data["blocks"][3]["parameters"].update(Ron=0.5, Goff=0)
    child = {key: data[key] for key in ("version", "blocks", "connections")}
    project = circuit()
    project["settings"] = data["settings"]
    project["blocks"].append(dict(type="Subsystem", id="stage", name="Stage", parameters={},
                                  x=0, y=0, rotation=0, diagram=child))
    model, result = compare_solvers(tmp_path / "nested", project)
    mosfet = model.components.Stage.Q1
    assert mosfet.D.i == mosfet.i == -mosfet.S.i
    assert mosfet.G.i == 0
    current = np.where(np.arange(11) % 10 < 5, (12 - 2.5) / 100.5, 0)
    assert_allclose(result.variables["Stage.Q1_i"], current, atol=1e-12)
    assert_allclose(result.variables["Stage.Q1_v"], 12 - 2.5 - 100 * current)
    assert_allclose(result.variables["Stage.Pulse1_i"], 0)


def test_two_carriers_and_live_parameter_updates(tmp_path):
    data = circuit("Pulse1", "Pulse2", "L1", "GND1", wires=[
        ("Pulse1.p", "Pulse2.n"), ("Pulse2.p", "L1.p"),
        ("L1.n", "Pulse1.n"), ("Pulse1.n", "GND1.p"),
    ])
    data["blocks"][0]["parameters"] = dict(V=2, f=100, duty=0.25)
    data["blocks"][1]["parameters"] = dict(V=3, f=200, duty=0.75)
    data["settings"] = dict(time_step=0.01, solver="rk4", end_time=0.02)
    _, result = compare_solvers(tmp_path, data)
    assert_allclose(result.variables["L1_i"], [0, 2.75, 5.5])
    sim = runpy.run_path(
        str(tmp_path / "project/sympy_physical_simulator.py"))["SympyPhysicalSimulator"]()
    sim.Pulse1_duty = 0
    sim.Pulse2_f = 50
    assert sim.step()
    assert_allclose(sim.L1_i, 3)
    assert sim.step()
    assert_allclose(sim.L1_i, 4.5)
