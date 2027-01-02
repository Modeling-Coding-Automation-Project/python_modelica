"""Check physical balances in the symbolic and generated electrothermal solvers."""

import runpy

import numpy as np
from numpy.testing import assert_allclose
import pytest
import sympy as sp

from src.python_modelica.simulations.runner import run
from src.python_modelica.simulations.solver import (
    NonExplicitSystemError, SimulationSettings, SympyPhiscalSolver, generate_simulator,
)
from tests.support.circuits import circuit
from tests.support.models import generate, load_model


def simulate(tmp_path, diagram, *, method="rk4", step=0.01, end=0.1):
    diagram["settings"] = {"time_step": step,
                           "end_time": end, "solver": method}
    model = load_model(tmp_path, diagram)
    equations = model.generate()
    expected = SympyPhiscalSolver().solve(
        equations, SimulationSettings(**diagram["settings"]), model.parameters)
    result = run(tmp_path / "project")
    assert_allclose(result.time, expected.time)
    assert result.variables.keys() == expected.variables.keys()
    for key, values in result.variables.items():
        assert_allclose(
            values, expected.variables[key], rtol=1e-10, atol=1e-9, err_msg=key)
    return model, result


def heater(tau=0, delay=0):
    data = circuit("V1", "Rheat1", "GND1", "Mass1", wires=[
        ("V1.p", "Rheat1.p"), ("Rheat1.n", "V1.n"), ("V1.n", "GND1.p"),
        ("Rheat1.heatPort", "Mass1.p"),
    ])
    data["blocks"][1]["parameters"].update(R=6, tau=tau, delaySteps=delay)
    data["blocks"][3].update(initial={"T": 300}, parameters={"m": 2, "c": 3})
    return data


def test_thermal_sources_and_parallel_transfer_paths(tmp_path):
    # Each branch sees 400 K - 300 K, including the radiation path.
    branches = ["Cond1", "Conv1", "Rad1", "Rth1"]
    d = circuit("Tsrc1", "Tsrc2", "Tref1", "Ins1", *branches, wires=[
        ("Tsrc1.n", "Tref1.p"), ("Tsrc2.n", "Tref1.p"), ("Ins1.p", "Tsrc1.p"),
        *((f"{name}.p", "Tsrc1.p") for name in branches),
        *((f"{name}.n", "Tsrc2.p") for name in branches),
    ])
    hot, cold, _, _, cond, conv, rad, resistance = d["blocks"]
    hot["parameters"]["T0"], cold["parameters"]["T0"] = 400, 300
    cond["parameters"].update(k=2, A=3, L=4)
    conv["parameters"].update(h=5, A=2)
    rad["parameters"].update(epsilon=0.7, A=0.5)
    resistance["parameters"]["R"] = 10
    model, result = simulate(tmp_path, d)
    v = result.variables
    assert model.blocks["Rad1"].p.T == model.blocks["Tsrc1"].p.T
    assert model.blocks["Tref1"].p.T == 0
    expected = [150, 1000, 5.670374419e-8 * 0.7 * 0.5 * (400**4 - 300**4), 10]
    for block, flux in zip(branches, expected):
        assert_allclose(v[block + "_Q_flow"], flux)
        assert_allclose(v[block + "_T"], 100)
    assert_allclose(v["Tsrc1_Q_flow"], -sum(expected))
    assert_allclose(v["Tsrc2_Q_flow"], sum(expected))
    assert_allclose(v["Ins1_T"], 400)
    assert_allclose(v["Ins1_Q_flow"], 0)


def test_heat_flow_source_thermal_mass_and_resistance(tmp_path):
    data = circuit("Qsrc1", "Mass1", "Rth1", "Tref1", "Tsrc1", wires=[
        ("Qsrc1.p", "Tref1.p"), ("Qsrc1.n", "Mass1.p"), ("Rth1.p", "Mass1.p"),
        ("Rth1.n", "Tsrc1.p"), ("Tsrc1.n", "Tref1.p"),
    ])
    data["blocks"][0]["parameters"]["Q0"] = 12
    data["blocks"][1]["parameters"].update(m=2, c=3)
    data["blocks"][2]["parameters"]["R"] = 0.5
    _, result = simulate(tmp_path, data, end=2)
    v = result.variables
    assert_allclose(v["Mass1_T"], 293.15 + 6 *
                    (1 - np.exp(-result.time / 3)), atol=1e-9)
    assert_allclose(v["Mass1_Q_flow"] + v["Rth1_Q_flow"], 12)
    assert_allclose(v["Qsrc1_T"], -v["Mass1_T"])


