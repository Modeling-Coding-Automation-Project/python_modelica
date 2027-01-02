"""Hydraulic power transfer, displacement, dissipation and actuator dynamics."""

from math import pi

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.simulations.runner import run
from src.python_modelica.simulations.settings import SimulationSettings
from tests.support.circuits import circuit
from tests.support.models import generate, load_model, solve


def simulate(tmp_path, data):
    model = load_model(tmp_path, data)
    generate(model)
    direct = solve(model, SimulationSettings(**data["settings"]))
    numeric = run(tmp_path / "project")
    assert_allclose(numeric.time, direct.time)
    assert numeric.variables.keys() == direct.variables.keys()
    for key, values in direct.variables.items():
        assert_allclose(numeric.variables[key],
                        values, atol=1e-10, err_msg=key)
    return numeric.time, numeric.variables


def driven(device, speed, *, rotary=True, pressures=None, **parameters):
    """Prescribe relative speed and optionally clamp individual hydraulic ports."""
    drive, base, setting = ("Omega1", "RRef1", "w0") if rotary else (
        "Vel1", "Ref1", "v0")
    pressures = pressures or {}
    boundaries = [f"Psrc{i}" for i in range(len(pressures))]
    wires = [(device + ".p", drive + ".p"), (device + ".n",
                                             base + ".p"), (drive + ".n", base + ".p")]
    wires.extend((f"{device}.{pin}", src + ".A")
                 for pin, src in zip(pressures, boundaries, strict=True))
    data = circuit(device, drive, base, *boundaries, wires=wires)
    data["blocks"][0]["parameters"].update(parameters)
    data["blocks"][1]["parameters"][setting] = speed
    for source, pressure in zip(data["blocks"][3:], pressures.values(), strict=True):
        source["parameters"]["pressure"] = pressure
    data["settings"].update(end_time=0.02)
    return data


@pytest.mark.parametrize("device,displacement", [
    ("RotPort1", 16e-6), ("RotPort1", 0), ("RotPort1", -10e-6),
    ("Pump1", 12e-6), ("Pump1", 0), ("Pump1", -15e-6),
    ("HydMotor1", 12e-6),
])
def test_rotary_displacement_and_power_balance(tmp_path, device, displacement):
    # One revolution at 50 rev/s. Positive displacement delivers liquid at A.
    w, dp = 100 * pi, 3e6
    data = driven(device, w, pressures=dict(A=4e6, B=1e6), Dconst=displacement)
    volume = -displacement if device == "HydMotor1" else displacement
    config = data["blocks"][0]["parameters"]
    leakage, drag = config.get("leakage", 0), config.get("d", 0)
    _, x = simulate(tmp_path, data)
    q = x[f"{device}_qA"]
    torque = x[f"{device}_tau"]
    assert_allclose(x[f"{device}_phi"][-1], 2 * pi)
    assert_allclose(q, -50 * volume + leakage * dp)
    assert_allclose(x[f"{device}_qB"], -q)
    assert_allclose(torque, dp * volume / (2 * pi) + drag * w)
    assert_allclose(torque, -x["Omega1_tau"])
    assert_allclose(torque * w + dp * q, leakage *
                    dp**2 + drag * w**2, atol=1e-10)


@pytest.mark.parametrize("delta_l,dp", [(2, -1e5), (-2, 3e5), (2, -3e5), (0, 1e5)])
def test_hydrodynamic_rotor_pressure_torque_and_loss(tmp_path, delta_l, dp):
    speed, resistance = 100, 2e6
    data = driven("Impeller1", speed, pressures=dict(
        A=4e5 + dp, B=4e5), deltaL=delta_l, R=resistance)
    data["settings"]["isothermal_liquid"] = {
        "fluid": "Water", "air_fraction": 0}
    _, x = simulate(tmp_path, data)
    flow = (dp + 998.21 * delta_l * speed) / resistance
    torque = 998.21 * delta_l * flow
    assert_allclose(x["Impeller1_qA"], flow)
    assert_allclose(x["Impeller1_qB"], -flow)
    assert_allclose(x["Impeller1_tau"], torque)
    assert_allclose(x["Omega1_tau"], -torque)
    assert_allclose(x["Impeller1_tau"] * speed + dp *
                    x["Impeller1_qA"], resistance * flow**2)


@pytest.mark.parametrize("device", ["RotPort1", "Pump1"])
def test_controller_reverses_displacement_at_fixed_shaft_speed(tmp_path, device):
    data = driven(device, 20 * pi, pressures=dict(A=3e6, B=1e6), Dconst=0)
    block = data["blocks"][0]
    if device == "Pump1":
        block["parameters"].update(leakage=0, d=0)
    block["controller"] = {"write": ["Dconst"]}
    data["controller_code"] = f"{device}_Dconst = .001*(.01 - time)"
    load_model(tmp_path, data)
    result = run(tmp_path / "project")
    volume = .001 * (.01 - result.time)
    assert_allclose(result.variables[f"{device}_qA"], -10 * volume, atol=1e-15)
    assert_allclose(
        result.variables[f"{device}_tau"], 2e6 * volume / (2 * pi), atol=1e-12)


