"""Pressure, flow, mixing, thermal storage and heat exchange of thermal liquids."""

from math import pi

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica import ProjectStore
from src.python_modelica.blocks.thermal_liquid_properties import get_fluid
from src.python_modelica.simulations.runner import _load_simulator, run
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit
from tests.support.models import generate, inspect_solution, inspect_steps, load_model, solve


def simulate(tmp_path, diagram, *, internal=False, **settings):
    diagram["settings"].update(time_step=.01, end_time=.1)
    diagram["settings"].update(settings)
    model = load_model(tmp_path, diagram)
    generate(model)
    direct = (inspect_solution if internal else solve)(
        model, SimulationSettings(**diagram["settings"]))
    result = (inspect_steps if internal else run)(tmp_path / "project")
    assert_allclose(result.time, direct.time)
    for key, series in direct.variables.items():
        assert_allclose(result.variables[key], series, atol=1e-9, err_msg=key)
    return result.time, result.variables


@pytest.mark.parametrize("delay", [0, 2])
def test_balanced_throttle_limits_opening_and_transports_reverse_flow(tmp_path, delay):
    data = circuit("TLRes1", "TLThrottle1", "TLRes2", "Vel1", "Ref1", wires=[
        ("TLRes1.A", "TLThrottle1.A"), ("TLThrottle1.B", "TLRes2.A"),
        ("TLThrottle1.p", "Vel1.p"), ("TLThrottle1.n", "Ref1.p"), ("Vel1.n", "Ref1.p")])
    low, valve, high, drive, _ = data["blocks"]
    low["parameters"]["pressure"] = 0
    high["parameters"]["temperature"] = 330
    valve["parameters"].update(stroke=.05, delaySteps=delay)
    drive["parameters"]["v0"] = 1
    t, y = simulate(tmp_path, data, internal=True)
    opening = np.clip(1 - (t - .01 * delay) / .05, 0, 1)
    assert_allclose(y["TLThrottle1_s"], t, atol=1e-14)
    assert_allclose(y["TLThrottle1_f"], 0)
    assert_allclose(y["TLThrottle1_liftFraction"], opening, atol=1e-14)
    assert_allclose(y["TLThrottle1_qA"], -1e-4 * opening, atol=1e-16)
    assert_allclose(y["TLThrottle1_qB"], -y["TLThrottle1_qA"])
    assert_allclose(y["TLRes1_TA"][opening > .01], 330)


@pytest.mark.parametrize("delay, lag", [(0, 0), (2, .04)])
def test_hydraulic_motor_power_and_torque_transfer(tmp_path, delay, lag):
    data = circuit("TLRes1", "TLMotor1", "TLRes2", "Omega1", "RRef1", wires=[
        ("TLRes1.A", "TLMotor1.A"), ("TLMotor1.B", "TLRes2.A"),
        ("TLMotor1.p", "Omega1.p"), ("TLMotor1.n", "RRef1.p"), ("Omega1.n", "RRef1.p")])
    supply, motor, outlet, drive, _ = data["blocks"]
    supply["parameters"]["pressure"] = 3e5
    outlet["parameters"]["pressure"] = 1e5
    motor["parameters"].update(
        Dconst=2e-5, leakage=1e-11, delaySteps=delay, timeConstant=lag)
    drive["parameters"]["w0"] = 20 * pi
    t, y = simulate(tmp_path, data)
    torque = y["TLMotor1_tau"]
    gain = -np.expm1(-np.maximum(t - .01 * delay, 0) / lag) if lag else 1
    assert_allclose(torque, -gain * 2e5 * 2e-5 / (2 * pi))
    assert_allclose(y["Omega1_tau"], -torque)
    assert_allclose(y["TLMotor1_qA"], 10 * 2e-5 + 2e5 * 1e-11)
    assert_allclose(y["TLMotor1_qB"], -y["TLMotor1_qA"])
    if not delay:
        # Hydraulic power less output shaft power equals the leakage loss.
        assert_allclose(2e5 * y["TLMotor1_qA"] +
                        torque * y["TLMotor1_w"], 1e-11 * (2e5)**2)


@pytest.mark.parametrize("direction", [1, -1])
def test_laminar_pipe_transports_upstream_water(tmp_path, direction):
    data = circuit("TLRes1", "TLPipe1", "TLRes2", wires=[
        ("TLRes1.A", "TLPipe1.A"), ("TLPipe1.B", "TLRes2.A")])
    src, pipe, drain = data["blocks"]
    src["parameters"].update(pressure=10 * direction, temperature=310)
    drain["parameters"].update(pressure=0, temperature=330)
    pipe["initial"] = {"T": 300}
    t, y = simulate(tmp_path, data, internal=True)
    flow = 10 * pi * .01**4 / (128 * .001)
    volume = pi * .01**2 / 4
    temperature = 310 if direction > 0 else 330
    expected = temperature + (300 - temperature) * np.exp(-t * flow / volume)
    assert_allclose(y["TLPipe1_qA"], direction * flow)
    assert_allclose(y["TLPipe1_T"], expected)
    assert_allclose(y["TLRes1_TA"], 310 if direction > 0 else expected)
    assert_allclose(y["TLRes2_TA"], expected if direction > 0 else 330)
    assert_allclose(y["TLPipe1_HA"], -y["TLRes1_HA"])
    assert_allclose(y["TLPipe1_HB"], -y["TLRes2_HA"])


