"""Two-phase equilibrium, port balances and coupled thermal simulation."""

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.blocks.water import properties, receiver_state, saturation
from src.python_modelica.simulations.runner import _load_simulator, run
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit
from tests.support.models import generate, inspect_steps, load_model, solve


def simulate(tmp_path, diagram, **settings):
    diagram["settings"].update(time_step=.025, end_time=1)
    diagram["settings"].update(settings)
    model = load_model(tmp_path, diagram)
    generate(model)
    direct = solve(model, SimulationSettings(**diagram["settings"]))
    result = run(tmp_path / "project")
    assert_allclose(result.time, direct.time)
    for key, values in direct.variables.items():
        assert_allclose(result.variables[key], values, atol=1e-8, err_msg=key)
    return result.time, result.variables


@pytest.mark.parametrize("pressure", [1e3, 2000, 101325, 342000, 5e6, 1e7])
def test_receiver_reconstructs_liquid_wet_and_vapor_states(pressure):
    ts, hf, hg, vf, vg = saturation(pressure)
    for h in [hf * .9, hf, (hf + hg) / 2, hg, hg + 1e5]:
        t, x, v = properties(pressure, h)
        p, enthalpy, temp, quality, level, liquid, vapor = receiver_state(
            1, h - pressure * v, v)
        assert_allclose([p, enthalpy, temp, quality], [
                        pressure, h, t, x], atol=.01, rtol=1e-7)
        if 0 < x < 1:
            assert_allclose([t, level, liquid, vapor], [
                            ts, vf / (vf + vg), hf, hg])
        else:
            assert_allclose([level, liquid, vapor], [1 - x, h, h])


def test_throttling_and_mixing_conserve_energy_and_mass(tmp_path):
    diagram = circuit("TPRes1", "TPR1", "TPRes2", "TPValve1", "TPFlow1", "TPRes3", wires=[
        ("TPRes1.A", "TPR1.A"), ("TPR1.B", "TPFlow1.A"),
        ("TPRes2.A", "TPValve1.A"), ("TPValve1.B", "TPFlow1.A"),
        ("TPFlow1.B", "TPRes3.A")])
    hot, _, cold, valve, flow, _ = diagram["blocks"]
    hot["parameters"].update(pressure=201325, specificEnthalpy=450000)
    cold["parameters"].update(pressure=201325, specificEnthalpy=150000)
    valve["parameters"]["opening"] = .5
    flow["parameters"]["massFlowRate"] = .015
    _, y = simulate(tmp_path, diagram)
    assert_allclose(y["TPR1_mA"], .01)
    assert_allclose(y["TPValve1_mA"], .005)
    assert_allclose(y["TPR1_HB"], -4500)
    assert_allclose(y["TPFlow1_HA"], 5250)
    assert_allclose(y["TPFlow1_pA"], 101325)
    for key in ["p", "u", "x", "T"]:
        assert_allclose(y["TPR1_" + key + "B"], y["TPFlow1_" + key + "A"])
    for key in ["m", "H"]:
        assert_allclose(y["TPR1_" + key + "B"] +
                        y["TPValve1_" + key + "B"], -y["TPFlow1_" + key + "A"])


def test_pressure_drop_flashes_water(tmp_path):
    diagram = circuit("TPRes1", "TPR1", "TPRes2", wires=[
        ("TPRes1.A", "TPR1.A"), ("TPR1.B", "TPRes2.A")])
    diagram["blocks"][0]["parameters"].update(
        pressure=2e5, specificEnthalpy=450000)
    _, y = simulate(tmp_path, diagram)
    assert_allclose(y["TPR1_xA"], 0)
    assert_allclose(y["TPR1_xB"], (450000 - 418990.72) / 2256540.75)
    assert_allclose(y["TPR1_HB"], -y["TPR1_HA"])


