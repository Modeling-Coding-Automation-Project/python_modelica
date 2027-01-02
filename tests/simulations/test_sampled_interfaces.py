"""Analytical checks for sampled drives at the 1D/3D boundary."""

from threading import get_ident

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.simulations import runner, simulator
from tests.simulations.test_multibody_interfaces import simulate
from tests.support.circuits import circuit
from tests.support.models import load_model


@pytest.mark.parametrize("method", ["rk4", "rk45"])
def test_delayed_cylinder_uses_returned_piston_motion_for_pressure(tmp_path, method):
    data = circuit("Cylinder1", "TInterface1", "Ref1", "Body1", wires=[
        ("Cylinder1.p", "TInterface1.p"), ("Cylinder1.n", "TInterface1.n"),
        ("Ref1.p", "TInterface1.n"), ("TInterface1.frame_b", "Body1.frame_a"),
    ])
    data["settings"].update(time_step=.01, end_time=.02, gravity=0, solver=method,
                            isothermal_liquid=dict(fluid="Water", air_fraction=0))
    cylinder, port, _, body = data["blocks"]
    cylinder["parameters"].update(damping=1e4, leakage=0, wallCompliance=4e-9)
    cylinder["initial"] = dict(s=.05, pA=2e6, pB=1e6)
    port["initial"] = dict(s=.05)
    port["parameters"]["delaySteps"] = 1
    body["parameters"]["m"] = 1000
    _, y = simulate(tmp_path, data)
    # No force reaches the body in the first tick. The second tick has a
    # constant delayed force, so its motion and sealed volumes are known.
    head = np.pi * .05**2 / 4
    rod = head - np.pi * .01**2 / 4
    acceleration = (2e6 * head - 1e6 * rod) / 1001
    displacement = .5 * acceleration * .01**2
    assert_allclose(y["Cylinder1_v"], y["Body1_vx"])
    assert_allclose(y["Cylinder1_v"], [0, 0, acceleration * .01])
    bulk = 1 / (1 / 2.1791e9 + 4e-9)
    for pin, area, pressure, sign in [("A", head, 2e6, 1), ("B", rod, 1e6, -1)]:
        volume = 1e-4 + area * .05
        final = pressure - bulk * np.log1p(sign * area * displacement / volume)
        assert_allclose(y["Cylinder1_p" + pin], [pressure, pressure, final])


@pytest.mark.parametrize("method", ["rk4", "rk45"])
def test_delayed_force_preserves_initial_motion_and_reflected_mass(tmp_path, method):
    data = circuit("TInterface1", "M1", "F1", "Body1", "Ref1", wires=[
        ("M1.p", "TInterface1.p"), ("F1.p", "M1.n"), ("F1.n", "Ref1.p"),
        ("Ref1.p", "TInterface1.n"), ("TInterface1.frame_b", "Body1.frame_a"),
    ])
    data["settings"].update(time_step=.01, end_time=.073,
                            gravity=0, solver=method)
    port, mass, source, body = data["blocks"][:4]
    port["initial"] = dict(s=.2, v=.5)
    port["parameters"]["delaySteps"] = 2
    mass["parameters"]["m"] = 6
    body["parameters"]["m"] = 2
    source["parameters"]["F"] = 32
    t, y = simulate(tmp_path, data)
    # The 32 N drive reaches the combined 8 kg inertia at 20 ms.
    elapsed = np.maximum(t - .02, 0)
    assert_allclose(y["Body1_vx"], .5 + 4 * elapsed)
    assert_allclose(y["Body1_x"], .2 + .5 * t + 2 * elapsed**2)
    assert_allclose(y["M1_s"], y["Body1_x"])
    assert_allclose(y["TInterface1_v"], y["Body1_vx"])


def torque_drive():
    return circuit("Torque1", "RInterface1", "Body1", "RRef1", wires=[
        ("Torque1.p", "RInterface1.p"), ("Torque1.n", "RRef1.p"),
        ("RInterface1.n", "RRef1.p"), ("RInterface1.frame_b", "Body1.frame_a"),
    ])