@pytest.mark.parametrize("method", ["euler", "rk4", "rk45", "radau"])
@pytest.mark.parametrize("tau, delay", [(0, 0), (0.2, 0), (0, 2), (0.2, 2), (0, 50)])
def test_joule_power_filter_and_sample_delay(tmp_path, method, tau, delay):
    data = heater(tau, delay)
    model, result = simulate(tmp_path, data, method=method)
    source, resistor, ground, mass = model.blocks.values()
    assert resistor.heatPort.T == mass.p.T
    assert resistor.heatPort.Q_flow == -resistor.Q_flow
    assert source.n.v == ground.p.v == 0
    dae, aux = generate(model)
    expressions = [*dae, *aux.values()]
    assert any(eq.has(sp.diff(resistor.filtered, model.t))
               for eq in expressions)
    assert any(eq.has(resistor.delaySteps) for eq in expressions)
    v, t = result.variables, result.time
    assert_allclose(v["Rheat1_i"], 2)
    assert_allclose(v["Rheat1_v"], 12)
    assert_allclose(v["Rheat1_T"], v["Mass1_T"])
    assert_allclose(v["Rheat1_Q_flow"], v["Mass1_Q_flow"])
    assert "Rheat1_filtered" not in v
    if tau:
        x = -0.01 / tau
        factor = 1 + x
        if method == "rk4":
            factor += x**2 / 2 + x**3 / 6 + x**4 / 24
        elif method in ("rk45", "radau"):
            factor = np.exp(x)
        drive = 24 * (1 - factor**np.arange(len(t)))
    else:
        drive = np.full_like(t, 24)
    delivered = np.zeros_like(t)
    if delay < len(t):
        delivered[delay:] = drive[:len(t) - delay]
    assert_allclose(v["Rheat1_Q_flow"], delivered, atol=1e-11)
    if delay:
        energy = np.r_[0, np.cumsum(delivered[:-1] * np.diff(t))]
    else:
        energy = 24 * t - tau * drive
    assert_allclose(v["Mass1_T"], 300 + energy / 6, rtol=1e-12)


def test_resistor_heats_from_current_solved_with_a_capacitor(tmp_path):
    d = circuit("V1", "Rheat1", "C1", "GND1", "Mass1", wires=[
        ("V1.p", "Rheat1.p"), ("Rheat1.n", "C1.p"), ("C1.n", "V1.n"),
        ("V1.n", "GND1.p"), ("Rheat1.heatPort", "Mass1.p"),
    ])
    d["blocks"][1]["parameters"]["R"] = 6
    d["blocks"][2]["parameters"]["C"] = 0.1
    _, result = simulate(tmp_path, d)
    v = result.variables
    assert_allclose(v["Rheat1_Q_flow"], 6 * v["Rheat1_i"]**2)
    assert_allclose(v["Mass1_T"], 293.15 + 7.2 *
                    (1 - np.exp(-result.time / 0.3)), atol=1e-7)


def test_controller_reads_thermal_signals_and_changes_filter_before_sampling(tmp_path):
    d = heater(delay=1)
    d["settings"] = dict(time_step=0.1, end_time=0.5,
                         solver="euler", controller_time_step=0.2)
    d["blocks"][1].update(initial={"Q_flow": 4}, controller={
        "read": ["delaySteps", "T", "Q_flow"], "write": ["tau", "R"],
    })
    d["blocks"][3]["controller"] = {"read": ["T", "Q_flow"]}
    load_model(tmp_path, d)
    folder = tmp_path / "project"
    controller = folder / "controller.py"
    text = controller.read_text(encoding="utf-8")
    assert "Rheat1_delaySteps" in text and "Mass1_Q_flow" in text
    controller.write_text("""
class Controller:
    def step(self, time, length, temperature, power, mass_temperature, received):
        assert length == 1
        assert temperature == mass_temperature and power == received
        return (0.2, 6) if time < 0.2 else (0, 12)
""", encoding="utf-8")
    result = runpy.run_path(str(folder / "run.py"))["run"]()
    assert_allclose(result.variables["Rheat1_Q_flow"], [0, 4, 14, 12, 12, 12])
    with np.load(folder / "result.npz", allow_pickle=False) as archive:
        assert_allclose(archive["Mass1_Q_flow"],
                        result.variables["Rheat1_Q_flow"])
        assert_allclose(archive["Rheat1_tau"], [0.2, 0.2, 0, 0, 0, 0])
        assert_allclose(archive["Rheat1_R"], [6, 6, 12, 12, 12, 12])
        assert "Rheat1_delaySteps" not in archive