def test_flow_weighted_mixing_at_branch(tmp_path):
    data = circuit("TLRes1", "TLFlow1", "TLRes2", "TLR1", "TLTank1", "TLRes3", wires=[
        ("TLRes1.A", "TLFlow1.A"), ("TLRes2.A",
                                    "TLR1.A"), ("TLFlow1.B", "TLTank1.A"),
        ("TLR1.B", "TLTank1.A"), ("TLTank1.B", "TLRes3.A")])
    hot, source, cold, _, tank, drain = data["blocks"]
    hot["parameters"]["temperature"] = 340
    source["parameters"]["flowRate"] = .0003
    cold["parameters"]["temperature"] = 300
    tank["initial"] = {"T": 310}
    drain["parameters"]["pressure"] = 0
    t, y = simulate(tmp_path, data, internal=True, solver="rk45")
    assert_allclose(y["TLTank1_qA"], .0004)
    assert_allclose(y["TLTank1_TA"], 330)
    assert_allclose(y["TLTank1_HA"] + y["TLFlow1_HB"] +
                    y["TLR1_HB"], 0, atol=1e-8)
    assert_allclose(y["TLTank1_T"], 330 - 20 * np.exp(-.4 * t))


def test_heat_port_and_zero_flow(tmp_path):
    data = circuit("TLTank1", "Qsrc1", "Tref1", wires=[
        ("Qsrc1.p", "Tref1.p"), ("Qsrc1.n", "TLTank1.heatPort")])
    data["blocks"][1]["parameters"]["Q0"] = 4180
    t, y = simulate(tmp_path, data, internal=True, domain_time_steps={
                    "thermalLiquid": .1, "thermal": .05})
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
    assert_allclose(y["TLTank1_T"] - y["TLTank2_T"], 40 * np.exp(-.2 * t))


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
    assert {"TLTank1_TA", "TLTank1_TB", "TLRes1_TA"}.isdisjoint(y)
    states = inspect_steps(tmp_path / "project").variables
    assert_allclose(states["TLTank1_TA"][0], 330)
    assert_allclose(y["TLTank1_HA"][1], 0)
    assert_allclose(states["TLTank1_TB"][-1], 280)
    assert_allclose(states["TLRes1_TA"][-1], y["TLTank1_T"][-1])


def test_temperature_clamp_supplies_or_removes_the_advected_heat(tmp_path):
    data = circuit("TLRes1", "TLFlow1", "TLTank1", "TLRes2", "Tsrc1", "Tref1", wires=[
        ("TLRes1.A", "TLFlow1.A"), ("TLFlow1.B",
                                    "TLTank1.A"), ("TLTank1.B", "TLRes2.A"),
        ("TLTank1.heatPort", "Tsrc1.p"), ("Tsrc1.n", "Tref1.p")])
    data["blocks"][0]["parameters"]["temperature"] = 340
    data["blocks"][4]["parameters"]["T0"] = 310
    _, y = simulate(tmp_path, data, internal=True)
    assert_allclose(y["TLTank1_T"], 310)
    assert_allclose(y["TLTank1_TB"], 310)
    assert_allclose(y["TLTank1_Q_flow"], -418 * 30)
    assert_allclose(y["TLTank1_HA"] + y["TLTank1_HB"], -y["TLTank1_Q_flow"])


@pytest.mark.parametrize("name, concentration", [("Water", None), ("EthyleneGlycol", .3)])
def test_pipe_viscosity_follows_the_current_temperature_in_a_pressure_network(tmp_path, name, concentration):
    data = circuit("TLRes1", "TLPipe1", "TLValve1", "TLRes2", wires=[
        ("TLRes1.A", "TLPipe1.A"), ("TLPipe1.B", "TLValve1.A"), ("TLValve1.B", "TLRes2.A")])
    source, pipe, valve, sink = data["blocks"]
    source["parameters"].update(pressure=100, temperature=343.15)
    sink["parameters"]["pressure"] = 0
    # Manual viscosity only applies to constant water.
    pipe["parameters"]["viscosity"] = .05
    valve["parameters"]["R"] = 1e6
    if concentration is not None:
        data["settings"]["thermal_liquid_concentration"] = concentration
    _, y = simulate(tmp_path, data, internal=True,
                    thermal_liquid_fluid=name, end_time=1)
    fluid = get_fluid(name, concentration)
    mu = fluid.viscosity(y["TLPipe1_T"])
    flow = 100 / (128 * mu / (pi * .01**4) + 1e6)
    assert flow[-1] > flow[0]
    assert_allclose(y["TLPipe1_qA"], flow)
    assert_allclose(y["TLValve1_pA"], 1e6 * flow)
    assert_allclose(y["TLPipe1_HA"], flow * fluid.energy(343.15))
    assert_allclose(y["TLPipe1_HB"], -flow * fluid.energy(y["TLPipe1_T"]))


