"""Analog components in both simulation paths."""

import numpy as np
from numpy.testing import assert_allclose
import pytest
import sympy as sp

from src.python_modelica.app import create_viewer_app
from src.python_modelica.simulations import runner
from src.python_modelica.simulations.settings import SimulationSettings
from src.python_modelica.simulations.solver import NonExplicitSystemError
from tests.support.circuits import circuit
from tests.support.models import inspect_steps, load_model, solve


def simulate(tmp_path, diagram):
    model = load_model(tmp_path, diagram)
    direct = solve(model, SimulationSettings(**diagram["settings"]))
    generated = runner.run(tmp_path / "project")
    assert_allclose(generated.time, direct.time)
    for key, values in direct.variables.items():
        assert_allclose(
            generated.variables[key], values, atol=1e-12, err_msg=key)
    return model, generated.variables


def dc_supply(*, heated=False):
    wires = [
        ("V1.p", "R1.p"), ("R1.n", "DCDC1.p1"), ("V1.n",
                                                 "DCDC1.n1"), ("V1.n", "GND1.p"),
        ("DCDC1.p2", "I1.p"), ("DCDC1.n2", "I1.n"), ("I1.n", "GND2.p"),
    ]
    names = ["DCDC1", "V1", "R1", "I1", "GND1", "GND2"]
    if heated:
        names.append("Mass1")
        wires.append(("DCDC1.heatPort", "Mass1.p"))
    data = circuit(*names, wires=wires)
    data["blocks"][1]["parameters"]["V"] = 375
    data["blocks"][2]["parameters"]["R"] = 0
    data["settings"]["end_time"] = .002
    return data


@pytest.mark.parametrize("current,loss", [(0, 1), (125, 188.25), (250, 750), (-250, 750)])
def test_dc_converter_fixed_and_load_losses(tmp_path, current, loss):
    data = dc_supply(heated=True)
    data["blocks"][3]["parameters"]["I"] = current
    data["blocks"][-1]["parameters"].update(m=1, c=400)
    _, v = simulate(tmp_path, data)
    assert_allclose(v["DCDC1_v2"], 12)
    assert_allclose(v["DCDC1_i2"], -current)
    assert_allclose(v["DCDC1_i1"], (12 * current + loss) / 375)
    assert_allclose(v["DCDC1_Q_flow"], loss)
    assert_allclose(v["Mass1_Q_flow"], loss)
    assert_allclose(v["DCDC1_T"][-1], 293.15 + .002 * loss / 400)


def test_dc_converter_regulates_through_input_resistance(tmp_path):
    data = dc_supply()
    # The two mathematical roots are 375 V and 25 V. Use the high-voltage
    # branch that approaches the open-circuit voltage as the load vanishes.
    data["blocks"][1]["parameters"]["V"] = 400
    data["blocks"][2]["parameters"]["R"] = 2.5
    data["blocks"][3]["parameters"]["I"] = 250
    _, v = simulate(tmp_path, data)
    assert_allclose(v["DCDC1_v1"], 375)
    assert_allclose(v["DCDC1_i1"], 10)
    assert_allclose(v["DCDC1_v2"], 12)
    assert_allclose(v["DCDC1_T"], 293.15)


@pytest.mark.parametrize("voltage,resistance", [(0, 0), (.99, 0), (-10, 0), (375, 10)])
def test_dc_converter_rejects_insufficient_supply(tmp_path, voltage, resistance):
    data = dc_supply()
    data["blocks"][1]["parameters"]["V"] = voltage
    data["blocks"][2]["parameters"]["R"] = resistance
    data["blocks"][3]["parameters"]["I"] = 250
    load_model(tmp_path, data)
    with pytest.raises(ValueError, match="DC-DC"):
        runner.run(tmp_path / "project")


def test_dc_converter_controller_updates_ratings_together(tmp_path):
    data = dc_supply()
    data["blocks"][0]["controller"] = {
        "read": ["v2", "i2", "Q_flow"], "write": ["Vout", "efficiency", "fixedLoss"]}
    data["controller_code"] = "DCDC1_Vout = 24\nDCDC1_efficiency = 1\nDCDC1_fixedLoss = 0"
    load_model(tmp_path, data)
    v = runner.run(tmp_path / "project").variables
    assert_allclose(v["DCDC1_v2"], 24)
    assert_allclose(v["DCDC1_Q_flow"], 0)
    data["controller_code"] = "DCDC1_efficiency = 1"
    load_model(tmp_path, data, "invalid")
    with pytest.raises(ValueError, match="DCDC1"):
        runner.run(tmp_path / "invalid")


