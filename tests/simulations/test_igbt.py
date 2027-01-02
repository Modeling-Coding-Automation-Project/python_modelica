"""Collector current, insulated gate and freewheeling paths of an IGBT."""

import numpy as np
from numpy.testing import assert_allclose
import sympy as sp

from src.python_modelica.simulations.runner import run
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit
from tests.support.models import load_model, solve


def test_voltage_driven_igbt_curve_and_reverse_blocking(tmp_path):
    data = circuit("IGBT1", "Triangle1", "V1", "GND1", wires=[
        ("Triangle1.p", "IGBT1.C"), ("Triangle1.n", "IGBT1.E"),
        ("V1.p", "IGBT1.G"), ("V1.n", "IGBT1.E"), ("IGBT1.E", "GND1.p"),
    ])
    data["blocks"][1]["parameters"].update(Vmin=-1, Vmax=3.5)
    data["settings"].update(time_step=0.0005, end_time=0.01)
    model = load_model(tmp_path, data)
    device = model.components.IGBT1
    assert device.G.i == 0
    assert device.i == device.C.i == -device.E.i
    assert device.potential == (device.v, device.C.v - device.E.v)
    current = device.law()[1].xreplace(
        model.parameter_values).subs(device.G.v, 12)
    curve = current.rewrite(sp.Piecewise)
    for voltage, amps in [(0, 0), (1.1, 10), (1.2, 30), (1.3, 50), (1.45, 100),
                          (1.75, 200), (2.25, 400), (2.7, 600), (3.15, 800)]:
        point = sp.Rational(str(voltage))
        assert current.subs(device.v, point) == curve.subs(
            device.v, point) == amps

    for result in (solve(model, SimulationSettings(**data["settings"])), run(tmp_path / "project")):
        voltage = result.variables["Triangle1_v"]
        expected = np.interp(voltage, [0, 1.1, 1.3, 1.45, 1.75, 2.25, 2.7, 3.6],
                             [0, 10, 50, 100, 200, 400, 600, 1000])
        assert_allclose(result.variables["IGBT1_i"], np.where(
            voltage < 0, 1e-5 * voltage, expected))
        assert_allclose(result.variables["V1_i"], 0)


def test_loaded_igbt_uses_emitter_reference_and_interpolates_on_voltage(tmp_path):
    data = circuit("IGBT1", "V1", "V2", "R1", "Pulse1", "GND1", wires=[
        ("V1.p", "R1.p"), ("R1.n", "IGBT1.C"), ("IGBT1.E", "V2.p"),
        ("V2.n", "GND1.p"), ("V1.n", "GND1.p"),
        ("Pulse1.p", "IGBT1.G"), ("Pulse1.n", "GND1.p"),
    ])
    data["blocks"][1]["parameters"]["V"] = 35.2
    data["blocks"][2]["parameters"]["V"] = 4
    data["blocks"][3]["parameters"]["R"] = 1
    data["blocks"][4]["parameters"]["V"] = 10
    data["settings"].update(end_time=0.01)
    model = load_model(tmp_path, data)
    settings = SimulationSettings(**data["settings"])
    # At threshold the 31.2 V supply sees only R and leakage.
    assert_allclose(solve(model, settings).variables["IGBT1_i"], 31.2 / 100001)
    data["blocks"][4]["parameters"]["V"] = 12
    data["blocks"][0]["parameters"]["Goff"] = 0
    model = load_model(tmp_path, data, "on")
    for result in (solve(model, settings), run(tmp_path / "on")):
        on = np.arange(11) % 10 < 5
        assert_allclose(result.variables["IGBT1_v"], np.where(on, 1.2, 31.2))
        assert_allclose(result.variables["IGBT1_i"], np.where(
            on, 30, 0), atol=1e-10)
        assert_allclose(result.variables["R1_i"], result.variables["IGBT1_i"])


def test_half_bridge_with_antiparallel_diodes(tmp_path):
    data = circuit("IGBT1", "IGBT2", "Did1", "Did2", "V1", "V2", "V3", "L1", "GND1", wires=[
        ("V1.p", "IGBT1.C"), ("IGBT1.E", "IGBT2.C"), ("IGBT2.E", "GND1.p"),
        ("V1.n", "GND1.p"), ("IGBT2.C", "L1.p"), ("L1.n", "GND1.p"),
        ("IGBT1.E", "Did1.p"), ("IGBT1.C", "Did1.n"),
        ("IGBT2.E", "Did2.p"), ("IGBT2.C", "Did2.n"),
        ("V2.p", "IGBT1.G"), ("V2.n", "IGBT1.E"),
        ("V3.p", "IGBT2.G"), ("V3.n", "IGBT2.E"),
    ])
    for switch in data["blocks"][:2]:
        switch["parameters"]["Goff"] = 0
    data["blocks"][6]["parameters"]["V"] = 0
    data["blocks"][5]["controller"] = {"write": ["V"]}
    data["controller_code"] = "V2_V = 12 if time < 0.002 else 0"
    data["settings"].update(time_step=0.0001, end_time=0.004)
    load_model(tmp_path, data)
    result = run(tmp_path / "project")
    values = result.variables
    # With both gates off, the lower diode carries the remaining load current.
    off = result.time >= 0.002
    # The first segment of the on-state curve is equivalent to 0.11 Ω.
    current = -12 / 0.11 * \
        np.expm1(-0.11 * np.minimum(result.time, 0.002) / 0.01)
    assert_allclose(values["L1_i"], current)
    assert_allclose(values["IGBT1_i"], np.where(off, 0, current), atol=1e-10)
    assert_allclose(values["Did2_i"], np.where(off, current, 0), atol=1e-10)
    assert_allclose(values["L1_v"][off], 0, atol=1e-12)
    assert_allclose(values["L1_i"], values["IGBT1_i"] - values["IGBT2_i"]
                    + values["Did2_i"] - values["Did1_i"], atol=1e-10)
    for diode, switch in (("Did1", "IGBT1"), ("Did2", "IGBT2")):
        assert_allclose(values[diode + "_v"], -
                        values[switch + "_v"], atol=1e-12)
        assert_allclose(np.minimum(
            values[diode + "_i"], -values[diode + "_v"]), 0, atol=1e-10)