def test_junction_and_tank_conserve_integrated_volumetric_heat_capacity(tmp_path):
    data = circuit("TLRes1", "TLFlow1", "TLRes2", "TLR1", "TLTank1", "TLRes3", wires=[
        ("TLRes1.A", "TLFlow1.A"), ("TLRes2.A",
                                    "TLR1.A"), ("TLFlow1.B", "TLTank1.A"),
        ("TLR1.B", "TLTank1.A"), ("TLTank1.B", "TLRes3.A")])
    hot, source, cold, _, tank, drain = data["blocks"]
    hot["parameters"]["temperature"] = 343.15
    source["parameters"]["flowRate"] = .0003
    cold["parameters"]["temperature"] = 283.15
    tank["initial"] = {"T": 293.15}
    drain["parameters"]["pressure"] = 0
    t, y = simulate(tmp_path, data, internal=True, solver="rk45", end_time=.5, thermal_liquid_fluid="EthyleneGlycol",
                    thermal_liquid_concentration=.3, thermal_liquid_basis="volume")
    fluid = get_fluid("EthyleneGlycol", .3, "volume")
    inlet = .75 * fluid.energy(343.15) + .25 * fluid.energy(283.15)
    assert abs(fluid.temperature(inlet) - 328.15) > .001
    assert_allclose(y["TLTank1_TA"], fluid.temperature(inlet))
    assert_allclose(y["TLTank1_HA"] + y["TLFlow1_HB"] +
                    y["TLR1_HB"], 0, atol=1e-8)
    expected = inlet + (fluid.energy(293.15) - inlet) * np.exp(-.4 * t)
    assert_allclose(fluid.energy(y["TLTank1_T"]), expected)


def test_heater_increases_tank_energy_with_no_flow(tmp_path):
    data = circuit("TLTank1", "Qsrc1", "Tref1", wires=[
        ("Qsrc1.p", "Tref1.p"), ("Qsrc1.n", "TLTank1.heatPort")])
    data["blocks"][1]["parameters"]["Q0"] = 50000
    t, y = simulate(tmp_path, data, thermal_liquid_fluid="Water", end_time=1)
    fluid = get_fluid("Water")
    assert_allclose(.001 * (fluid.energy(y["TLTank1_T"]) -
                    fluid.energy(293.15)), 50000 * t, atol=1e-6)
    assert_allclose(y["TLTank1_Q_flow"], 50000)


def test_hot_water_must_remain_liquid_after_the_pressure_drop(tmp_path):
    data = circuit("TLRes1", "TLR1", "TLRes2", wires=[
        ("TLRes1.A", "TLR1.A"), ("TLR1.B", "TLRes2.A")])
    data["settings"].update(thermal_liquid_fluid="Water", end_time=0)
    # Both reservoir settings are valid separately. Water at 380 K is
    # liquid at 301325 Pa, but cannot remain liquid at the downstream port.
    data["blocks"][0]["parameters"].update(pressure=200000, temperature=380)
    data["blocks"][2]["parameters"]["pressure"] = 0
    model = load_model(tmp_path, data)
    with pytest.raises(ValueError, match="101325"):
        solve(model, SimulationSettings(**data["settings"]))
    with pytest.raises(ValueError, match="101325"):
        run(tmp_path / "project")


def test_saved_fluid_change_rebuilds_the_kernel_without_affecting_a_running_model(tmp_path):
    data = circuit("TLRes1", "TLPipe1", "TLRes2", wires=[
        ("TLRes1.A", "TLPipe1.A"), ("TLPipe1.B", "TLRes2.A")])
    data["blocks"][0]["parameters"]["pressure"] = 100
    data["blocks"][2]["parameters"]["pressure"] = 0
    data["settings"].update(
        thermal_liquid_fluid="EthyleneGlycol", thermal_liquid_concentration=.1)
    store = ProjectStore(tmp_path)
    saved = store.create("", "project", data)
    folder = tmp_path / "project"
    first = _load_simulator(folder)
    data["settings"]["thermal_liquid_concentration"] = .5
    store.save(**saved)
    second = _load_simulator(folder)
    assert first.TLPipe1_qA > second.TLPipe1_qA
    for sim, fraction in ((first, .1), (second, .5)):
        sim.step()
        mu = get_fluid("EthyleneGlycol", fraction).viscosity(293.15)
        assert_allclose(sim.TLPipe1_qA, 100 * pi * .01**4 / (128 * mu))
