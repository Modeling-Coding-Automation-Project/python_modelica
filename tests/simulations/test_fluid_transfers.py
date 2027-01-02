"""Fluid coupling transmits the specified effort or heat once per base interval."""

from math import pi

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.simulations import runner
from tests.simulations.test_liquid_actuators import driven, simulate
from tests.support.circuits import circuit
from tests.support.models import load_model


@pytest.mark.parametrize("device", ["Pump1", "RotPort1", "HydMotor1", "LSPump1", "LSSignalPump1"])
def test_pressure_torque_lags_but_drag_and_flow_do_not(tmp_path, device):
    pressures = dict(A=1.5e6, B=1e6)
    if device == "LSPump1":
        pressures["LS"] = 1.5e6  # Full displacement
    data = driven(device, 10, pressures=pressures,
                  delaySteps=2, timeConstant=.004)
    if device == "LSSignalPump1":
        data["blocks"][0]["parameters"]["p_meas"] = 1.5e6
    params = data["blocks"][0]["parameters"]
    volume = -2e-5 if device == "HydMotor1" else 2e-5
    t, y = simulate(tmp_path, data)
    gain = -np.expm1(-np.maximum(t - .002, 0) / .004)
    torque = gain * volume * 5e5 / (2 * pi) + 10 * params.get("d", 0)
    assert_allclose(y[device + "_tau"], torque)
    assert_allclose(y["Omega1_tau"], -torque)
    assert_allclose(y[device + "_qA"], -10 * volume /
                    (2 * pi) + 5e5 * params.get("leakage", 0))


def test_brake_delays_pad_force_but_tracks_shaft_reversal_immediately(tmp_path):
    data = driven("Brake1", 10, pressures={
                  "A": 1e6}, delaySteps=2, timeConstant=.004)
    data["blocks"][1]["controller"] = {"write": ["w0"]}
    data["controller_code"] = "Omega1_w0 = 10 if time < .01 else -10"
    load_model(tmp_path, data)
    result = runner.run(tmp_path / "project")
    gain = -np.expm1(-np.maximum(result.time - .002, 0) / .004)
    assert_allclose(result.variables["Brake1_tau"],
                    gain * np.where(result.time < .01, 200, -200))


@pytest.mark.parametrize("device", ["Piston1", "Cylinder1"])
def test_piston_force_delay_preserves_local_damping_and_velocity(tmp_path, device):
    pressures = {"A": 2e6}
    area, force = .002, 4000
    if device == "Cylinder1":
        pressures["B"] = 1e6
        area = pi * .05**2 / 4
        force = 2e6 * area - 1e6 * pi * (.05**2 - .01**2) / 4
    data = driven(device, .01, rotary=False, pressures=pressures, delaySteps=3)
    t, y = simulate(tmp_path, data)
    params = data["blocks"][0]["parameters"]
    assert_allclose(y[device + "_f"], .01 *
                    params.get("damping", 0) - force * (t >= .003))
    assert_allclose(y[device + "_v"], .01)
    assert_allclose(y[device + "_qA"], area * .01 +
                    1e6 * params.get("leakage", 0))


def test_sealed_piston_samples_changing_pressure_but_keeps_direct_velocity_feedback(tmp_path):
    data = circuit("Piston1", "M1", wires=[("Piston1.p", "M1.p")])
    data["blocks"][0]["parameters"].update(delaySteps=1, deadVolume=.002)
    data["blocks"][0]["initial"] = {"pA": 1e6}
    data["blocks"][1]["parameters"]["m"] = 200
    data["settings"].update(end_time=.005, domain_time_steps={"isothermalLiquid": .002, "translational": .003},
                            isothermal_liquid=dict(fluid="Custom", bulk_modulus=1.5e9, air_fraction=0))
    t, y = simulate(tmp_path, data)
    # The pressure derivative depends on piston speed, so both still run at the base rate.
    pressure, force = y["Piston1_pA"], y["Piston1_f"]
    assert_allclose(force, -.002 * np.r_[0, pressure[:-1]])
    assert_allclose(np.diff(y["M1_v"]), -force[:-1] * np.diff(t) / 200)
    assert_allclose(pressure, 1e6 - 1.5e9 * np.log1p(y["Piston1_s"]))


def test_cushion_delays_displacement_before_limiting_opening(tmp_path):
    data = driven("Cushion1", 1, rotary=False, pressures=dict(A=2e6, B=1e6),
                  delaySteps=2, cushionLength=.01, minOpening=.1)
    t, y = simulate(tmp_path, data)
    assert_allclose(y["Cushion1_s"], t, atol=1e-14)
    assert_allclose(y["Cushion1_qA"], .001 *
                    (.1 + .9 * np.clip((t - .002) / .01, 0, 1)))
    assert_allclose(y["Cushion1_f"], 0)