def test_first_order_torque_drives_rotating_body(tmp_path):
    data = torque_drive()
    data["settings"].update(time_step=.01, end_time=.1,
                            gravity=0, solver="rk45", rtol=1e-10, atol=1e-12)
    source, port, body = data["blocks"][:3]
    source["parameters"]["tau0"] = 8
    body["parameters"].update(I_33=2, r_CM_x=0, r_CM_y=0)
    tau = .02
    port["parameters"]["timeConstant"] = tau
    t, y = simulate(tmp_path, data)
    # J = 2 kg m², so the angular acceleration is 4*(1-exp(-t/tau)).
    speed = 4 * (t + tau * np.expm1(-t / tau))
    assert_allclose(y["RInterface1_tau"], 8)
    assert_allclose(y["Body1_wz"], speed, atol=1e-10)
    assert_allclose(y["RInterface1_w"], speed, atol=1e-10)
    assert_allclose(y["RInterface1_phi"], 2 * t * t - tau * speed, atol=1e-10)


@pytest.mark.parametrize("rotary", [False, True])
@pytest.mark.parametrize("settings", [{}, dict(solver="rk45", output_interval=.003)])
def test_velocity_drive_delays_and_filters_the_command_only(tmp_path, rotary, settings):
    source, port, ref, v = ("Omega1", "RInterface1", "RRef1", "w") if rotary else (
        "Vel1", "TInterface1", "Ref1", "v")
    data = circuit(source, port, ref, "Body1", wires=[
        (source + ".p", port + ".p"), (source + ".n", port + ".n"),
        (ref + ".p", port + ".n"), (port + ".frame_b", "Body1.frame_a"),
    ])
    data["settings"].update(
        time_step=.01, end_time=.065, gravity=0, **settings)
    data["blocks"][0]["parameters"][v + "0"] = 1.5
    data["blocks"][1]["parameters"].update(delaySteps=2, timeConstant=.02)
    data["blocks"][3]["parameters"].update(m=2, I_33=2, r_CM_x=0, r_CM_y=0)
    t, y = simulate(tmp_path, data)
    if "output_interval" in settings:
        assert_allclose(t, np.r_[np.arange(22) * .003, .065])
    elapsed = np.maximum(t - .02, 0)
    speed = -1.5 * np.expm1(-elapsed / .02)
    position = 2 * np.arctan2(y["Body1_qz"],
                              y["Body1_qw"]) if rotary else y["Body1_x"]
    assert_allclose(y[port + "_" + v], 1.5)
    assert_allclose(y["Body1_wz" if rotary else "Body1_vx"], speed, atol=1e-11)
    assert_allclose(position, 1.5 * elapsed - .02 * speed, atol=1e-11)
    # The spatial reaction returns to the drive without a second delay.
    reaction = np.where(t < .02, 0., 2 * (1.5 - speed) / .02)
    assert_allclose(y[port + ("_tau" if rotary else "_f")],
                    reaction, atol=1e-11)


def test_delayed_and_direct_axes_in_the_same_model(tmp_path, monkeypatch):
    data = circuit("F1", "TInterface1", "Body1", "Ref1", "Torque1", "RInterface1", "Body2", "RRef1", wires=[
        ("F1.p", "TInterface1.p"), ("F1.n", "Ref1.p"), ("Ref1.p", "TInterface1.n"),
        ("TInterface1.frame_b", "Body1.frame_a"), ("Torque1.p", "RInterface1.p"),
        ("Torque1.n", "RRef1.p"), ("RRef1.p",
                                   "RInterface1.n"), ("RInterface1.frame_b", "Body2.frame_a"),
    ])
    # One direct axis keeps both interfaces in a single base-rate solve.
    data["settings"].update(time_step=.01, end_time=.06,
                            gravity=0, domain_time_steps={"multibody": .04})
    monkeypatch.setenv("PYTHON_MODELICA_PARALLEL", "1")
    monkeypatch.setattr(simulator, "_workers", lambda: pytest.fail(
        "No independent scalar solve"))
    force, port, _, _, torque, _, rotor, _ = data["blocks"]
    force["parameters"]["F"] = 3
    port["parameters"]["delaySteps"] = 1
    torque["parameters"]["tau0"] = 4
    rotor["parameters"].update(I_33=2, r_CM_x=0, r_CM_y=0)
    t, y = simulate(tmp_path, data)
    assert_allclose(y["Body1_vx"], 3 * np.maximum(t - .01, 0), atol=1e-12)
    assert_allclose(y["Body2_wz"], 2 * t)
    assert_allclose(y["RInterface1_w"], y["Body2_wz"])


