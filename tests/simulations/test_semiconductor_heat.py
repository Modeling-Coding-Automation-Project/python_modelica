"""Power at semiconductor terminals and its transfer to a thermal mass."""

from math import expm1

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.app import create_viewer_app
from src.python_modelica.simulations.runner import run
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit
from tests.support.models import load_model, solve


@pytest.mark.parametrize("name, high, low, voltage, current", [
    ("Dheat1", "p", "n", 0.4, 1e-6 * expm1(10) + 0.4 / 1e8),
    ("Qheat1", "D", "S", 0.05, 5),
    ("IGBTheat1", "C", "E", 0.55, 5),
    ("Thheat1", "A", "K", 0.2, 5),
])
@pytest.mark.parametrize("tau, delay", [(0, 0), (4e-6, 3)])
def test_semiconductor_losses_heat_mass(tmp_path, name, high, low, voltage, current, tau, delay):
    # Pick the source voltage for a known operating point behind a 1 Ω load.
    wires = [
        ("V1.p", "R1.p"), ("R1.n",
                           f"{name}.{high}"), (f"{name}.{low}", "V1.n"),
        ("V1.n", "GND1.p"), (f"{name}.heatPort", "Mass1.p"),
    ]
    gate = [] if name == "Dheat1" else ["V2"]
    if gate:
        wires.extend([("V2.p", f"{name}.G"), ("V2.n", "GND1.p")])
    data = circuit("V1", "R1", name, "Mass1", "GND1", *gate, wires=wires)
    source, load, device, mass = data["blocks"][:4]
    source["parameters"]["V"] = voltage + current
    load["parameters"]["R"] = 1
    device["parameters"].update(tau=tau, delaySteps=delay)
    device["initial"] = {"Q_flow": 0.125}
    mass.update(initial={"T": 300}, parameters={"m": 0.01, "c": 1})
    data["settings"].update(time_step=1e-7, end_time=10e-6)
    power = voltage * current
    if name == "Thheat1":
        device["initial"]["vControl"] = 5
        data["blocks"][-1]["parameters"]["V"] = 0.7
        power += 0.7 * (0.7 - 0.65**2 / 0.7) * 5e-3 / (0.7 - 0.65)

    model = load_model(tmp_path, data)
    part = model.blocks[name]
    assert part.heatPort.Q_flow == -part.Q_flow
    assert part.heatPort.T == model.blocks["Mass1"].p.T
    direct = solve(model, SimulationSettings(**data["settings"]))
    generated = run(tmp_path / "project")
    for result in (direct, generated):
        v, t = result.variables, result.time
        assert_allclose(v[name + "_v"], voltage)
        assert_allclose(v[name + "_i"], current)
        assert_allclose(v[name + "_T"], v["Mass1_T"])
        assert_allclose(v[name + "_Q_flow"], v["Mass1_Q_flow"])
        if tau:
            filtered = power + (0.125 - power) * np.exp(-t / tau)
            assert name + "_filtered" not in v
            heat = np.r_[np.zeros(delay), filtered[:-delay]]
            energy = np.r_[0, np.cumsum(heat[:-1] * np.diff(t))]
        else:
            heat = power
            energy = power * t
        assert_allclose(v[name + "_Q_flow"], heat)
        assert_allclose(v["Mass1_T"], 300 + energy / 0.01, atol=1e-10, rtol=0)

    viewer = create_viewer_app(tmp_path, build=False).test_client()
    info = viewer.get("/api/results/data?path=project").json
    signals = [s for s in info["signals"] if s["block"] == name]
    units = {"v": "V", "i": "A", "T": "K", "Q_flow": "W"}
    if name == "Thheat1":
        units.update(vGK="V", iGK="A", vControl="V")
    assert len(signals) == len(units)
    assert {s["quantity"]: s["unit"] for s in signals} == units
    assert not any(s.get("difference") for s in signals)


def test_controller_reads_heat_and_changes_filter_before_delay(tmp_path):
    data = circuit("V1", "Qheat1", "GND1", "Mass1", "V2", wires=[
        ("V1.p", "Qheat1.D"), ("Qheat1.S", "V1.n"), ("V1.n", "GND1.p"),
        ("V2.p", "Qheat1.G"), ("V2.n", "GND1.p"), ("Qheat1.heatPort", "Mass1.p"),
    ])
    data["settings"].update(time_step=0.1, end_time=0.5,
                            solver="euler", controller_time_step=0.2)
    data["blocks"][0]["parameters"]["V"] = 1
    device = data["blocks"][1]
    device["parameters"].update(Ron=0.1, Goff=0, delaySteps=1)
    device.update(initial={"Q_flow": 2}, controller={
                  "read": ["T", "Q_flow", "delaySteps"], "write": ["tau"]})
    data["blocks"][3]["controller"] = {"read": ["T", "Q_flow"]}
    data["blocks"][4]["controller"] = {"write": ["V"]}
    data["controller_code"] = """
assert Qheat1_delaySteps == 1
assert Qheat1_T == Mass1_T and Qheat1_Q_flow == Mass1_Q_flow
Qheat1_tau = 0.2 if time < 0.2 else 0
V2_V = 12 if time < 0.4 else 0
""".strip()
    load_model(tmp_path, data)
    result = run(tmp_path / "project")
    # 10 W on-state power. Filter from 2 to 6 W, bypass it, then turn the MOSFET off.
    assert_allclose(result.variables["Qheat1_Q_flow"], [0, 2, 6, 10, 10, 0])
    assert_allclose(result.variables["Qheat1_tau"], [0.2, 0.2, 0, 0, 0, 0])


def test_reverse_currents_heat_shared_mass_across_pwm_edges(tmp_path):
    data = circuit("Pulse1", "V1", "Qheat1", "Dheat1", "Mass1", "GND1", wires=[
        ("Pulse1.p", "Qheat1.G"), ("Pulse1.n", "Qheat1.S"), ("Qheat1.S", "GND1.p"),
        ("V1.p", "Qheat1.D"), ("V1.n", "GND1.p"), ("V1.p",
                                                   "Dheat1.p"), ("Dheat1.n", "GND1.p"),
        ("Qheat1.heatPort", "Mass1.p"), ("Dheat1.heatPort", "Mass1.p"),
    ])
    pulse, source, mosfet, diode, mass, _ = data["blocks"]
    pulse["parameters"].update(V=10, f=50, duty=0.25)
    source["parameters"]["V"] = -0.2
    mosfet["parameters"]["Goff"] = 0
    diode["parameters"]["Ids"] = 0.01
    mass["parameters"].update(m=1, c=1)
    data["settings"].update(time_step=0.002, end_time=0.02, solver="rk45")
    load_model(tmp_path, data)
    v = run(tmp_path / "project").variables
    # Leakage heats the mass continuously. The MOSFET adds 4 W for 5 ms,
    # ending its pulse between two of the 2 ms samples.
    leakage = -0.2 * (0.01 * expm1(-5) - 0.2 / 1e8)
    assert_allclose(v["Dheat1_Q_flow"], leakage)
    assert_allclose(v["Qheat1_Q_flow"], np.where(
        v["Pulse1_v"] > 0, 4, 0), atol=1e-12)
    assert_allclose(v["Mass1_Q_flow"], leakage + v["Qheat1_Q_flow"])
    assert_allclose(v["Mass1_T"][-1], 293.15 + leakage *
                    0.02 + 4 * 0.005, rtol=0, atol=1e-10)