def heated(name, **params):
    data = circuit(name, "Qsrc1", "Tref1", wires=[
        ("Qsrc1.p", "Tref1.p"), ("Qsrc1.n", name + ".heatPort")])
    data["blocks"][0]["parameters"].update(params)
    data["blocks"][1]["parameters"]["Q0"] = 1000
    data["settings"].update(time_step=.01, end_time=.075)
    return data


@pytest.mark.parametrize("device, state, factor", [
    ("TLTank1", "T", 4180), ("TPTank1", "h", .1), ("TPRec1", "U", 1),
])
@pytest.mark.parametrize("steps, tau", [(2, 0), (0, .02), (2, .02)])
def test_heat_port_reports_input_while_storage_receives_delayed_heat(tmp_path, device, state, factor, steps, tau):
    data = heated(device, delaySteps=steps, timeConstant=tau)
    data["settings"].update(
        solver="rk45", max_step=.001, output_interval=.0025)
    t, y = simulate(tmp_path, data)
    assert_allclose(y[device + "_Q_flow"], 1000)
    values = y[device + "_" + state]
    duration = np.maximum(0, t - .01 * steps)
    integral = duration + tau * np.expm1(-duration / tau) if tau else duration
    assert_allclose(factor * (values - values[0]), 1000 * integral, atol=1e-7)


def test_slow_tank_receives_time_integral_including_partial_last_tick(tmp_path):
    data = heated("TLTank1", delaySteps=1, timeConstant=.02)
    data["settings"].update(domain_time_steps={"thermalLiquid": .04})
    t, y = simulate(tmp_path, data)
    update = np.where(t == t[-1], t, np.floor(t / .04) * .04)
    age = np.maximum(update - .01, 0)
    assert_allclose(4180 * (y["TLTank1_T"] - 293.15),
                    1000 * (age + .02 * np.expm1(-age / .02)), atol=1e-8)


def test_delayed_heat_needs_resistance_between_chamber_and_temperature_clamp(tmp_path):
    data = circuit("TLTank1", "Tsrc1", "Tref1", wires=[
        ("TLTank1.heatPort", "Tsrc1.p"), ("Tsrc1.n", "Tref1.p")])
    model = load_model(tmp_path, data)
    model.parameters.TLTank1.timeConstant = .01
    with pytest.raises(ValueError, match="TLTank1.*熱抵抗|thermal resistance"):
        model.generate()


def test_temperature_feedback_is_instantaneous_with_delayed_heat_flow(tmp_path):
    data = circuit("TLTank1", "Tsrc1", "Tref1", "Rth1", wires=[
        ("TLTank1.heatPort", "Rth1.n"), ("Rth1.p", "Tsrc1.p"), ("Tsrc1.n", "Tref1.p")])
    data["blocks"][0]["parameters"]["delaySteps"] = 1
    data["blocks"][1]["parameters"]["T0"] = 303.15
    data["settings"].update(end_time=.005)
    _, y = simulate(tmp_path, data)
    heat, temperature = y["TLTank1_Q_flow"], y["TLTank1_T"]
    assert_allclose(heat, 303.15 - temperature)
    assert_allclose(4180 * np.diff(temperature), .001 *
                    np.r_[0, heat[:-2]], atol=1e-8)


def test_delays_cascade_with_electrical_heater_and_sample_controller_writes(tmp_path):
    data = circuit("V1", "Rheat1", "GND1", "TLTank1", wires=[
        ("V1.p", "Rheat1.p"), ("V1.n", "Rheat1.n"), ("V1.n", "GND1.p"),
        ("Rheat1.heatPort", "TLTank1.heatPort")])
    data["blocks"][0]["controller"] = {"write": ["V"]}
    data["blocks"][1]["parameters"].update(R=1, delaySteps=2)
    data["blocks"][3]["parameters"]["delaySteps"] = 1
    data["blocks"][3]["controller"] = {"read": ["delaySteps", "timeConstant"]}
    data["controller_code"] = """
        assert TLTank1_delaySteps == 1 and TLTank1_timeConstant == 0
        V1_V = 10 if time < .001 else 0
    """
    data["settings"].update(end_time=.005)
    load_model(tmp_path, data)
    y = runner.run(tmp_path / "project").variables
    assert_allclose(y["TLTank1_Q_flow"], [0, 0, 100, 0, 0, 0])
    assert_allclose(4180 * np.diff(y["TLTank1_T"]),
                    [0, 0, 0, .1, 0], atol=1e-8)