@pytest.mark.parametrize("speed, vapor, reverse", [
    (0, True, False), (150, True, False), (300, True, False),
    (150, False, False), (150, True, True),
])
def test_turbine_converts_only_forward_steam_expansion_to_work(tmp_path, speed, vapor, reverse):
    data = circuit("TPRes1", "Turbine1", "TPRes2", "Omega1", "RRef1", wires=[
        ("TPRes1.A", "Turbine1.A"), ("Turbine1.B", "TPRes2.A"),
        ("Turbine1.p", "Omega1.p"), ("Turbine1.n", "RRef1.p"), ("Omega1.n", "RRef1.p")])
    inlet, turbine, outlet, drive, _ = data["blocks"]
    if reverse:
        inlet, outlet = outlet, inlet
    h = saturation(1e6)[2] if vapor else 300000
    inlet["parameters"].update(pressure=1e6, specificEnthalpy=h)
    outlet["parameters"]["pressure"] = 1e5
    turbine["parameters"].update(R=9e7, nominalSpeed=150)
    drive["parameters"]["w0"] = speed
    _, y = simulate(tmp_path, data, end_time=.1)
    assert "Turbine1_shaftPower" not in y
    torque = -y["Turbine1_tau"]
    power = torque * y["Turbine1_w"]
    assert_allclose(y["Turbine1_mA"], -.01 if reverse else .01)
    assert_allclose(y["Omega1_tau"], torque)
    assert_allclose(power, speed * torque)
    assert_allclose(y["Turbine1_HA"] + y["Turbine1_HB"], power, atol=1e-9)
    assert_allclose(y[outlet["name"] + "_HA"], .01 * h - power)
    if vapor and not reverse and speed < 300:
        assert np.all(torque > 0)
        if speed == 150:
            assert np.all((power > 3000) & (power < 3400))
            hf, hg = saturation(1e5)[1:3]
            outlet_h = y["Turbine1_HB"] / y["Turbine1_mB"]
            assert np.all((hf < outlet_h) & (outlet_h < hg))
    else:
        assert_allclose(torque, 0)


@pytest.mark.parametrize("delay, lag", [(0, 0), (1, .025)])
def test_turbines_in_series_start_a_common_shaft_from_rest(tmp_path, delay, lag):
    data = circuit("TPRes1", "Turbine1", "Turbine2", "TPRes2", "J1", "RRef1", wires=[
        ("TPRes1.A", "Turbine1.A"), ("Turbine1.B",
                                     "Turbine2.A"), ("Turbine2.B", "TPRes2.A"),
        ("Turbine1.p", "J1.p"), ("Turbine2.p", "J1.p"),
        ("Turbine1.n", "RRef1.p"), ("Turbine2.n", "RRef1.p")])
    inlet, first, second, outlet, _, _ = data["blocks"]
    inlet["parameters"].update(
        pressure=1e6, specificEnthalpy=saturation(1e6)[2])
    outlet["parameters"]["pressure"] = 1e5
    for stage in (first, second):
        stage["parameters"].update(
            R=4.5e7, nominalSpeed=150, delaySteps=delay, timeConstant=lag)
    _, y = simulate(tmp_path, data, time_step=.01, end_time=.1)
    assert_allclose(y["J1_w"][:delay + 1], 0)
    assert np.all(np.diff(y["J1_w"][delay:]) > 0)
    assert_allclose(y["Turbine1_HB"], -y["Turbine2_HA"])
    assert_allclose(y["Turbine1_uB"], y["Turbine2_uA"])
    assert_allclose(y["Turbine1_pB"], y["Turbine2_pA"])
    if not delay:
        power = sum(-y[f"Turbine{i}_tau"] * y[f"Turbine{i}_w"] for i in (1, 2))
        assert_allclose(power, -y["TPRes1_HA"] - y["TPRes2_HA"], atol=1e-9)


def test_constant_mass_chamber_reverse_flow_and_cooling(tmp_path):
    diagram = circuit("TPRes1", "TPTank1", "TPR1", "TPRes2", "Qsrc1", "Tref1", wires=[
        ("TPRes1.A", "TPTank1.A"), ("TPTank1.B", "TPR1.A"), ("TPR1.B", "TPRes2.A"),
        ("TPTank1.heatPort", "Qsrc1.n"), ("Qsrc1.p", "Tref1.p")])
    _, tank, _, source, heater, _ = diagram["blocks"]
    tank["initial"] = {"h": 2700000}
    source["parameters"].update(pressure=201325, specificEnthalpy=100000)
    heater["parameters"]["Q0"] = -500
    t, y = simulate(tmp_path, diagram, solver="rk45",
                    domain_time_steps={"twoPhaseFluid": .1, "thermal": .05})
    assert_allclose(y["TPTank1_mA"], -.01)
    assert_allclose(y["TPTank1_Q_flow"], -500)
    assert_allclose(y["TPTank1_h"], 50000 + 2650000 *
                    np.exp(-.1 * t), rtol=2e-6)
    assert y["TPTank1_x"][0] == 1 and y["TPTank1_x"][-1] < .92


