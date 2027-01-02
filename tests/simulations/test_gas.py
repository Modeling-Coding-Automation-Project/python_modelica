"""Gas junction balances, turbine shaft work and the thermal liquid fuel boundary."""

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.blocks import gas_properties
from src.python_modelica.blocks.electrical import validate_diagram
from src.python_modelica.blocks.thermal_liquid_properties import get_fluid
from src.python_modelica.simulations.runner import run
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit
from tests.support.models import generate, load_model, solve


def simulate(tmp_path, diagram):
    diagram["settings"].update(time_step=.001, end_time=.012)
    model = load_model(tmp_path, diagram)
    generate(model)
    direct = solve(model, SimulationSettings(**diagram["settings"]))
    result = run(tmp_path / "project")
    assert direct.variables.keys() == result.variables.keys()
    for key, series in direct.variables.items():
        assert_allclose(result.variables[key], series, atol=1e-9, err_msg=key)
    return result.time, result.variables


def test_fill_chamber_with_variable_heat_capacity(tmp_path):
    d = circuit("GRes1", "GFlow1", "GTank1", wires=[
        ("GRes1.A", "GFlow1.A"), ("GFlow1.B", "GTank1.A")])
    cfg = gas_properties.defaults()
    cfg["components"][0]["cp"] = [[200, 1000], [1500, 1800]]
    d["settings"]["gas"] = cfg
    d["blocks"][0]["parameters"]["temperature"] = 900
    d["blocks"][1]["parameters"]["massFlowRate"] = .25
    # Diagram saved before the heat port was available
    d["blocks"][2]["parameters"] = {"V": .1}
    gas = gas_properties.get_fluid(cfg)
    t, y = simulate(tmp_path, d)
    assert_allclose(y["GRes1_mA"], -.25)
    assert_allclose(y["GTank1_mA"], .25)
    assert_allclose(y["GTank1_HA"], .25 * gas.h(900))
    assert_allclose(y["GTank1_Q_flow"], 0)
    mass = .1 * y["GTank1_P"] / (gas.R * y["GTank1_T"])
    u = mass * np.array([gas.u(temp) for temp in y["GTank1_T"]])
    assert_allclose(mass, mass[0] + .25 * t, rtol=1e-9)
    assert_allclose(u, u[0] + .25 * t * gas.h(900), rtol=1e-8)


def test_gas_chamber_exchanges_heat_with_liquid(tmp_path):
    d = circuit("GTank1", "Rth1", "TLTank1", wires=[
        ("GTank1.heatPort", "Rth1.n"), ("Rth1.p", "TLTank1.heatPort")])
    d["blocks"][1]["parameters"]["R"] = .005
    d["blocks"][2]["initial"] = dict(T=340)
    cfg = gas_properties.defaults()
    cfg["components"][0]["cp"] = [[200, 1000], [1500, 1800]]
    d["settings"]["gas"] = cfg
    gas = gas_properties.get_fluid(cfg)
    _, y = simulate(tmp_path, d)
    temperature, pressure = y["GTank1_T"], y["GTank1_P"]
    assert temperature[-1] > temperature[0] and pressure[-1] > pressure[0]
    assert_allclose(y["GTank1_Q_flow"], (y["TLTank1_T"] - temperature) / .005)
    assert_allclose(y["GTank1_Q_flow"], -y["TLTank1_Q_flow"])
    mass = pressure * .1 / (gas.R * temperature)
    assert_allclose(mass, mass[0], rtol=1e-10)
    u = mass * np.array([gas.u(value) for value in temperature])
    assert_allclose(u - u[0], 4180 * (340 - y["TLTank1_T"]), atol=1e-8)


def test_gas_chamber_rejects_heat_to_keep_inflow_isothermal(tmp_path):
    d = circuit("GRes1", "GFlow1", "GTank1", "Tsrc1", "Tref1", wires=[
        ("GRes1.A", "GFlow1.A"), ("GFlow1.B", "GTank1.A"),
        ("GTank1.heatPort", "Tsrc1.p"), ("Tsrc1.n", "Tref1.p")])
    d["blocks"][0]["parameters"]["temperature"] = 500
    d["blocks"][1]["parameters"]["massFlowRate"] = .25
    d["blocks"][3]["parameters"]["T0"] = 320
    gas = gas_properties.get_fluid(gas_properties.defaults())
    t, y = simulate(tmp_path, d)
    assert_allclose(y["GTank1_T"], 320)
    assert_allclose(y["GTank1_TB"], 320)
    assert_allclose(y["GTank1_P"], 101325 + .25 * t * gas.R * 320 / .1)
    assert_allclose(y["GTank1_Q_flow"], .25 * (gas.u(320) - gas.h(500)))