@pytest.mark.parametrize("device", ["LSPump1", "LSSignalPump1"])
@pytest.mark.parametrize("sensed,volume", [(1.5e6, 2e-6), (2.5e6, 11e-6), (3.5e6, 20e-6)])
def test_load_sensing_pumps_adjust_displacement_to_pressure_margin(tmp_path, device, sensed, volume):
    pressures = dict(A=3e6, B=0)
    params = dict(Dmin=2e-6, Dmax=20e-6, p_margin=1e6, d=0, leakage=0)
    if device == "LSPump1":
        pressures["LS"] = sensed
    else:
        params["p_meas"] = sensed
    _, x = simulate(tmp_path, driven(
        device, 20 * pi, pressures=pressures, **params))
    assert_allclose(x[f"{device}_qA"], -10 * volume)
    assert_allclose(x[f"{device}_tau"], 3e6 * volume / (2 * pi))
    if device == "LSPump1":
        assert_allclose(x["LSPump1_qLS"], 0)


def test_pump_drives_hydraulic_motor_under_inertial_load(tmp_path):
    data = circuit("Pump1", "HydMotor1", "Omega1", "RRef1", "J1", "Tank1", wires=[
        ("Pump1.A", "HydMotor1.A"), ("Pump1.B",
                                     "Tank1.A"), ("HydMotor1.B", "Tank1.A"),
        ("Pump1.p", "Omega1.p"), ("Omega1.n", "RRef1.p"), ("HydMotor1.p", "J1.p"),
    ])
    for device in data["blocks"][:2]:
        device["parameters"].update(Dconst=2e-5, leakage=1e-11, d=0)
    data["blocks"][2]["parameters"]["w0"] = 10
    data["blocks"][4]["parameters"]["J"] = 0.01
    data["settings"].update(end_time=0.05, time_step=0.0005)
    t, x = simulate(tmp_path, data)
    # With equal shaft displacements, the speed difference drives both leaks.
    # 2 leakage Δp = k (10 − w), J w' = k Δp.
    k = 2e-5 / (2 * pi)
    slip = 10 * np.exp(-k**2 * t / (2e-11 * 0.01))
    assert_allclose(x["J1_w"], 10 - slip, atol=1e-8)
    assert_allclose(x["Pump1_pA"], k * slip / 2e-11)
    assert_allclose(x["Pump1_qA"], -x["HydMotor1_qA"])
    assert_allclose(x["Pump1_tau"], x["J1_tau"])
    assert_allclose(x["Tank1_qA"], 0, atol=1e-14)


@pytest.mark.parametrize("w", [-4, 0, 4])
def test_pump_shaft_friction_dissipates_in_both_directions(tmp_path, w):
    data = driven("PumpLoss1", w, tauC=0.7, d=0.08, wSmall=2)
    _, x = simulate(tmp_path, data)
    assert_allclose(x["PumpLoss1_tau"], 0.7 * np.tanh(w / 2) + 0.08 * w)
    assert np.all(x["PumpLoss1_tau"] * w >= 0)


@pytest.mark.parametrize("w, pressure", [(-10, 2e6), (0, 2e6), (.1, 2e6), (10, -50000)])
def test_disc_brake_clamps_both_faces_only_under_positive_gauge_pressure(tmp_path, w, pressure):
    data = driven("Brake1", w, pressures=dict(A=pressure),
                  A_piston=.001, mu=.35, effectiveRadius=.12, wSmall=.2)
    _, x = simulate(tmp_path, data)
    torque = 2 * .35 * .12 * .001 * max(pressure, 0) * np.tanh(w / .2)
    assert_allclose(x["Brake1_tau"], torque)
    assert_allclose(x["Omega1_tau"], -torque)
    assert_allclose(x["Brake1_qA"], 0)
    assert np.all(x["Brake1_tau"] * w >= 0)


def test_disc_brake_caliper_stores_inflow_even_at_rest(tmp_path):
    data = circuit("Qvol1", "Brake1", "J1", wires=[
                   ("Qvol1.A", "Brake1.A"), ("Brake1.p", "J1.p")])
    data["blocks"][0]["parameters"]["flowRate"] = 1e-5
    data["blocks"][1]["parameters"].update(V=3e-5, wallCompliance=4e-9)
    data["blocks"][1]["initial"] = {"pA": 1e6}
    data["settings"].update(end_time=.01, isothermal_liquid=dict(
        fluid="Custom", bulk_modulus=1e9, air_fraction=0))
    t, x = simulate(tmp_path, data)
    assert_allclose(x["Brake1_pA"], 1e6 + t * 1e-5 / (3e-5 * (1e-9 + 4e-9)))
    assert_allclose(x["Brake1_qA"], 1e-5)
    assert_allclose(x["Brake1_tau"], 0)