def test_transformer_steps_up_ac_with_open_center_tap(tmp_path):
    data = circuit("Tr1", "Vac1", "R1", "GND1", "GND2", wires=[
        ("Vac1.p", "Tr1.p1"), ("Vac1.n", "Tr1.n1"), ("Tr1.n1", "GND1.p"),
        ("Tr1.p2", "R1.p"), ("Tr1.n2", "R1.n"), ("Tr1.p2", "GND2.p"),
    ])
    data["blocks"][0]["parameters"]["n"] = 0.5
    data["blocks"][1]["parameters"].update(V=12, f=125)
    data["settings"]["end_time"] = 0.008
    model, values = simulate(tmp_path, data)
    tr = model.components.Tr1
    # Ground opposite ends of the two windings so their common-mode voltages differ.
    assert tr.n1.node != tr.p2.node
    assert tr.n1.v == tr.p2.v == 0
    assert tr.p1.i == tr.i1 == -tr.n1.i
    assert tr.p2.i == tr.i2 and tr.ct.i == tr.iCT
    assert tr.n2.i == -tr.i2 - tr.iCT
    assert_allclose(values["Tr1_v1"], values["Vac1_v"])
    assert_allclose(values["Tr1_v2"], 2 * values["Vac1_v"])
    node = f"u{tr.ct.node}"
    assert node not in values
    assert_allclose(inspect_steps(
        tmp_path / "project").variables[node], -values["Tr1_v2"] / 2)
    assert_allclose(values["R1_v"], values["Tr1_v2"])
    assert_allclose(values["Tr1_iCT"], 0)
    assert_allclose(values["Tr1_i2"], -values["R1_i"])
    # The 100 Ω secondary load reflects to 25 Ω on the primary.
    assert_allclose(values["Tr1_i1"], values["Vac1_v"] / 25)
    assert_allclose(values["Vac1_i"], -values["Tr1_i1"])


def test_transformer_does_not_ground_the_secondary_through_the_primary(tmp_path):
    data = circuit("Tr1", "V1", "R1", "GND1", wires=[
        ("V1.p", "Tr1.p1"), ("V1.n", "Tr1.n1"), ("Tr1.n1", "GND1.p"),
        ("Tr1.p2", "R1.p"), ("Tr1.n2", "R1.n"),
    ])
    model = load_model(tmp_path, data)
    with pytest.raises(NonExplicitSystemError, match="GND"):
        solve(model, SimulationSettings(end_time=0))


@pytest.fixture()
def center_tapped_transformer():
    data = circuit("Tr1", "V1", "R1", "R2", "GND1", "GND2", wires=[
        ("V1.p", "Tr1.p1"), ("V1.n", "Tr1.n1"), ("Tr1.n1", "GND1.p"),
        ("Tr1.p2", "R1.p"), ("Tr1.n2", "R2.p"), ("Tr1.ct", "GND2.p"),
        ("R1.n", "Tr1.ct"), ("R2.n", "Tr1.ct"),
    ])
    data["blocks"][0]["parameters"]["n"] = 2
    data["blocks"][2]["parameters"]["R"] = 1
    data["blocks"][3]["parameters"]["R"] = 2
    data["settings"]["end_time"] = 0
    return data


def test_transformer_unbalanced_half_windings_conserve_power(tmp_path, center_tapped_transformer):
    _, values = simulate(tmp_path, center_tapped_transformer)
    assert_allclose(values["Tr1_v2"], 6)
    assert_allclose(values["R1_v"], 3)
    assert_allclose(values["R2_v"], -3)
    assert_allclose(values["Tr1_i2"], -3)
    assert_allclose(values["Tr1_iCT"], 1.5)
    assert_allclose(values["Tr1_i1"], 1.125)
    power = values["R1_v"] * values["R1_i"] + values["R2_v"] * values["R2_i"]
    assert_allclose(values["Tr1_v1"] * values["Tr1_i1"], power)
    assert_allclose(-values["V1_v"] * values["V1_i"], power)
    viewer = create_viewer_app(tmp_path, build=False).test_client()
    info = viewer.get("/api/results/data?path=project").json
    assert {s["quantity"]: s["unit"] for s in info["signals"] if s["block"] == "Tr1"} == {
        "v1": "V", "i1": "A", "v2": "V", "i2": "A", "iCT": "A",
    }