def test_delayed_heat_changes_both_pressure_and_temperature(tmp_path):
    d = circuit("GTank1", "Qsrc1", "Tref1", wires=[
        ("GTank1.heatPort", "Qsrc1.n"), ("Qsrc1.p", "Tref1.p")])
    d["blocks"][0]["parameters"].update(delaySteps=2, timeConstant=.003)
    d["blocks"][1]["parameters"]["Q0"] = 1000
    d["settings"].update(solver="rk45", max_step=.0001)
    gas = gas_properties.get_fluid(gas_properties.defaults())
    t, y = simulate(tmp_path, d)
    assert_allclose(y["GTank1_Q_flow"], 1000)
    mass = .1 * y["GTank1_P"] / (gas.R * y["GTank1_T"])
    assert_allclose(mass, mass[0], rtol=1e-10)
    u = mass * np.array([gas.u(value) for value in y["GTank1_T"]])
    age = np.maximum(t - .002, 0)
    assert_allclose(u - u[0], 1000 * (age + .003 *
                    np.expm1(-age / .003)), atol=1e-8)


@pytest.mark.parametrize("connected", [False, True])
def test_combustor_energy_and_mass(tmp_path, connected):
    d = circuit("Burner1")
    b = d["blocks"][0]
    b["parameters"]["fuelFlow"] = .001
    heat = .98 * 43e6
    if connected:
        d = circuit("Burner1", "TLFlow1", "TLRes1", wires=[
            ("TLRes1.A", "TLFlow1.A"), ("TLFlow1.B", "Burner1.fuel")])
        d["settings"]["thermal_liquid_fluid"] = "JetA"
        liquid = get_fluid("JetA")
        d["blocks"][0]["parameters"]["fuelFlow"] = 1  # Ignored when connected
        d["blocks"][2]["parameters"]["temperature"] = 323.15
        flow = .001 / liquid.density(323.15)
        d["blocks"][1]["parameters"]["flowRate"] = float(flow)
        heat += (liquid.energy(323.15) - liquid.energy(293.15)) / \
            liquid.density(323.15)
    t, y = simulate(tmp_path, d)
    gas = gas_properties.get_fluid(gas_properties.defaults())
    assert_allclose(y["Burner1_fuelRate"], .001)
    assert_allclose(y["Burner1_heatRate"], .001 * .98 * 43e6)
    assert_allclose(y["Burner1_pfuel"], y["Burner1_P"] - 101325, atol=1e-8)
    mass = y["Burner1_P"] * .1 / (gas.R * y["Burner1_T"])
    u = mass * np.array([gas.u(temp) for temp in y["Burner1_T"]])
    assert_allclose(mass, mass[0] + .001 * t, rtol=1e-9)
    assert_allclose(u, u[0] + .001 * t * heat, rtol=1e-9)


def test_liquid_injection_follows_combustor_backpressure(tmp_path):
    d = circuit("TLRes1", "TLR1", "Burner1", wires=[
        ("TLRes1.A", "TLR1.A"), ("TLR1.B", "Burner1.fuel")])
    d["settings"]["thermal_liquid_fluid"] = "JetA"
    d["blocks"][1]["parameters"]["R"] = 1e11
    _, y = simulate(tmp_path, d)
    assert_allclose(y["Burner1_qfuel"], (100000 - y["Burner1_pfuel"]) / 1e11)
    assert_allclose(y["Burner1_fuelRate"], 801.7 * y["Burner1_qfuel"])
    assert y["Burner1_fuelRate"][0] > y["Burner1_fuelRate"][-1] > 0


def test_reverse_orifice_and_nozzle_backpressure(tmp_path):
    d = circuit("GRes1", "GRes2", "GOrifice1", "GNozzle1", wires=[
        ("GRes1.A", "GOrifice1.A"), ("GRes2.A", "GOrifice1.B"),
        ("GRes1.A", "GNozzle1.A"), ("GRes2.A", "GNozzle1.B")])
    d["blocks"][1]["parameters"].update(pressure=250000, temperature=550)
    _, y = simulate(tmp_path, d)
    assert_allclose(y["GNozzle1_thrust"], 0)
    assert_allclose(y["GNozzle1_mA"], 0)
    assert_allclose(y["GOrifice1_TA"], 550)
    assert_allclose(y["GOrifice1_HA"], -y["GOrifice1_HB"])
    assert np.all(y["GOrifice1_mA"] < 0)


