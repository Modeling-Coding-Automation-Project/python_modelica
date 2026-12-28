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
    gas = gas_properties.get_fluid(cfg)
    t, y = simulate(tmp_path, d)
    assert_allclose(y["GRes1_mA"], -.25)
    assert_allclose(y["GTank1_mA"], .25)
    assert_allclose(y["GTank1_HA"], .25*gas.h(900))
    mass = .1*y["GTank1_P"]/(gas.R*y["GTank1_T"])
    u = mass*np.array([gas.u(temp) for temp in y["GTank1_T"]])
    assert_allclose(mass, mass[0]+.25*t, rtol=1e-9)
    assert_allclose(u, u[0]+.25*t*gas.h(900), rtol=1e-8)


@pytest.mark.parametrize("connected", [False, True])
def test_combustor_energy_and_mass(tmp_path, connected):
    d = circuit("Burner1")
    b = d["blocks"][0]
    b["parameters"]["fuelFlow"] = .001
    heat = .98*43e6
    if connected:
        d = circuit("Burner1", "TLFlow1", "TLRes1", wires=[
            ("TLRes1.A", "TLFlow1.A"), ("TLFlow1.B", "Burner1.fuel")])
        d["settings"]["thermal_liquid_fluid"] = "JetA"
        liquid = get_fluid("JetA")
        d["blocks"][0]["parameters"]["fuelFlow"] = 1  # Ignored when connected
        d["blocks"][2]["parameters"]["temperature"] = 323.15
        flow = .001/liquid.density(323.15)
        d["blocks"][1]["parameters"]["flowRate"] = float(flow)
        heat += (liquid.energy(323.15)-liquid.energy(293.15))/liquid.density(323.15)
    t, y = simulate(tmp_path, d)
    gas = gas_properties.get_fluid(gas_properties.defaults())
    assert_allclose(y["Burner1_fuelRate"], .001)
    assert_allclose(y["Burner1_heatRate"], .001*.98*43e6)
    assert_allclose(y["Burner1_pfuel"], y["Burner1_P"]-101325, atol=1e-8)
    mass = y["Burner1_P"]*.1/(gas.R*y["Burner1_T"])
    u = mass*np.array([gas.u(temp) for temp in y["Burner1_T"]])
    assert_allclose(mass, mass[0]+.001*t, rtol=1e-9)
    assert_allclose(u, u[0]+.001*t*heat, rtol=1e-9)


def test_liquid_injection_follows_combustor_backpressure(tmp_path):
    d = circuit("TLRes1", "TLR1", "Burner1", wires=[
        ("TLRes1.A", "TLR1.A"), ("TLR1.B", "Burner1.fuel")])
    d["settings"]["thermal_liquid_fluid"] = "JetA"
    d["blocks"][1]["parameters"]["R"] = 1e11
    _, y = simulate(tmp_path, d)
    assert_allclose(y["Burner1_qfuel"], (100000-y["Burner1_pfuel"])/1e11)
    assert_allclose(y["Burner1_fuelRate"], 801.7*y["Burner1_qfuel"])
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
        ("GRes1.A", "GComp1.A"), ("GComp1.B", "Burner1.A"), ("Burner1.B", "GTurb1.A"),
        ("GTurb1.B", "GTank1.A"), ("GTank1.B", "GNozzle1.A"), ("GNozzle1.B", "GRes2.A"),
        ("GComp1.p", "J1.p"), ("J1.n", "GTurb1.p")])
    d["blocks"][2]["initial"] = dict(P=400000, T=1100)
    d["blocks"][4]["initial"] = dict(P=220000, T=850)
    d["blocks"][-1]["initial"] = dict(w=1000)
    _, y = simulate(tmp_path, d)
    for prefix in ("GComp1", "GTurb1"):
        assert_allclose(y[prefix+"_mA"], -y[prefix+"_mB"])
        assert_allclose(y[prefix+"_w"], y["J1_w"])
        assert_allclose(y[prefix+"_HA"]+y[prefix+"_HB"], -y[prefix+"_tau"]*y["J1_w"])
    assert np.all(y["GNozzle1_exitPressure"] > y["GRes2_pA"])
    assert_allclose(y["GNozzle1_thrust"], y["GNozzle1_mA"]*y["GNozzle1_exitVelocity"]
                    + .001*(y["GNozzle1_exitPressure"]-y["GRes2_pA"]))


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
