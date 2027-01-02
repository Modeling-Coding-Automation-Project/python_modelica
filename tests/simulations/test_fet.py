"""Shichman-Hodges channels under imposed voltages and resistive bias."""

import numpy as np
from numpy.testing import assert_allclose
import pytest
import sympy as sp

from src.python_modelica.simulations.runner import run
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit
from tests.support.models import load_model, solve


@pytest.mark.parametrize("name,sign", [("NJFET1", 1), ("PJFET1", -1), ("PMOS1", -1)])
def test_channel_regions_and_source_drain_reversal(tmp_path, name, sign):
    data = circuit(name, "Triangle1", "V1", "GND1", wires=[
        ("Triangle1.p", f"{name}.D"), ("Triangle1.n", f"{name}.S"),
        ("V1.p", f"{name}.G"), ("V1.n", f"{name}.S"), (f"{name}.S", "GND1.p"),
    ])
    parameters = data["blocks"][0]["parameters"]
    parameters["lambdaCh"] = .02
    # Characterize just the channel in inverse mode.
    parameters["Goff" if name == "PMOS1" else "Is"] = 0
    data["blocks"][1]["parameters"].update(Vmin=-4, Vmax=4, f=10)
    data["blocks"][2]["parameters"]["V"] = parameters["Vth"] + sign * 2
    data["settings"].update(time_step=.001, end_time=.1)
    model = load_model(tmp_path, data)
    block = model.blocks[name]
    assert block.D.i + block.G.i + block.S.i == 0
    assert block.potential == (block.v, block.D.v - block.S.v)
    gain = parameters["K"] / 2 if name == "PMOS1" else parameters["beta"]
    law = block.law()[1].rewrite(sp.Piecewise).xreplace(model.parameter_values)
    gate = model.parameter_values[model.components.V1.V]
    for result in solve(model, SimulationSettings(**data["settings"])), run(tmp_path / "project"):
        y = result.variables
        drop = sign * y["Triangle1_v"]
        # Forward overdrive is 2 V. Inverse mode uses the gate-drain
        # overdrive 2 - drop, so the inverse branch stays in its linear region.
        expected = sign * gain * (1 + .02 * abs(drop)) * \
            np.where(drop < 2, drop * (4 - drop), 4)
        assert_allclose(y[name + "_i"], expected, atol=1e-12)
        assert_allclose(y[name + "_vGS"], float(gate))
        assert_allclose(y["Triangle1_i"], -expected, atol=1e-12)
        assert_allclose(y["V1_i"], 0)
        for j in (0, 15, 44, 50):
            current = law.subs({block.G.v: gate, block.v: y[name + "_v"][j]})
            assert_allclose(float(current), expected[j], atol=1e-12)


@pytest.mark.parametrize("name,sign", [("NJFET1", 1), ("PJFET1", -1)])
def test_gate_junctions_and_resistive_feedback(tmp_path, name, sign):
    data = circuit(name, "V1", "V2", "R1", "R2", "R3", "GND1", wires=[
        ("V1.p", "R1.p"), ("R1.n", f"{name}.D"), ("V1.n", "GND1.p"),
        ("V2.p", "R2.p"), ("R2.n", f"{name}.G"), ("V2.n", "GND1.p"),
        (f"{name}.S", "R3.p"), ("R3.n", "GND1.p"),
    ])
    params = data["blocks"][0]["parameters"]
    data["blocks"][1]["parameters"]["V"] = sign * 12
    data["blocks"][2]["parameters"]["V"] = sign * 3
    data["blocks"][4]["parameters"]["R"] = 1000
    data["settings"].update(end_time=.002)
    model = load_model(tmp_path, data)
    for result in solve(model, SimulationSettings(**data["settings"])), run(tmp_path / "project"):
        y = result.variables
        drain = sign * 12 - y["R1_v"]
        gate = sign * 3 - y["R2_v"]
        source = y["R3_v"]
        vt = 1.380649e-23 * params["Tj"] / 1.602176634e-19
        igs = sign * params["Is"] * np.expm1(sign * (gate - source) / vt)
        igd = sign * params["Is"] * np.expm1(sign * (gate - drain) / vt)
        drop = sign * (drain - source)
        u = sign * (gate - source - params["Vth"])
        assert np.all((0 < u) & (u < drop))
        channel = sign * params["beta"] * \
            u**2 * (1 + params["lambdaCh"] * drop)
        assert_allclose(y[name + "_i"], channel - igd)
        assert_allclose(y[name + "_vGS"], gate - source)
        assert_allclose(y[name + "_iG"], igs + igd)
        assert_allclose(y["R1_i"], channel - igd)
        assert_allclose(y["R2_i"], igs + igd)
        assert_allclose(y["R3_i"], channel + igs)
        assert_allclose(y[name + "_v"], drain - source)