def test_shaft_work_and_exhaust_pressure_thrust(tmp_path):
    d = circuit("GRes1", "GComp1", "Burner1", "GTurb1", "GTank1", "GNozzle1", "GRes2", "J1", wires=[
        ("GRes1.A", "GComp1.A"), ("GComp1.B",
                                  "Burner1.A"), ("Burner1.B", "GTurb1.A"),
        ("GTurb1.B", "GTank1.A"), ("GTank1.B",
                                   "GNozzle1.A"), ("GNozzle1.B", "GRes2.A"),
        ("GComp1.p", "J1.p"), ("J1.n", "GTurb1.p")])
    d["blocks"][2]["initial"] = dict(P=400000, T=1100)
    d["blocks"][4]["initial"] = dict(P=220000, T=850)
    d["blocks"][-1]["initial"] = dict(w=1000)
    _, y = simulate(tmp_path, d)
    for prefix in ("GComp1", "GTurb1"):
        assert_allclose(y[prefix + "_mA"], -y[prefix + "_mB"])
        assert_allclose(y[prefix + "_w"], y["J1_w"])
        assert_allclose(y[prefix + "_HA"] + y[prefix +
                        "_HB"], -y[prefix + "_tau"] * y["J1_w"])
    assert np.all(y["GNozzle1_exitPressure"] > y["GRes2_pA"])
    assert_allclose(y["GNozzle1_thrust"], y["GNozzle1_mA"] * y["GNozzle1_exitVelocity"]
                    + .001 * (y["GNozzle1_exitPressure"] - y["GRes2_pA"]))


def test_invalid_gas_parameters():
    d = circuit("GTank1")
    d["blocks"][0]["initial"] = dict(P=-1)
    with pytest.raises(ValueError, match="GTank1"):
        validate_diagram(d)
    d = circuit("GComp1")
    d["blocks"][0]["parameters"]["efficiency"] = 0
    with pytest.raises(ValueError, match="GComp1"):
        validate_diagram(d)


@pytest.mark.parametrize("names, wires", [
    (("GRes1", "GTank1"), [("GRes1.A", "GTank1.A")]),
    (("GRes1", "GNozzle1"), [("GRes1.A", "GNozzle1.A")]),
    (("Burner1", "Burner2"), [("Burner1.fuel", "Burner2.fuel")]),
])
def test_undefined_or_conflicting_junction_pressure(tmp_path, names, wires):
    model = load_model(tmp_path, circuit(*names, wires=wires))
    with pytest.raises(ValueError):
        model.generate()


@pytest.mark.parametrize("port", ["p", "n", None])
def test_nozzle_reaction_on_a_translational_mass_and_unused_output(tmp_path, port):
    wires = [("GRes1.A", "GNozzle1.A"), ("GNozzle1.B", "GRes2.A")]
    if port:
        wires.append(("GNozzle1." + port, "M1.p"))
    d = circuit("GRes1", "GNozzle1", "GRes2", *
                (["M1"] if port else []), wires=wires)
    d["blocks"][0]["parameters"].update(pressure=2e5, temperature=800)
    d["blocks"][2]["parameters"]["pressure"] = 1e5
    # A legacy pressure-only nozzle has no delay settings or initial motion.
    d["blocks"][1]["parameters"] = dict(area=.01)
    if port:
        d["blocks"][3]["parameters"]["m"] = 100
    t, y = simulate(tmp_path, d)
    force = y["GNozzle1_thrust"]
    assert_allclose(force, 1521.64, atol=.01)
    assert_allclose(y["GNozzle1_f"], -force)
    if port:
        sign = 1 if port == "p" else -1
        assert_allclose(y["M1_v"], sign * force * t / 100)
        assert_allclose(y["GNozzle1_v"], sign * y["M1_v"])
    else:
        assert_allclose(y["GNozzle1_v"], 0)
        assert_allclose(y["GNozzle1_s"], 0)