def test_rigid_receiver_separates_outlets_and_balances_mass_and_energy(tmp_path):
    data = circuit("TPRec1", "TPRes1", "TPRes2", "TPFlow1", "TPFlow2", "Tref1", "Qsrc1", wires=[
        ("TPRec1.BL", "TPFlow1.A"), ("TPFlow1.B", "TPRes1.A"),
        ("TPRec1.AV", "TPFlow2.A"), ("TPFlow2.B", "TPRes2.A"),
        ("TPRec1.heatPort", "Qsrc1.n"), ("Qsrc1.p", "Tref1.p")])
    data["blocks"][-1]["parameters"]["Q0"] = 5000
    t, y = simulate(tmp_path, data, solver="euler")
    assert_allclose(y["TPRec1_M"], 1 - .002 * t)
    assert_allclose(y["TPRec1_mAL"], 0)
    assert_allclose(y["TPRec1_xBL"], 0)
    assert_allclose(y["TPRec1_xAV"], 1)
    assert_allclose(y["TPRec1_HAV"], -y["TPFlow2_HA"])
    assert_allclose(np.diff(y["TPRec1_U"]) / np.diff(t),
                    (5000 + y["TPRec1_HAV"] + y["TPRec1_HBL"])[:-1])
    assert_allclose(y["TPRec1_h"] * y["TPRec1_M"],
                    y["TPRec1_U"] + .01 * y["TPRec1_pAL"])
    assert np.all(np.diff(y["TPRec1_T"]) > 0)
    assert "TPRec1_level" not in y
    level = inspect_steps(tmp_path / "project").variables["TPRec1_level"]
    assert np.all(np.diff(level) < 0)


def test_controller_shuts_valve_and_reverses_flow(tmp_path):
    diagram = circuit("TPRes1", "TPValve1", "TPRes2", wires=[
        ("TPRes1.A", "TPValve1.A"), ("TPValve1.B", "TPRes2.A")])
    diagram["settings"].update(end_time=.002)
    a, valve, b = diagram["blocks"]
    a["controller"] = {"write": ["pressure"]}
    b["parameters"]["specificEnthalpy"] = 2700000
    valve["controller"] = {"read": ["pA", "uB", "mA",
                                    "HA", "TA", "xB"], "write": ["opening"]}
    diagram["controller_code"] = """
        TPRes1_pressure = 201325 if time < .002 else 91325
        TPValve1_opening = 0 if .001 <= time < .002 else 1
    """
    load_model(tmp_path, diagram)
    y = run(tmp_path / "project").variables
    assert_allclose(y["TPValve1_opening"], [1, 0, 1])
    assert_allclose(y["TPValve1_mA"], [.01, 0, -.001])
    assert_allclose(y["TPValve1_HA"], [836, 0, -2700])
    assert_allclose(y["TPValve1_xA"][-1], 1)


def test_cannot_force_nonzero_mass_flow_into_closed_branch(tmp_path):
    load_model(tmp_path, circuit("TPFlow1"))
    with pytest.raises(ValueError, match="二相流体"):
        run(tmp_path / "project")


@pytest.mark.parametrize("name", ["TPTank1", "TPRec1"])
def test_heat_transfer_through_thermal_resistance_conserves_energy(tmp_path, name):
    diagram = circuit(name, "Rth1", "Mass1", wires=[
        (name + ".heatPort", "Rth1.n"), ("Rth1.p", "Mass1.p")])
    source = diagram["blocks"][-1]
    source["initial"] = {"T": 400}
    source["parameters"].update(m=1, c=100)
    _, y = simulate(tmp_path, diagram)
    energy = .1 * y["TPTank1_h"] if name == "TPTank1" else y["TPRec1_U"]
    assert np.all(y[name + "_Q_flow"] > 0)
    assert_allclose(energy - energy[0], 100 * (400 - y["Mass1_T"]), atol=1e-8)