def test_transformer_controller_reads_windings_and_updates_ratio(tmp_path, center_tapped_transformer):
    data = center_tapped_transformer
    data["blocks"][0]["controller"] = {
        "read": ["n", "v1", "i1", "v2", "i2", "iCT"], "write": ["n"]}
    data["settings"]["end_time"] = 0.001
    data["controller_code"] = """
        assert abs(Tr1_v1 - Tr1_n * Tr1_v2) < 1e-12
        assert abs(Tr1_n * Tr1_i1 + Tr1_i2 + Tr1_iCT / 2) < 1e-12
        Tr1_n += 1
    """
    load_model(tmp_path, data)
    values = runner.run(tmp_path / "project").variables
    assert_allclose(values["Tr1_n"], [3, 4])
    assert_allclose(values["Tr1_v2"], [4, 3])
    assert_allclose(values["Tr1_iCT"], [1, 0.75])
    data["controller_code"] = "Tr1_n = 0"
    load_model(tmp_path, data, "invalid")
    with pytest.raises(ValueError, match="Tr1.*n"):
        runner.run(tmp_path / "invalid")


def test_inverting_amplifier_with_load(tmp_path):
    data = circuit("V1", "OpAmp1", "R1", "R2", "R3", "GND1", wires=[
        ("V1.n", "GND1.p"), ("V1.p", "R1.p"), ("R1.n", "OpAmp1.n"),
        ("OpAmp1.p", "GND1.p"), ("OpAmp1.n", "R2.p"), ("R2.n", "OpAmp1.out"),
        ("OpAmp1.out", "R3.p"), ("R3.n", "GND1.p"),
    ])
    data["blocks"][3]["parameters"]["R"] = 300
    data["settings"]["end_time"] = 0
    model, values = simulate(tmp_path, data)
    amp = model.components.OpAmp1
    assert amp.p.i == amp.n.i == 0
    assert amp.law() == (amp.p.v, amp.n.v)
    assert amp.out.i == amp.i
    # Gain -3, unlimited swing. Both the load and feedback supply current to out.
    assert_allclose(values["OpAmp1_v"], -36)
    assert_allclose(values["OpAmp1_i"], 0.48)
    assert_allclose(values["R1_i"], values["R2_i"])


@pytest.mark.parametrize("reference", [0, 1, -5])
def test_standalone_comparator_waveform_and_threshold_crossings(tmp_path, reference):
    data = circuit("Cmp1")
    data["blocks"][0]["parameters"]["Vref"] = reference
    model, values = simulate(tmp_path, data)
    assert list(model.blocks) == ["Cmp1"]
    cmp = model.components.Cmp1
    assert cmp.p.i == 0 and cmp.out.i == cmp.i
    assert cmp.law()[1] == sp.Piecewise(
        (cmp.Vps, cmp.p.v > cmp.Vref), (cmp.Vns, True))
    assert cmp.k.xreplace(model.parameter_values) == sp.Rational(
        reference + 15, 30)
    assert sp.simplify(cmp.R1 + cmp.R2) == cmp.R
    # One 100 ms period, with a 20 ms ramp on either side of the low plateau.
    ms = np.arange(1001) % 100
    voltage = np.interp(ms, [0, 15, 35, 65, 85, 100], [5, 5, -5, -5, 5, 5])
    assert_allclose(values["Cmp1_vIn"], voltage, atol=1e-12)
    assert_allclose(values["Cmp1_v"], np.where(voltage > reference, 15, -15))
    assert_allclose(values["Cmp1_i"], 0)
    assert_allclose(values["Cmp1_iDivider"], 0.03)


@pytest.mark.parametrize("method", ["euler", "rk4", "rk45", "radau"])
@pytest.mark.parametrize("reference", [0, 1, -5, 5])
def test_internal_switching_splits_steps_at_both_crossings(tmp_path, method, reference):
    data = circuit("Cmp1", "L1", "GND1", wires=[
                   ("Cmp1.out", "L1.p"), ("L1.n", "GND1.p")])
    data["blocks"][0]["parameters"]["Vref"] = reference
    data["settings"].update(solver=method, time_step=0.04, end_time=0.3)
    _, values = simulate(tmp_path, data)
    # Integrate the two constant levels over three periods, crossing step boundaries.
    high_fraction = 0 if reference == 5 else (0.5 - 0.2 * reference / 5)
    assert_allclose(values["L1_i"][-1], 0.3 * 15 *
                    (2 * high_fraction - 1) / 0.01, atol=1e-10)