def test_independent_heaters_inject_into_one_thermal_node(tmp_path):
    d = circuit("V1", "Rheat1", "Rheat2", "GND1", "Mass1", wires=[
        ("V1.p", "Rheat1.p"), ("Rheat1.n", "Rheat2.p"), ("Rheat2.n", "V1.n"),
        ("V1.n", "GND1.p"), ("Rheat1.heatPort",
                             "Mass1.p"), ("Rheat2.heatPort", "Mass1.p"),
    ])
    d["blocks"][1]["parameters"].update(R=2, delaySteps=1)
    d["blocks"][2]["parameters"].update(R=4, delaySteps=3)
    _, r = simulate(tmp_path, d, end=0.04)
    assert_allclose(r.variables["Mass1_Q_flow"], [0, 8, 8, 24, 24])


@pytest.mark.parametrize("branches", [1, 2, 3])
def test_nonnegative_radiation_junction_temperatures(tmp_path, branches):
    names = [f"Rad{i + 1}" for i in range(branches)]
    data = circuit("Mass1", "Tsrc1", "Tref1", *names, wires=[
        ("Tsrc1.n", "Tref1.p"), ("Mass1.p",
                                 "Rad1.p"), (names[-1] + ".n", "Tsrc1.p"),
        *((a + ".n", b + ".p") for a, b in zip(names, names[1:])),
    ])
    data["blocks"][0]["initial"] = {"T": 400}
    _, result = simulate(tmp_path, data)
    v = result.variables
    expected = 5.670374419e-8 * (v["Mass1_T"]**4 - 293.15**4) / branches
    for name in names:
        assert_allclose(v[name + "_Q_flow"], expected)
    assert_allclose(v["Mass1_Q_flow"], -expected)


def test_thermal_reference_cannot_be_replaced_by_electrical_ground(tmp_path):
    d = circuit("Tsrc1", "Rth1", "GND1", wires=[
        ("Tsrc1.p", "Rth1.p"), ("Tsrc1.n", "Rth1.n"),
    ])
    model = load_model(tmp_path, d)
    with pytest.raises(NonExplicitSystemError, match="熱基準点"):
        SympyPhiscalSolver().solve(model.generate(), SimulationSettings(), model.parameters)


def test_symbolic_delay_piecewise_and_live_step_inputs(tmp_path):
    data = heater(delay=2)
    model = load_model(tmp_path, data)
    part = model.blocks["Rheat1"]
    delay = part.heat_laws()[-1][1]
    k = sp.Symbol("k", nonnegative=True, integer=True)
    delayed = delay.rewrite(sp.Piecewise).subs(part.delaySteps, 2)
    assert delayed.subs(k, 1) == 0
    assert delayed.subs(k, 2).has(sp.IndexedBase("t_grid")[0])
    assert delay.subs(part.delaySteps, 0).subs(
        part.tau, 0) == part.R * part.i**2

    cls = runpy.run_path(str(generate_simulator(
        tmp_path / "project")))["SympyPhysicalSimulator"]
    a, b = cls(), cls()
    a.V1_V = 6
    for simulator in (a, b):
        assert simulator.step() and simulator.Rheat1_Q_flow == 0
        assert simulator.step()
    assert a.Rheat1_Q_flow == 6
    assert b.Rheat1_Q_flow == 24


def test_temperature_constraints_and_negative_initial_temperature(tmp_path):
    model = load_model(tmp_path, heater())
    model.parameters.Mass1.T = -1
    with pytest.raises(ValueError, match="Mass1"):
        SympyPhiscalSolver().solve(model.generate(), SimulationSettings(), model.parameters)


def test_radiation_in_series_with_thermal_resistance(tmp_path):
    data = circuit("Tsrc1", "Tref1", "Rad1", "Rth1", wires=[
        ("Tsrc1.p", "Rad1.p"), ("Rad1.n", "Rth1.p"),
        ("Rth1.n", "Tref1.p"), ("Tsrc1.n", "Tref1.p"),
    ])
    _, result = simulate(tmp_path, data, end=0)
    t = result.variables["Rth1_T"]
    assert 0 < t[0] < 293.15
    assert_allclose(t, 5.670374419e-8 * (293.15**4 - t**4))
    assert_allclose(result.variables["Rad1_Q_flow"], t)