def test_heat_stores_require_a_thermal_resistance(tmp_path):
    diagram = circuit("TPTank1", "Mass1", wires=[
                      ("TPTank1.heatPort", "Mass1.p")])
    model = load_model(tmp_path, diagram)
    with pytest.raises(ValueError, match="熱抵抗"):
        model.generate()


def test_loop_without_storage_or_pressure_source(tmp_path):
    diagram = circuit("TPFlow1", "TPR1", wires=[
        ("TPFlow1.B", "TPR1.A"), ("TPR1.B", "TPFlow1.A")])
    _, y = simulate(tmp_path, diagram)
    assert_allclose(y["TPR1_mA"], .001)
    assert_allclose(y["TPR1_HA"], 83.6)
    assert_allclose(y["TPR1_pA"] - y["TPR1_pB"], 1e4)


def test_r134a_chamber_evaporates_at_atmospheric_pressure(tmp_path):
    diagram = circuit("TPTank1", "Qsrc1", "Tref1", wires=[
        ("TPTank1.heatPort", "Qsrc1.n"), ("Qsrc1.p", "Tref1.p")])
    diagram["blocks"][1]["parameters"]["Q0"] = 23000
    t, y = simulate(tmp_path, diagram, two_phase_fluid="R134a")
    # The 0.1 kg charge starts subcooled and finishes superheated.
    h = 159432 + 23000 * t / .1
    assert_allclose(y["TPTank1_h"], h)
    assert_allclose(y["TPTank1_pA"], 101325)
    ts, hf, hg = 247.076, 165810.21, 382778.81
    assert_allclose(y["TPTank1_x"], np.clip(
        (h - hf) / (hg - hf), 0, 1), atol=1e-7)
    temperature = y["TPTank1_T"]
    assert temperature[0] < ts < temperature[-1]
    assert_allclose(temperature[(hf < h) & (h < hg)], ts, atol=.001)


def test_r744_receiver_heating_preserves_mass_and_separates_phases(tmp_path):
    diagram = circuit("TPRec1", "Qsrc1", "Tref1", wires=[
        ("TPRec1.heatPort", "Qsrc1.n"), ("Qsrc1.p", "Tref1.p")])
    diagram["blocks"][1]["parameters"]["Q0"] = 1000
    t, y = simulate(tmp_path, diagram, two_phase_fluid="R744",
                    solver="rk45", end_time=.1)
    assert_allclose(y["TPRec1_M"], 1)
    assert_allclose(y["TPRec1_U"], 180870 + 1000 * t)
    assert_allclose(y["TPRec1_pAL"][0], 1e6, atol=5)
    assert np.all(np.diff(y["TPRec1_pAL"]) > 0)
    assert_allclose(y["TPRec1_T"][0], 233.028, atol=.001)
    assert_allclose(y["TPRec1_xAL"], 0)
    assert_allclose(y["TPRec1_xAV"], 1)


def test_generated_loops_keep_their_own_fluid_without_pressure_boundaries(tmp_path):
    diagram = circuit("TPFlow1", "TPR1", wires=[
        ("TPFlow1.B", "TPR1.A"), ("TPR1.B", "TPFlow1.A")])
    diagram["settings"]["two_phase_fluid"] = "R744"
    load_model(tmp_path, diagram, "co2")
    co2 = _load_simulator(tmp_path / "co2")
    del diagram["settings"]["two_phase_fluid"]
    load_model(tmp_path, diagram, "water")
    water = _load_simulator(tmp_path / "water")
    co2.step()
    water.step()
    assert_allclose([co2.TPFlow1_pA, co2.TPR1_HA], [1e6, 102.664])
    assert_allclose([water.TPFlow1_pA, water.TPR1_HA], [101325, 83.6])


def test_reservoir_controller_checks_selected_pressure_range_before_write(tmp_path):
    diagram = circuit("TPRes1")
    diagram["settings"]["two_phase_fluid"] = "R744"
    reservoir = diagram["blocks"][0]
    reservoir["parameters"].update(pressure=1e6, specificEnthalpy=102664)
    reservoir["controller"] = {"write": ["pressure"]}
    diagram["controller_code"] = "TPRes1_pressure = 1000000 if time == 0 else 101325"
    load_model(tmp_path, diagram)
    simulator = _load_simulator(tmp_path / "project")
    with pytest.raises(ValueError, match="R744"):
        simulator.step()
    assert simulator.TPRes1_pressure == 1e6