@pytest.mark.parametrize("wall", [0, 4e-9])
def test_sealed_piston_pressure_falls_as_chamber_expands(tmp_path, wall):
    data = driven("Piston1", 0.00025, rotary=False,
                  A_piston=0.002, wallCompliance=wall, deadVolume=1e-4)
    data["settings"]["isothermal_liquid"] = dict(
        fluid="Custom", bulk_modulus=1.5e9, air_fraction=0)
    data["blocks"][0]["initial"] = {"pA": 1e6}
    t, x = simulate(tmp_path, data)
    # Constant effective modulus gives dp = -K dV/V when the inlet is sealed.
    pressure = 1e6 - np.log1p(0.002 * 0.00025 * t / 1e-4) / (1 / 1.5e9 + wall)
    assert_allclose(x["Piston1_pA"], pressure)
    assert_allclose(x["Piston1_qA"], 0, atol=1e-14)
    assert_allclose(x["Vel1_f"], 0.002 * pressure)


def test_sealed_cylinder_wall_elasticity_affects_both_chambers(tmp_path):
    data = driven("Cylinder1", .001, rotary=False,
                  wallCompliance=4e-9, leakage=0)
    data["settings"]["isothermal_liquid"] = dict(fluid="Water", air_fraction=0)
    data["blocks"][0]["initial"] = {"pA": 1e6, "pB": 1e6, "s": .05}
    data["blocks"][1]["initial"] = {"s": .05}
    t, x = simulate(tmp_path, data)
    effective = 1 / (1 / 2.1791e9 + 4e-9)
    for pin, area, speed in [("A", pi * .05**2 / 4, .001), ("B", pi * (.05**2 - .01**2) / 4, -.001)]:
        initial_volume = 1e-4 + area * .05
        pressure = 1e6 - effective * \
            np.log1p(area * speed * t / initial_volume)
        assert_allclose(x["Cylinder1_p" + pin], pressure)
        assert_allclose(x["Cylinder1_q" + pin], 0, atol=1e-14)


def test_air_chamber_uses_absolute_pressure_for_polytropic_expansion(tmp_path):
    data = driven("Air1", 1, rotary=False, A_piston=0.002,
                  V_precharge=0.001, p_precharge=2e5, exponent=1.4)
    t, x = simulate(tmp_path, data)
    pressure = (2e5 + 101325) / (1 + 2 * t)**1.4 - 101325
    assert_allclose(x["Air1_f"], -0.002 * pressure)
    assert_allclose(x["Vel1_f"], -x["Air1_f"])


def test_cushion_opens_over_end_region_only(tmp_path):
    data = driven("Cushion1", 1, rotary=False, pressures=dict(A=2e6, B=1e6),
                  cushionLength=0.01, minOpening=0.05)
    t, x = simulate(tmp_path, data)
    assert_allclose(x["Cushion1_qA"], 0.001 *
                    np.minimum(1, 0.05 + 0.95 * t / 0.01))
    assert_allclose(x["Cushion1_qB"], -x["Cushion1_qA"])
    assert_allclose(x["Cushion1_f"], 0)


@pytest.mark.parametrize("pa,pb", [(2e6, 1e6), (1e6, 2e6)])
def test_cylinder_accelerates_load_with_unequal_areas_and_internal_leakage(tmp_path, pa, pb):
    data = circuit("Cylinder1", "M1", "Psrc1", "Psrc2", wires=[
        ("Cylinder1.p", "M1.p"), ("Cylinder1.A",
                                  "Psrc1.A"), ("Cylinder1.B", "Psrc2.A"),
    ])
    cylinder, load, cap, rod = data["blocks"]
    cylinder["initial"] = {"s": 0.05}
    cylinder["parameters"].update(
        boreDiameter=0.05, rodDiameter=0.03, pistonMass=1, damping=0, leakage=1e-12)
    load["parameters"]["m"] = 9
    cap["parameters"]["pressure"] = pa
    rod["parameters"]["pressure"] = pb
    data["settings"]["end_time"] = 0.01
    t, x = simulate(tmp_path, data)
    head_area = pi * 0.05**2 / 4
    rod_area = head_area - pi * 0.03**2 / 4
    acceleration = (pa * head_area - pb * rod_area) / (1 + 9)
    leak = (pa - pb) * 1e-12
    assert_allclose(x["Cylinder1_s"], 0.05 + 0.5 * acceleration * t**2)
    assert_allclose(x["M1_v"], acceleration * t)
    assert_allclose(x["M1_f"], 9 * acceleration)
    assert_allclose(x["Cylinder1_f"], -x["M1_f"])
    assert_allclose(x["Cylinder1_qA"], acceleration * t * head_area + leak)
    assert_allclose(x["Cylinder1_qB"], -acceleration * t * rod_area - leak)