def test_high_side_pmos_switches_with_gate_below_supply(tmp_path):
    data = circuit("PMOS1", "V1", "Pulse1", "R1", "GND1", wires=[
        ("V1.p", "PMOS1.S"), ("PMOS1.D", "R1.p"), ("R1.n", "V1.n"),
        ("Pulse1.p", "PMOS1.G"), ("Pulse1.n", "GND1.p"), ("V1.n", "GND1.p"),
    ])
    data["blocks"][1]["parameters"]["V"] = 5
    data["settings"].update(end_time=.02)
    model = load_model(tmp_path, data)
    for result in solve(model, SimulationSettings(**data["settings"])), run(tmp_path / "project"):
        y = result.variables
        on = y["Pulse1_v"] == 0
        assert np.any(on) and not np.all(on)
        assert_allclose(y["Pulse1_i"], 0)
        assert_allclose(y["PMOS1_vGS"], y["Pulse1_v"] - 5)
        goff = data["blocks"][0]["parameters"]["Goff"]
        assert_allclose(y["R1_v"][~on], 5 * 100 * goff /
                        (1 + 100 * goff), atol=1e-12)
        drop = 5 - y["R1_v"][on]
        assert np.all((drop > 0) & (drop < .01))
        assert_allclose(y["R1_i"][on], drop * (2 * (5 - 1.4) - drop + goff))
        assert_allclose(y["R1_i"], -y["PMOS1_i"], atol=1e-12)


def test_pmos_and_freewheel_diode_carry_inductor_current_after_turnoff(tmp_path):
    data = circuit("PMOS1", "V1", "Pulse1", "R1", "L1", "Did1", "GND1", wires=[
        ("V1.p", "PMOS1.S"), ("V1.n", "GND1.p"), ("PMOS1.D", "R1.p"),
        ("R1.n", "L1.p"), ("L1.n", "GND1.p"), ("Did1.p", "GND1.p"),
        ("Did1.n", "PMOS1.D"), ("Pulse1.p", "V1.p"), ("Pulse1.n", "PMOS1.G"),
    ])
    data["blocks"][1]["parameters"]["V"] = 5
    data["blocks"][2]["parameters"]["f"] = 500
    data["blocks"][3]["parameters"]["R"] = 10
    data["settings"].update(time_step=1e-5, end_time=.0015)
    model = load_model(tmp_path, data)
    for result in solve(model, SimulationSettings(**data["settings"])), run(tmp_path / "project"):
        y = result.variables
        assert_allclose(y["L1_i"], y["Did1_i"] - y["PMOS1_i"], atol=1e-11)
        off = result.time >= .001
        assert_allclose(y["Did1_i"][~off], 0., atol=1e-11)
        assert_allclose(y["Did1_v"][off], 0., atol=1e-11)
        decay = np.exp(-1000 * (result.time[off] - .001))
        assert_allclose(y["L1_i"][off], y["L1_i"][off][0] * decay, rtol=1e-9)
