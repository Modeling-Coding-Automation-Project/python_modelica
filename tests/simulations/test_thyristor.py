"""Gate triggering, holding current and breakover in both simulation paths."""

import numpy as np
from numpy.testing import assert_allclose
import pytest
import sympy as sp

from src.python_modelica.app import create_viewer_app
from src.python_modelica.blocks.thyristor import thyristor_current, thyristor_gate, thyristor_rate
from src.python_modelica.simulations.runner import run
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit
from tests.support.models import load_model, solve


def simulate(tmp_path, data):
    model = load_model(tmp_path, data)
    direct = solve(model, SimulationSettings(**data["settings"]))
    generated = run(tmp_path / "project")
    assert_allclose(generated.time, direct.time)
    for key, values in direct.variables.items():
        assert_allclose(
            generated.variables[key], values, atol=1e-10, err_msg=key)
    return model, generated


def test_gate_pulse_latches_until_ac_current_reverses(tmp_path):
    data = circuit("Vac1", "Pulse1", "Th1", "R1", "GND1", wires=[
        ("Vac1.p", "Th1.A"), ("Th1.K", "R1.p"), ("R1.n", "GND1.p"),
        ("Vac1.n", "GND1.p"), ("Pulse1.p", "Th1.G"), ("Pulse1.n", "Th1.K"),
    ])
    # The floating gate supply pulses for 20 µs at each positive and negative crest.
    data["blocks"][0]["parameters"].update(V=12, f=1000, phase=np.pi / 2)
    data["blocks"][1]["parameters"].update(V=0.7, f=2000, duty=0.04)
    data["settings"].update(time_step=1e-6, end_time=950e-6)
    model, result = simulate(tmp_path, data)
    device = model.components.Th1
    assert device.A.i == device.i and device.G.i == device.iGK
    assert device.K.i == -device.i - device.iGK

    values = result.variables
    us = np.rint(result.time * 1e6).astype(int)
    source = 12 * np.cos(2 * np.pi * 1000 * result.time)
    pulse = us % 500 < 20
    gate_current = (0.7 - 0.65**2 / 0.7) * 5e-3 / (0.7 - 0.65)
    assert_allclose(values["Th1_vGK"], pulse * 0.7, atol=1e-12)
    assert_allclose(values["Th1_iGK"], pulse * gate_current, atol=1e-12)
    assert_allclose(values["Pulse1_i"], -values["Th1_iGK"], atol=1e-12)
    assert_allclose(values["R1_i"], values["Th1_i"], atol=1e-12)
    assert_allclose(values["Th1_v"] + values["R1_v"], source, atol=1e-12)

    # After the first pulse, the 100 Ω load continues to conduct through Ron.
    latched = (us >= 20) & (us <= 225)
    ron = (1.7 - 0.7) / 25
    assert_allclose(values["Th1_i"][latched], source[latched] / (100 + ron))
    # After commutation only leakage remains, even during the reverse-bias
    # pulse and the next forward interval before the gate fires again.
    blocked = (us == 0) | (us >= 275)
    roff = 100**2 / (1.7 * 6e-3)
    assert_allclose(values["Th1_i"][blocked],
                    source[blocked] / (100 + roff), atol=1e-12)

    viewer = create_viewer_app(tmp_path, build=False).test_client()
    info = viewer.get("/api/results/data?path=project").json
    assert {s["quantity"]: s["unit"] for s in info["signals"] if s["block"] == "Th1"} == {
        "v": "V", "i": "A", "vGK": "V", "iGK": "A", "vControl": "V",
    }


def test_gate_resistor_fed_from_anode_shares_load_current(tmp_path):
    data = circuit("V1", "R1", "R2", "Th1", "GND1", wires=[
        ("V1.p", "Th1.A"), ("Th1.A", "R2.p"), ("R2.n", "Th1.G"),
        ("Th1.K", "R1.p"), ("R1.n", "GND1.p"), ("V1.n", "GND1.p"),
    ])
    data["blocks"][2]["parameters"]["R"] = 1000
    data["settings"].update(time_step=0.25e-6, end_time=30e-6)
    _, result = simulate(tmp_path, data)
    v = result.variables
    # Triggering collapses the voltage across the gate drive itself.
    assert v["Th1_iGK"][0] > 5e-3
    assert v["Th1_iGK"][-1] < 5e-6
    assert v["Th1_i"][-1] > 0.11
    assert_allclose(v["Th1_iGK"], v["R2_i"], atol=1e-12)
    assert_allclose(v["Th1_i"] + v["Th1_iGK"], v["R1_i"], atol=1e-12)
    assert_allclose(v["Th1_vGK"] + v["R2_v"], v["Th1_v"], atol=1e-12)


