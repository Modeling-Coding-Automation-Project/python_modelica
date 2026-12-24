"""Pressure, flow, mixing, thermal storage and heat exchange of liquid water."""

from math import pi

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.simulations.runner import run
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit
from tests.support.models import generate, load_model, solve


def simulate(tmp_path, diagram, **settings):
    diagram["settings"].update(time_step=.01, end_time=.1)
    diagram["settings"].update(settings)
    model = load_model(tmp_path, diagram)
    generate(model)
    direct = solve(model, SimulationSettings(**diagram["settings"]))
    result = run(tmp_path / "project")
    assert_allclose(result.time, direct.time)
    for key, series in direct.variables.items():
        assert_allclose(result.variables[key], series, atol=1e-9, err_msg=key)
    return result.time, result.variables


@pytest.mark.parametrize("direction", [1, -1])
def test_laminar_pipe_transports_upstream_water(tmp_path, direction):
    data = circuit("TLRes1", "TLPipe1", "TLRes2", wires=[
        ("TLRes1.A", "TLPipe1.A"), ("TLPipe1.B", "TLRes2.A")])
    src, pipe, drain = data["blocks"]
    src["parameters"].update(pressure=10*direction, temperature=310)
    drain["parameters"].update(pressure=0, temperature=330)
    pipe["initial"] = {"T": 300}
    t, y = simulate(tmp_path, data)
    flow = 10*pi*.01**4 / (128*.001)
    volume = pi*.01**2/4
    temperature = 310 if direction > 0 else 330
    expected = temperature + (300-temperature)*np.exp(-t*flow/volume)
    assert_allclose(y["TLPipe1_qA"], direction*flow)
    assert_allclose(y["TLPipe1_T"], expected)
    assert_allclose(y["TLRes1_TA"], 310 if direction > 0 else expected)
    assert_allclose(y["TLRes2_TA"], expected if direction > 0 else 330)
    assert_allclose(y["TLPipe1_HA"], -y["TLRes1_HA"])
    assert_allclose(y["TLPipe1_HB"], -y["TLRes2_HA"])


def test_flow_weighted_mixing_at_branch(tmp_path):
    data = circuit("TLRes1", "TLFlow1", "TLRes2", "TLR1", "TLTank1", "TLRes3", wires=[
        ("TLRes1.A", "TLFlow1.A"), ("TLRes2.A", "TLR1.A"), ("TLFlow1.B", "TLTank1.A"),
        ("TLR1.B", "TLTank1.A"), ("TLTank1.B", "TLRes3.A")])
    hot, source, cold, _, tank, drain = data["blocks"]
    hot["parameters"]["temperature"] = 340
    source["parameters"]["flowRate"] = .0003
    cold["parameters"]["temperature"] = 300
    tank["initial"] = {"T": 310}
    drain["parameters"]["pressure"] = 0
    t, y = simulate(tmp_path, data, solver="rk45")
    assert_allclose(y["TLTank1_qA"], .0004)
    assert_allclose(y["TLTank1_TA"], 330)
    assert_allclose(y["TLTank1_HA"] + y["TLFlow1_HB"] + y["TLR1_HB"], 0, atol=1e-8)
    assert_allclose(y["TLTank1_T"], 330 - 20*np.exp(-.4*t))


def test_heat_port_and_zero_flow(tmp_path):
    data = circuit("TLTank1", "Qsrc1", "Tref1", wires=[
        ("Qsrc1.p", "Tref1.p"), ("Qsrc1.n", "TLTank1.heatPort")])
    data["blocks"][1]["parameters"]["Q0"] = 4180
    t, y = simulate(tmp_path, data, domain_time_steps={"thermalLiquid": .1, "thermal": .05})
    assert_allclose(y["TLTank1_Q_flow"], 4180)
    assert_allclose(y["TLTank1_T"], 293.15 + t)
    assert_allclose(y["TLTank1_TA"], y["TLTank1_T"])
    assert_allclose(y["TLTank1_HA"], 0)
    assert_allclose(y["TLTank1_HB"], 0)


def test_closed_loop_pump_moves_heat_between_storages(tmp_path):
    data = circuit("TLPump1", "TLR1", "TLTank1", "TLTank2", wires=[
        ("TLPump1.B", "TLR1.A"), ("TLR1.B", "TLTank1.A"),
        ("TLTank1.B", "TLTank2.A"), ("TLTank2.B", "TLPump1.A")])
    data["blocks"][2]["initial"] = {"T": 330}
    data["blocks"][3]["initial"] = {"T": 290}
    t, y = simulate(tmp_path, data)
    assert_allclose(y["TLPump1_pB"] - y["TLPump1_pA"], 1e5)
    assert_allclose(y["TLPump1_qA"], .0001)
    assert_allclose(y["TLTank1_T"] + y["TLTank2_T"], 620)
    assert_allclose(y["TLTank1_T"] - y["TLTank2_T"], 40*np.exp(-.2*t))


def test_controller_closes_valve_and_reverses_flow(tmp_path):
    data = circuit("TLRes1", "TLValve1", "TLTank1", "TLRes2", wires=[
        ("TLRes1.A", "TLValve1.A"), ("TLValve1.B", "TLTank1.A"), ("TLTank1.B", "TLRes2.A")])
    data["settings"]["end_time"] = .002
    left, valve, tank, right = data["blocks"]
    left["parameters"]["temperature"] = 330
    left["controller"] = {"write": ["pressure"]}
    right["parameters"].update(pressure=0, temperature=280)
    valve["controller"] = {"write": ["opening"]}
    tank["controller"] = {"read": ["TA", "TB", "T", "qA", "HA"]}
    data["controller_code"] = """
        TLRes1_pressure = 1e5 if time < .002 else -1e5
        TLValve1_opening = 0 if .001 <= time < .002 else .5
    """
    load_model(tmp_path, data)
    y = run(tmp_path / "project").variables
    assert_allclose(y["TLValve1_opening"], [.5, 0, .5])
    assert_allclose(y["TLTank1_qA"], [5e-5, 0, -5e-5])
    assert_allclose(y["TLTank1_TA"][0], 330)
    assert_allclose(y["TLTank1_HA"][1], 0)
    assert_allclose(y["TLTank1_TB"][-1], 280)
    assert_allclose(y["TLRes1_TA"][-1], y["TLTank1_T"][-1])


def test_temperature_clamp_supplies_or_removes_the_advected_heat(tmp_path):
    data = circuit("TLRes1", "TLFlow1", "TLTank1", "TLRes2", "Tsrc1", "Tref1", wires=[
        ("TLRes1.A", "TLFlow1.A"), ("TLFlow1.B", "TLTank1.A"), ("TLTank1.B", "TLRes2.A"),
        ("TLTank1.heatPort", "Tsrc1.p"), ("Tsrc1.n", "Tref1.p")])
    data["blocks"][0]["parameters"]["temperature"] = 340
    data["blocks"][4]["parameters"]["T0"] = 310
    _, y = simulate(tmp_path, data)
    assert_allclose(y["TLTank1_T"], 310)
    assert_allclose(y["TLTank1_TB"], 310)
    assert_allclose(y["TLTank1_Q_flow"], -418*30)
    assert_allclose(y["TLTank1_HA"] + y["TLTank1_HB"], -y["TLTank1_Q_flow"])
