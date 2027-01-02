"""Zener conduction, voltage regulation and dissipation in both simulation paths."""

import numpy as np
from numpy.testing import assert_allclose
import pytest
import sympy as sp

from src.python_modelica.simulations.runner import run
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit, series
from tests.support.models import load_model, solve


def simulate(tmp_path, data):
    model = load_model(tmp_path, data)
    direct = solve(model, SimulationSettings(**data["settings"]))
    generated = run(tmp_path / "project")
    assert_allclose(generated.time, direct.time)
    for key, values in direct.variables.items():
        assert_allclose(
            generated.variables[key], values, atol=1e-11, err_msg=key)
    return model, generated


def test_voltage_sweep_crosses_breakdown_leakage_and_forward_knee(tmp_path):
    data = series("ZD1", source="Triangle1")
    data["blocks"][0]["parameters"].update(Vmin=-15.1, Vmax=0.9, f=25)
    data["settings"].update(time_step=125e-6, end_time=0.02)
    model, result = simulate(tmp_path, data)
    device = model.components.ZD1
    assert device.p.i == device.i == -device.n.i
    assert device.potential == (device.v, device.p.v - device.n.v)
    curve = device.law()[1].xreplace(
        model.parameter_values).rewrite(sp.Piecewise)
    v = result.variables
    sweep = np.linspace(-15.1, 0.9, 161)
    assert_allclose(v["ZD1_v"], sweep, atol=1e-12)
    assert_allclose(v["Triangle1_v"], sweep, atol=1e-12)
    assert_allclose(v["ZD1_i"], -v["Triangle1_i"], atol=1e-12)
    # At 15 V the default test current is 5 mA. The next 100 mV adds 10 mA.
    for voltage, current in [
        (-15.1, -0.015), (-15, -0.005), (-10, -30e-9), (0, 0),
        (0.7, 0.7 * 3e-9), (0.9, 0.2 + 0.7 * 3e-9),
    ]:
        point = sp.Rational(str(voltage))
        assert_allclose(float(curve.subs(device.v, point)),
                        current, atol=1e-13)
        index = np.argmin(np.abs(sweep - voltage))
        assert_allclose(v["ZD1_i"][index], current, atol=1e-13)


@pytest.mark.parametrize("load", [0.001, 0.002])
def test_shunt_regulator_with_load(tmp_path, load):
    # The load draws current from the regulated cathode node.
    data = circuit("V1", "R1", "I1", "ZD1", "GND1", wires=[
        ("V1.p", "R1.p"), ("V1.n", "GND1.p"), ("R1.n", "ZD1.n"),
        ("ZD1.p", "GND1.p"), ("I1.p", "ZD1.n"), ("I1.n", "GND1.p"),
    ])
    data["blocks"][0]["parameters"]["V"] = 24
    data["blocks"][1]["parameters"]["R"] = 1000
    data["blocks"][2]["parameters"]["I"] = load
    data["settings"]["end_time"] = 0
    _, result = simulate(tmp_path, data)
    v = result.variables
    # Vout = 15 V + (Iz - 5 mA) * 10 Ω and (24 V - Vout) / 1 kΩ = Iz + load.
    iz = (24 - 15 + 0.005 * 10 - load * 1000) / (1000 + 10)
    assert_allclose(v["ZD1_i"], -iz)
    assert_allclose(v["I1_v"], 15 + (iz - 0.005) * 10)
    assert_allclose(v["ZD1_v"], -v["I1_v"])
    assert_allclose(v["R1_i"], iz + load)


def test_opposed_zeners_clip_both_ac_polarities(tmp_path):
    data = circuit("Vac1", "R1", "ZD1", "ZD2", "GND1", wires=[
        ("Vac1.p", "R1.p"), ("R1.n", "ZD1.p"), ("ZD1.n", "ZD2.n"),
        ("ZD2.p", "GND1.p"), ("Vac1.n", "GND1.p"),
    ])
    data["blocks"][0]["parameters"].update(V=20, f=50)
    data["settings"].update(time_step=0.001, end_time=0.02)
    _, result = simulate(tmp_path, data)
    v = result.variables
    assert_allclose(v["R1_i"], v["ZD1_i"], atol=1e-11)
    assert_allclose(v["ZD1_i"], -v["ZD2_i"], atol=1e-11)
    assert_allclose(v["R1_v"] + v["ZD1_v"] -
                    v["ZD2_v"], v["Vac1_v"], atol=1e-11)
    # One forward junction and one reverse breakdown at each crest.
    peak = (20 - 0.7 * (1 - 3e-9) - (15 - 10 * 0.005)) / (100 + 1 + 10)
    assert_allclose(v["R1_i"][[5, 15]], [peak, -peak])