def test_delay_samples_once_after_each_controller_write(tmp_path):
    data = torque_drive()
    data["settings"].update(time_step=.01, end_time=.06,
                            gravity=0, solver="rk45", max_step=.002)
    source, port, body = data["blocks"][:3]
    source["controller"] = {"write": ["tau0"]}
    port["parameters"]["delaySteps"] = 2
    body["parameters"].update(I_33=1, r_CM_x=0, r_CM_y=0)
    data["controller_code"] = "Torque1_tau0 = 2 + 100*time"
    load_model(tmp_path, data)
    y = runner.run(tmp_path / "project").variables
    assert_allclose(y["RInterface1_tau"], np.arange(2, 9))
    assert_allclose(np.diff(y["Body1_wz"]) / .01,
                    [0, 0, 2, 3, 4, 5], atol=1e-11)


@pytest.mark.parametrize("method", ["rk4", "rk45"])
def test_motor_and_interface_exchange_once_per_tick_in_series(tmp_path, method, monkeypatch):
    data = circuit("Motor1", "RInterface1", "Body1", "GND1", wires=[
        ("Motor1.p", "GND1.p"), ("Motor1.n", "GND1.p"),
        ("Motor1.flange", "RInterface1.p"), ("Motor1.support", "RInterface1.n"),
        ("RInterface1.frame_b", "Body1.frame_a"),
    ])
    data["settings"].update(time_step=.01, end_time=.1,
                            solver=method, gravity=0)
    motor, port, body = data["blocks"][:3]
    motor["initial"] = dict(i=2)
    motor["parameters"].update(R=0, L=1, k=1, J=1, delaySteps=1)
    port["parameters"]["delaySteps"] = 2
    body["parameters"].update(I_33=1, r_CM_x=0, r_CM_y=0)
    monkeypatch.setenv("PYTHON_MODELICA_PARALLEL", "0")
    _, serial = simulate(tmp_path, data)
    monkeypatch.setenv("PYTHON_MODELICA_PARALLEL", "1")
    sim = runner._load_simulator(tmp_path / "project")
    spatial, winding = set(), set()
    dynamics = sim._mechanism.dynamics
    electrical = sim._rates_1

    def spatial_rates(*args, **kwargs):
        spatial.add(get_ident())
        return dynamics(*args, **kwargs)

    def winding_rates(*args):
        winding.add(get_ident())
        return electrical(*args)

    sim._mechanism.dynamics = spatial_rates
    sim._rates_1 = winding_rates
    y = runner.record(sim).variables
    assert spatial == {get_ident()}
    assert winding and winding.isdisjoint(spatial)
    for key, values in serial.items():
        np.testing.assert_array_equal(values, y[key], err_msg=key)
    if method == "rk45":
        sim = runner._load_simulator(tmp_path / "project")
        sim.output_interval = .0025
        logged = runner.record(sim).variables
        for key, values in serial.items():
            np.testing.assert_array_equal(
                values, logged[key][::4], err_msg=key)
        assert_allclose(logged["Motor1_w"], logged["Body1_wz"], atol=1e-12)
    # Two equal inertias. Only the forward path accumulates the two delays.
    assert_allclose(np.diff(y["Body1_wz"]), .005 *
                    np.r_[0., 0., 0., y["Motor1_i"][:-4]], atol=1e-12)
    assert_allclose(y["Motor1_w"], y["Body1_wz"], atol=1e-12)
    assert_allclose(np.diff(y["Motor1_i"]), -.01 *
                    y["Body1_wz"][:-1], atol=1e-12)


def shared_shaft():
    data = circuit("RInterface1", "RInterface2", "Torque1", "Body1", "Body2", "RRef1", wires=[
        ("Torque1.p", "RInterface1.p"), ("Torque1.p", "RInterface2.p"),
        ("Torque1.n", "RRef1.p"), ("RRef1.p",
                                   "RInterface1.n"), ("RRef1.p", "RInterface2.n"),
        ("RInterface1.frame_b", "Body1.frame_a"), ("RInterface2.frame_b", "Body2.frame_a"),
    ])
    data["settings"].update(time_step=.01, end_time=.1)
    for block in data["blocks"][:2]:
        block["parameters"]["delaySteps"] = 2
    data["blocks"][2]["parameters"]["tau0"] = 8
    for body, inertia in zip(data["blocks"][3:5], (1, 3)):
        body["parameters"].update(r_CM_x=0, r_CM_y=0, I_33=inertia)
    return data


def test_shared_shaft_retains_its_single_velocity_and_load_split(tmp_path):
    t, y = simulate(tmp_path, shared_shaft())
    assert_allclose(y["Body1_wz"], 2 * np.maximum(t - .02, 0), atol=1e-12)
    assert_allclose(y["Body2_wz"], y["Body1_wz"], atol=1e-12)
    assert_allclose(y["RInterface1_tau"][2:], 2)
    assert_allclose(y["RInterface2_tau"][2:], 6)