def test_comparator_senses_divider_without_loading_it(tmp_path):
    data = circuit("Pulse1", "R1", "R2", "Cmp1", "R3", "GND1", wires=[
        ("Pulse1.n", "GND1.p"), ("Pulse1.p", "R1.p"), ("R1.n", "R2.p"),
        ("R2.n", "GND1.p"), ("R2.p", "Cmp1.p"), ("Cmp1.out",
                                                 "R3.p"), ("R3.n", "GND1.p"),
    ])
    data["blocks"][3]["parameters"].update(Vps=3.3, Vns=-2, Vref=2, R=530)
    data["settings"]["end_time"] = 0.01
    model, values = simulate(tmp_path, data)
    assert model.components.Cmp1.k.xreplace(
        model.parameter_values) == sp.Rational(40, 53)
    high = np.arange(11) % 10 < 5
    assert_allclose(values["Cmp1_vIn"], 2.5 * high)
    assert_allclose(values["R1_i"], values["R2_i"])
    assert_allclose(values["Cmp1_iDivider"], 0.01)
    output = np.where(high, 3.3, -2)
    assert_allclose(values["Cmp1_v"], output)
    assert_allclose(values["Cmp1_i"], -output / 100)
    assert_allclose(values["R3_v"], output)


@pytest.mark.parametrize("external", [False, True])
def test_comparator_input_and_output_share_the_reference_pin(tmp_path, external):
    wires = [("V1.n", "GND1.p"), ("V1.p", "Cmp1.ref"),
             ("Cmp1.out", "R1.p"), ("R1.n", "GND1.p")]
    if external:
        wires.append(("Cmp1.p", "GND1.p"))
    data = circuit("V1", "Cmp1", "R1", "GND1", wires=wires)
    data["settings"]["end_time"] = 0
    _, values = simulate(tmp_path, data)
    # With a 12 V bias, the grounded input is below the threshold. The
    # built-in waveform starts 5 V above the same reference.
    output = -15 if external else 15
    assert_allclose(values["Cmp1_vIn"], -12 if external else 5)
    assert_allclose(values["Cmp1_v"], output)
    assert_allclose(values["R1_v"], 12 + output)
    assert_allclose(values["V1_i"], -(12 + output) / 100)


def test_comparator_does_not_guess_an_algebraic_feedback_state(tmp_path):
    model = load_model(tmp_path, circuit(
        "Cmp1", wires=[("Cmp1.out", "Cmp1.p")]))
    with pytest.raises(NonExplicitSystemError):
        solve(model, SimulationSettings(end_time=0))


def test_nested_comparator_uses_external_pin_and_reports_measurements(tmp_path):
    child = circuit("Cmp1", wires=[("input.p", "Cmp1.p")])
    del child["settings"]
    child["connections"][0]["id"] = "internal"
    child["blocks"].append(dict(type="Port", id="input", name="Input", parameters={},
                                x=0, y=0, rotation=0, domain="electrical"))
    data = circuit("V1", "GND1", wires=[
                   ("V1.p", "Stage.input"), ("V1.n", "GND1.p")])
    data["blocks"].append(dict(type="Subsystem", id="Stage", name="Stage", parameters={},
                               x=0, y=0, rotation=0, diagram=child))
    data["settings"]["end_time"] = 0
    _, values = simulate(tmp_path, data)
    assert_allclose(values["Stage.Cmp1_vIn"], 12)
    assert_allclose(values["V1_i"], 0)
    viewer = create_viewer_app(tmp_path, build=False).test_client()
    info = viewer.get("/api/results/data?path=project").json
    assert {s["quantity"]: s["unit"] for s in info["signals"] if s["block"] == "Stage.Cmp1"} == {
        "v": "V", "i": "A", "vIn": "V", "iDivider": "A",
    }


def test_comparator_validates_simultaneous_controller_writes(tmp_path):
    data = circuit("Cmp1")
    data["blocks"][0]["controller"] = {"write": ["Vns", "Vref", "Vps"]}
    data["settings"]["end_time"] = 0.001
    data["controller_code"] = """
        if time == 0:
            Cmp1_Vns, Cmp1_Vref, Cmp1_Vps = 2, 2, 6
        else:
            Cmp1_Vns, Cmp1_Vref, Cmp1_Vps = 0, 5, 5
    """
    load_model(tmp_path, data)
    values = runner.run(tmp_path / "project").variables
    assert_allclose(values["Cmp1_v"], [6, 0])
    assert_allclose(values["Cmp1_iDivider"], [0.004, 0.005])
    data["controller_code"] = "Cmp1_Vref = Cmp1_Vps + 1"
    load_model(tmp_path, data, "invalid")
    with pytest.raises(ValueError, match="Cmp1.*Vref"):
        runner.run(tmp_path / "invalid")