def test_current_charges_capacitor_until_zener_clamps_voltage(tmp_path):
    data = circuit("I1", "C1", "ZD1", "GND1", wires=[
        ("I1.p", "GND1.p"), ("I1.n", "C1.p"), ("C1.n", "GND1.p"),
        ("ZD1.n", "C1.p"), ("ZD1.p", "GND1.p"),
    ])
    data["blocks"][0]["parameters"]["I"] = 0.01
    data["blocks"][1]["parameters"]["C"] = 100e-6
    data["blocks"][2]["parameters"].update(VZ=5.1, ZZ=20, Goff=0)
    data["settings"].update(time_step=0.0001, end_time=0.06)
    _, result = simulate(tmp_path, data)
    v, t = result.variables, result.time
    # The 10 mA source reaches 5 V at 50 ms. The 20 Ω breakdown slope
    # then gives a 2 ms time constant and a final voltage of 5.2 V.
    expected = np.where(t <= 0.05, 100 * t, 5.2 - 0.2 *
                        np.exp(-(t - 0.05) / 0.002))
    assert_allclose(v["C1_v"], expected, atol=1e-8, rtol=0)
    assert_allclose(v["ZD1_v"], -v["C1_v"])
    assert_allclose(v["C1_i"] - v["ZD1_i"], 0.01)


@pytest.mark.parametrize("tau, delay, leakage", [(0, 0, 0), (0.001, 3, 3e-9)])
def test_hot_zener_at_test_current_heats_thermal_mass(tmp_path, tau, delay, leakage):
    data = circuit("I1", "ZDheat1", "Mass1", "GND1", wires=[
        ("I1.p", "ZDheat1.p"), ("I1.n", "ZDheat1.n"),
        ("I1.n", "GND1.p"), ("ZDheat1.heatPort", "Mass1.p"),
    ])
    source, diode, mass, _ = data["blocks"]
    source["parameters"]["I"] = 0.005
    diode["parameters"].update(
        VZ=15.75, Tj=328.15, Goff=leakage, tau=tau, delaySteps=delay)
    mass.update(initial={"T": 300}, parameters={"m": 0.01, "c": 1})
    data["settings"].update(time_step=1e-5, end_time=0.005)
    _, result = simulate(tmp_path, data)
    v, time = result.variables, result.time
    # A 13 mV/K temperature coefficient raises 15.75 V at 25 °C to 16.14 V at 55 °C.
    assert_allclose(v["ZDheat1_v"], -16.14)
    assert_allclose(v["ZDheat1_i"], -0.005)
    power = 16.14 * 0.005
    if delay:
        heat = np.r_[np.zeros(delay), -power * np.expm1(-time[:-delay] / tau)]
    else:
        heat = np.full_like(time, power)
    assert_allclose(v["ZDheat1_Q_flow"], heat, atol=1e-11)
    assert_allclose(v["Mass1_Q_flow"], heat, atol=1e-11)
    energy = np.r_[0, np.cumsum(heat[:-1] * np.diff(time))]
    assert_allclose(v["Mass1_T"], 300 + energy / 0.01, atol=1e-10, rtol=0)
    assert_allclose(v["ZDheat1_T"], v["Mass1_T"])


def test_controller_changes_zener_voltage_and_temperature(tmp_path):
    data = series("ZD1", source="I1")
    data["blocks"][0]["parameters"]["I"] = 0.005
    data["blocks"][-1]["controller"] = {"read": ["v",
                                                 "i", "IZ"], "write": ["VZ", "Tj"]}
    data["settings"].update(
        time_step=0.001, controller_time_step=0.002, end_time=0.004)
    data["controller_code"] = """
assert abs(ZD1_i + ZD1_IZ) < 1e-10
assert ZD1_v < 0
ZD1_VZ = 15 if time < 0.002 else 12
ZD1_Tj = 298.15 if time < 0.004 else 328.15
""".strip()
    load_model(tmp_path, data)
    v = run(tmp_path / "project").variables
    assert_allclose(v["ZD1_VZ"], [15, 15, 12, 12, 12])
    assert_allclose(v["ZD1_Tj"], [298.15] * 4 + [328.15])
    assert_allclose(v["ZD1_v"], [-15, -15, -12, -12, -12.39])

    # At 198.15 K the default temperature coefficient reduces VZ by 1.3 V.
    # The requested 1 V would put the breakdown knee on the forward side.
    data["controller_code"] = "ZD1_VZ, ZD1_Tj = 1, 198.15"
    load_model(tmp_path, data, "invalid")
    with pytest.raises(ValueError, match="ZD1.*IZ.*ZZ"):
        run(tmp_path / "invalid")