def test_subthreshold_gate_current_and_breakover(tmp_path):
    data = circuit("Triangle1", "I1", "Th1", "GND1", wires=[
        ("Triangle1.p", "Th1.A"), ("Triangle1.n", "Th1.K"), ("Th1.K", "GND1.p"),
        ("I1.p", "Th1.K"), ("I1.n", "Th1.G"),
    ])
    # Start one Nbv*Vt beyond reverse breakdown, then sweep through forward breakover.
    data["blocks"][0]["parameters"].update(
        Vmin=-10 - 0.74 * 0.04, Vmax=20, f=5000)
    data["blocks"][1]["parameters"]["I"] = 4e-3
    data["blocks"][2]["parameters"].update(VDRM=10, VRRM=10, ITM=1)
    data["settings"].update(time_step=1e-6, end_time=150e-6)
    _, result = simulate(tmp_path, data)
    values = result.variables
    assert_allclose(values["Th1_vGK"], 0.7 * 4e-3 / 5e-3)
    assert_allclose(values["Th1_iGK"], 4e-3)
    voltage = values["Triangle1_v"]
    current = values["Th1_i"]
    roff = 10**2 / (1.7 * 6e-3)
    assert_allclose(current[0], -10 * np.e / roff)
    before = (result.time > 0) & (result.time < 65e-6)
    assert_allclose(current[before], voltage[before] / roff, atol=1e-12)
    # Ron = 1 Ω. Holding current keeps the device on as voltage returns below 10 V.
    after = result.time >= 100e-6
    assert_allclose(current[after], voltage[after])


def dc_load(voltage, resistance):
    data = circuit("V1", "Th1", "R1", "GND1", wires=[
        ("V1.p", "Th1.A"), ("Th1.K", "R1.p"), ("R1.n", "GND1.p"),
        ("V1.n", "GND1.p"), ("Th1.G", "Th1.K"),
    ])
    data["blocks"][0]["parameters"]["V"] = voltage
    data["blocks"][2]["parameters"]["R"] = resistance
    return data


def test_symbolic_characteristics_match_numerical_stages(tmp_path):
    model = load_model(tmp_path, dc_load(12, 100))
    scr = model.components.Th1
    _, (_, gate), (_, rate) = scr.gate_laws()
    current = scr.law()[1]
    values = model.parameter_values
    for law, evaluate, points in [
        (current, thyristor_current, [
            {scr.v: voltage, scr.vControl: control}
            for voltage in (-101, -100.01, -5, 12) for control in (0, 1.5, 2, 3.25, 5)
        ]),
        (gate, thyristor_gate, [{scr.vGK: v}
         for v in (-0.1, 0.64, 0.65, 0.7)]),
        (rate, thyristor_rate, [
            {scr.v: 12, scr.vControl: 2, scr.i: i, scr.iGK: ig}
            for i in (0, 0.01) for ig in (0, 0.005, 0.01)
        ]),
    ]:
        law = law.xreplace(values)
        curve = law.rewrite(sp.Piecewise)
        for point in points:
            args = [float(arg.xreplace(point)) for arg in law.args]
            assert_allclose(float(curve.subs(point)),
                            evaluate(*args), rtol=1e-10)


def test_forward_current_below_holding_current_releases_latch(tmp_path):
    # Start conducting, with the load limiting forward current to less than IH = 6 mA.
    data = dc_load(0.3, 100)
    data["blocks"][1]["initial"] = {"vControl": 5}
    data["settings"].update(time_step=0.25e-6, end_time=30e-6)
    _, result = simulate(tmp_path, data)
    values = result.variables
    assert_allclose(values["Th1_vControl"], 5 *
                    np.exp(-result.time / (0.638 * 15e-6)))
    assert_allclose(values["Th1_i"][0], 0.3 / (100 + 0.04))
    assert_allclose(values["Th1_i"][-1], 0.3 / (100 + 100**2 / (1.7 * 6e-3)))


def test_reverse_breakdown_with_series_load(tmp_path):
    # Pick a supply that puts the SCR one thermal width beyond VRRM after
    # accounting for the voltage across the 10 kΩ resistor.
    voltage = -100 - 0.74 * 0.04
    current = -100 * np.e / (100**2 / (1.7 * 6e-3))
    data = dc_load(voltage + 10000 * current, 10000)
    data["settings"]["end_time"] = 0
    _, result = simulate(tmp_path, data)
    assert_allclose(result.variables["Th1_v"], voltage)
    assert_allclose(result.variables["Th1_i"], current)
    assert_allclose(result.variables["R1_i"], current)


@pytest.mark.parametrize("name", ["Th1", "Thheat1"])
def test_controller_validates_gate_voltages_together(tmp_path, name):
    wires = [
        (f"{name}.A", "GND1.p"), (f"{name}.K",
                                  "GND1.p"), ("I1.p", f"{name}.K"), ("I1.n", f"{name}.G"),
    ]
    blocks = [name, "I1", "GND1"]
    if name == "Thheat1":
        blocks.append("Mass1")
        wires.append((f"{name}.heatPort", "Mass1.p"))
    data = circuit(*blocks, wires=wires)
    data["blocks"][0]["controller"] = {"write": ["vRef", "VGT"]}
    data["blocks"][1]["parameters"]["I"] = 2e-3
    data["settings"]["end_time"] = 0
    data["controller_code"] = f"{name}_vRef, {name}_VGT = 0.8, 0.9"
    load_model(tmp_path, data)
    result = run(tmp_path / "project").variables
    assert_allclose(result[f"{name}_vGK"], 0.9 * 2e-3 / 5e-3)
    if name == "Thheat1":
        # No anode voltage, so the gate accounts for all dissipation.
        assert_allclose(result["Thheat1_Q_flow"], 0.9 * (2e-3)**2 / 5e-3)
    data["controller_code"] = f"{name}_vRef = {name}_VGT"
    load_model(tmp_path, data, "invalid")
    with pytest.raises(ValueError, match=f"{name}.*vRef.*VGT"):
        run(tmp_path / "invalid")