def test_nozzle_delay_affects_transmitted_force_only(tmp_path):
    d = circuit("GRes1", "GNozzle1", "GRes2", "M1", wires=[
        ("GRes1.A", "GNozzle1.A"), ("GNozzle1.B", "GRes2.A"), ("GNozzle1.p", "M1.p")])
    d["blocks"][0]["parameters"].update(pressure=2e5, temperature=800)
    d["blocks"][1]["parameters"]["delaySteps"] = 2
    d["blocks"][3]["parameters"]["m"] = 10
    t, y = simulate(tmp_path, d)
    force = y["GNozzle1_thrust"]
    assert np.all(force > 0)
    assert_allclose(-y["GNozzle1_f"], np.r_[0, 0, force[:-2]])
    assert_allclose(y["M1_v"], force * np.maximum(t - .002, 0) / 10)


def test_jets_follow_depleting_plenum_and_do_not_anchor_free_frames(tmp_path):
    # A, B and both jets see the same gas conditions as the standalone nozzle.
    # Each jet has a different axis and only one of its frames connected.
    d = circuit("GTank1", "GRes1", "JetForce1", "JetForce2", "GNozzle1", "Body1", wires=[
        ("GTank1.A", "JetForce1.A"), ("JetForce1.B", "GRes1.A"),
        ("GTank1.A", "JetForce2.A"), ("JetForce2.B", "GRes1.A"),
        ("GTank1.A", "GNozzle1.A"), ("GNozzle1.B", "GRes1.A"),
        ("JetForce1.frame_a", "Body1.frame_a"), ("JetForce2.frame_b", "Body1.frame_a")])
    d["settings"].update(gravity=0, solver="rk4")
    tank, _, first, second, _, body = d["blocks"]
    tank["initial"] = dict(P=4e5, T=650)
    tank["parameters"]["V"] = .04
    first["parameters"]["intakeDrag"] = 7
    second["parameters"].update(area=.0005, nx=0, ny=-2)
    body["parameters"].update(m=5, r_CM_x=0, r_CM_y=0, r_CM_z=0)
    t, y = simulate(tmp_path, d)
    for key in ("mA", "HA", "HB", "thrust", "exitVelocity", "exitPressure", "exitTemperature"):
        assert_allclose(y["JetForce1_" + key], y["GNozzle1_" + key])
    thrust = y["JetForce1_thrust"]
    assert thrust[0] > thrust[-1] > 7
    assert_allclose(y["GTank1_mA"], -2.5 * y["GNozzle1_mA"])
    assert_allclose(y["JetForce1_fx"], thrust - 7)
    assert_allclose(y["JetForce2_fy"], -.5 * thrust)
    # A held force from the preceding tick would miss this impulse.
    impulse = (thrust[0] + thrust[-1] + 4 *
               thrust[1::2].sum() + 2 * thrust[2:-1:2].sum()) * t[1] / 3
    assert_allclose(5 * y["Body1_vx"][-1], impulse - 7 * t[-1])
    assert_allclose(5 * y["Body1_vy"][-1], -.5 * impulse)


def test_reaction_jet_can_open_and_close_under_pressure(tmp_path):
    d = circuit("GRes1", "JetForce1", "GRes2", "Body1", wires=[
        ("GRes1.A", "JetForce1.A"), ("JetForce1.B", "GRes2.A"),
        ("JetForce1.frame_a", "Body1.frame_a")])
    d["blocks"][0]["parameters"].update(pressure=3e5, temperature=600)
    jet = d["blocks"][1]
    jet["parameters"]["area"] = 0
    jet["controller"] = {"write": ["area"]}
    d["controller_code"] = "JetForce1_area = .001 if .004 <= time < .008 else 0."
    d["settings"].update(time_step=.001, end_time=.012)
    load_model(tmp_path, d)
    result = run(tmp_path / "project")
    t, y = result.time, result.variables
    opened = (t >= .004) & (t < .008)
    for key in ("mA", "HA", "exitVelocity", "thrust", "fx"):
        assert_allclose(y["JetForce1_" + key][~opened], 0)
        assert np.all(y["JetForce1_" + key][opened] > 0)
    assert_allclose(y["JetForce1_exitPressure"]
                    [~opened], y["GRes2_pA"][~opened])
    assert_allclose(y["JetForce1_exitTemperature"][~opened], 600)


def test_jet_axis_and_drag_validation():
    d = circuit("JetForce1")
    jet, = d["blocks"]
    for invalid in (dict(nx=0), dict(intakeDrag=-1), dict(area=-.001)):
        with pytest.raises(ValueError, match="JetForce1"):
            validate_diagram(
                {**d, "blocks": [{**jet, "parameters": jet["parameters"] | invalid}]})
    jet["controller"] = {"write": ["nx"]}
    with pytest.raises(ValueError, match="JetForce1"):
        validate_diagram(d)
