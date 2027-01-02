"""Analytical motion, effort balances, contact and drives in both solvers."""

import json

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.simulations import runner
from src.python_modelica.simulations.settings import SimulationSettings
from src.python_modelica.simulations.solver import NonExplicitSystemError
from tests import ROOT
from tests.support.circuits import circuit
from tests.support.models import generate, load_model, solve


def simulate(path, data):
    """Compare all outputs of the standalone equations and generated simulator."""
    model = load_model(path, data)
    # Includes checks on reconstruction of eliminated variables.
    generate(model)
    direct = solve(model, SimulationSettings(**data["settings"]))
    numeric = runner.run(path / "project")
    assert_allclose(numeric.time, direct.time)
    assert numeric.variables.keys() == direct.variables.keys()
    for key, values in numeric.variables.items():
        assert_allclose(values, direct.variables[key], atol=1e-10, err_msg=key)
    return numeric.time, numeric.variables


def test_dc_motor_unit_step_with_free_shaft(tmp_path):
    # The free shaft obeys 0.2 w'' + 10 w' + w = 1, with i = w'.
    data = json.loads((ROOT / "documents/guides/dc-motor.json").read_bytes())
    t, x = simulate(tmp_path, data)
    assert_allclose(t, np.linspace(0, 50, 50001))
    a, b = -25 + np.sqrt(620), -25 - np.sqrt(620)
    speed = 1 + (b * np.exp(a * t) - a * np.exp(b * t)) / (a - b)
    current = 5 * (np.exp(a * t) - np.exp(b * t)) / (a - b)
    assert_allclose(x["Motor1_v"], 1)
    assert_allclose(x["Motor1_i"], current, atol=3e-9)
    assert_allclose(x["V1_i"], -x["Motor1_i"], atol=1e-12)
    assert_allclose(x["Motor1_w"], speed, atol=1e-10)
    assert_allclose(x["Motor1_phi"], t - 10 *
                    speed - 0.2 * current, atol=1e-10)
    assert_allclose(x["Motor1_tau"], 0)
    assert_allclose(x["RRef1_tau"], -current, atol=3e-9)


def test_dc_motor_counter_rotation_and_relative_back_emf(tmp_path):
    # The housing and the loaded rotor each have inertia 2. Their absolute
    # momenta cancel, while the back EMF sees their full relative speed.
    data = circuit("Motor1", "J1", "J2", "GND1", wires=[
        ("Motor1.p", "GND1.p"), ("Motor1.n", "GND1.p"),
        ("Motor1.support", "J1.p"), ("Motor1.flange", "J2.p"),
    ])
    data["blocks"][0].update(parameters=dict(
        R=0, L=1, k=1, J=1), initial=dict(i=1))
    data["blocks"][1]["parameters"]["J"] = 2
    t, x = simulate(tmp_path, data)
    assert_allclose(x["Motor1_i"], np.cos(t), atol=1e-10)
    assert_allclose(x["Motor1_w"], np.sin(t), atol=1e-10)
    assert_allclose(x["Motor1_phi"], x["J2_phi"] - x["J1_phi"], atol=1e-10)
    assert_allclose(x["J1_w"], -0.5 * np.sin(t), atol=1e-10)
    assert_allclose(x["J2_w"], -x["J1_w"], atol=1e-10)
    assert_allclose(x["J1_tau"], -x["Motor1_i"])
    assert_allclose(x["Motor1_tau"], -x["J2_tau"])


def test_dc_motor_massless_damped_mount(tmp_path):
    # Support speed = -i, rotor speed = w - i, i' = -w, so w'' + w' + w = 0.
    data = circuit("Motor1", "RDamp1", "RRef1", "GND1", wires=[
        ("Motor1.p", "GND1.p"), ("Motor1.n", "GND1.p"),
        ("Motor1.support", "RDamp1.p"), ("RDamp1.n", "RRef1.p"),
    ])
    data["blocks"][0].update(parameters=dict(
        R=0, L=1, k=1, J=1), initial=dict(i=1))
    t, x = simulate(tmp_path, data)
    frequency = np.sqrt(3) / 2
    assert_allclose(x["Motor1_w"], np.exp(-t / 2) *
                    np.sin(frequency * t) / frequency, atol=1e-10)
    assert_allclose(x["RDamp1_w"], -x["Motor1_i"])
    assert_allclose(x["Motor1_tau"], 0)


def test_dc_motor_and_interface_share_one_reference(tmp_path):
    # Motor acceleration requires a reaction at the housing even with no RRef block.
    connections = [
        ("Motor1.p", "GND1.p"), ("Motor1.n", "GND1.p"),
        ("Motor1.flange", "RInterface1.p"), ("Motor1.support", "RInterface1.n"),
        ("RInterface1.frame_a", "Fixed1.frame_b"), ("RInterface1.frame_b", "Body1.frame_a"),
    ]
    blocks = ["RInterface1", "Motor1", "Body1", "Fixed1", "GND1"]
    implicit = None
    for mode in ("implicit", "explicit"):
        if mode == "explicit":
            blocks.append("RRef1")
            connections.append(("Motor1.support", "RRef1.p"))
        data = circuit(*blocks, wires=connections)
        data["settings"].update(time_step=0.01, end_time=0.2, gravity=0)
        data["blocks"][1].update(parameters=dict(
            R=0, L=1, k=1, J=1), initial=dict(i=1))
        data["blocks"][2]["parameters"].update(
            r_CM_x=0, r_CM_y=0, r_CM_z=0, I_11=1, I_22=1, I_33=1)
        (tmp_path / mode).mkdir()
        t, x = simulate(tmp_path / mode, data)
        if mode == "implicit":
            implicit = x
        else:
            for name, values in implicit.items():
                assert_allclose(values, x[name], atol=1e-10, err_msg=name)
    assert_allclose(x["Motor1_i"], np.cos(t / np.sqrt(2)), atol=1e-10)
    assert_allclose(x["Body1_wz"], np.sin(
        t / np.sqrt(2)) / np.sqrt(2), atol=1e-10)
    assert_allclose(x["RRef1_tau"], -0.5 * x["Motor1_i"])


def test_dc_motor_exchanges_energy_with_external_inertia(tmp_path):
    # Shorted, lossless winding. With total inertia 3 + 1, w' = i/2 and i' = -8 w.
    data = circuit("Motor1", "J1", "GND1", wires=[
        ("Motor1.p", "GND1.p"), ("Motor1.n", "GND1.p"), ("Motor1.flange", "J1.p"),
    ])
    data["blocks"][0].update(parameters=dict(
        R=0, L=0.25, k=2, J=3), initial=dict(i=4))
    t, x = simulate(tmp_path, data)
    assert_allclose(x["Motor1_i"], 4 * np.cos(2 * t), atol=1e-10)
    assert_allclose(x["Motor1_w"], np.sin(2 * t), atol=1e-10)
    assert_allclose(x["Motor1_phi"], x["J1_phi"], atol=1e-10)
    assert_allclose(x["J1_w"], x["Motor1_w"], atol=1e-10)
    assert_allclose(x["J1_tau"], 2 * np.cos(2 * t), atol=1e-10)
    assert_allclose(x["Motor1_tau"], -x["J1_tau"], atol=1e-10)


@pytest.mark.parametrize("source,body,end,base,q,v,f", [
    ("F1", "M1", "Free1", "Ref1", "s", "v", "f"),
    ("Torque1", "J1", "RFree1", "RRef1", "phi", "w", "tau"),
])
def test_acceleration_and_terminal_loads(tmp_path, source, body, end, base, q, v, f):
    data = circuit(source, body, end, base, wires=[
        (source + ".p", body + ".p"), (end + ".p",
                                       body + ".n"), (source + ".n", base + ".p"),
    ])
    drive, mass = data["blocks"][:2]
    drive["parameters"] = {"F" if f == "f" else "tau0": 6}
    mass.update(parameters={"m" if q == "s" else "J": 3},
                initial={q: 1, v: -1})
    t, x = simulate(tmp_path, data)
    for name in (source, body, end):
        assert_allclose(x[f"{name}_{q}"], 1 - t + t**2)
        assert_allclose(x[f"{name}_{v}"], -1 + 2 * t, atol=1e-12)
    for name, effort in [(source, -6), (body, 6), (base, -6), (end, 0)]:
        assert_allclose(x[f"{name}_{f}"], effort)
    assert_allclose(x[f"{base}_{q}"], 0)
    assert_allclose(x[f"{base}_{v}"], 0)


@pytest.mark.parametrize("body,spring,damper,inerter,base,q,v,f", [
    ("M1", "Spring1", "Damp1", "Inerter1", "Ref1", "s", "v", "f"),
    ("J1", "RSpring1", "RDamp1", "RInerter1", "RRef1", "phi", "w", "tau"),
])
def test_critically_damped_motion(tmp_path, body, spring, damper, inerter, base, q, v, f):
    # Unit body and unit inerter. 2 x'' + 8 x' + 8 (x - 0.25) = 0.
    parts = (spring, damper, inerter)
    data = circuit(body, *parts, base, wires=[
        (part + "." + pin, (body if pin == "p" else base) + ".p")
        for part in parts for pin in ("p", "n")
    ])
    data["blocks"][0]["initial"] = {q: 1.25}
    data["blocks"][1]["parameters"] = {"k": 8, q + "0": 0.25}
    data["blocks"][2]["parameters"]["d"] = 8
    t, x = simulate(tmp_path, data)
    expected = (1 + 2 * t) * np.exp(-2 * t)
    speed = -4 * t * np.exp(-2 * t)
    assert_allclose(x[f"{body}_{q}"], 0.25 + expected, atol=1e-10)
    assert_allclose(x[f"{body}_{v}"], speed, atol=1e-10)
    assert_allclose(x[f"{spring}_{f}"], 8 * expected)
    assert_allclose(x[f"{damper}_{f}"], 8 * speed, atol=1e-10)
    assert_allclose(x[f"{inerter}_{f}"], x[f"{body}_{f}"], atol=1e-10)
    assert_allclose(sum(x[f"{part}_{f}"]
                    for part in (body, *parts)), 0, atol=1e-10)


@pytest.mark.parametrize("source,friction,stop,base,q,v,f", [
    ("Vel1", "Fric1", "Stop1", "Ref1", "s", "v", "f"),
    ("Omega1", "RFric1", "RStop1", "RRef1", "phi", "w", "tau"),
])
@pytest.mark.parametrize("direction", [-1, 1])
def test_prescribed_speed_friction_and_contact(tmp_path, source, friction, stop, base, q, v, f, direction):
    data = circuit(source, friction, stop, base, wires=[
        (source + ".n", base + ".p"), (source + ".p", friction + ".p"),
        (source + ".p", stop + ".p"), (stop + ".n",
                                       base + ".p"), (friction + ".n", base + ".p"),
    ])
    data["blocks"][0]["parameters"][v + "0"] = 2 * direction
    data["blocks"][1]["parameters"][v + "Small"] = 1
    data["blocks"][2]["parameters"].update(
        lower=-0.505, upper=0.505, k=100, d=3)
    data["settings"].update(time_step=0.01, solver="euler")
    t, x = simulate(tmp_path, data)
    distance = 2 * t
    assert_allclose(x[f"{source}_{q}"], direction * distance)
    assert_allclose(x[f"{friction}_{f}"], np.tanh(direction * 2))
    contact = np.where(distance > 0.505, 100 * (distance - 0.505) + 6, 0)
    assert_allclose(x[f"{stop}_{f}"], direction * contact)
    assert_allclose(x[f"{source}_{f}"] +
                    x[f"{friction}_{f}"] + x[f"{stop}_{f}"], 0, atol=1e-10)


def test_hard_stop_returns_body_and_does_not_pull_on_release(tmp_path):
    data = circuit("M1", "Stop1", "Ref1", wires=[
                   ("M1.p", "Stop1.p"), ("Stop1.n", "Ref1.p")])
    data["blocks"][0]["initial"] = dict(s=0.95, v=1)
    data["settings"]["end_time"] = 0.25
    _, x = simulate(tmp_path, data)
    s, v = x["M1_s"], x["M1_v"]
    assert 1 < s.max() < 1.04 and -1 < v[-1] < 0
    assert_allclose(x["Stop1_f"], np.where(
        s >= 1, 1000 * (s - 1) + 10 * np.maximum(v, 0), 0))
    assert_allclose(x["M1_f"], -x["Stop1_f"])


def test_inerter_between_moving_bodies_responds_to_relative_acceleration(tmp_path):
    data = circuit("J1", "J2", "RInerter1", "Torque1", wires=[
        ("J1.n", "RInerter1.p"), ("J2.p", "RInerter1.n"),
        ("J1.p", "Torque1.p"), ("J2.n", "Torque1.n"),
    ])
    for body in data["blocks"][:2]:
        body["initial"] = dict(w=3)
    t, x = simulate(tmp_path, data)
    assert_allclose(x["J1_w"], 3 + t / 3)
    assert_allclose(x["J2_w"], 3 - t / 3)
    assert_allclose(x["RInerter1_w"], 2 * t / 3, atol=1e-12)
    assert_allclose(x["RInerter1_tau"], 2 / 3)


def test_two_springs_in_series_share_one_dynamic_coordinate(tmp_path):
    data = circuit("M1", "Spring1", "Spring2", "Ref1", wires=[
        ("M1.n", "Spring1.p"), ("Spring1.n", "Spring2.p"), ("Spring2.n", "Ref1.p"),
    ])
    data["blocks"][0]["initial"] = dict(s=0.5)
    t, x = simulate(tmp_path, data)
    assert_allclose(x["M1_s"], 0.5 * np.cos(np.sqrt(5) * t), atol=1e-10)
    for key in ("s", "v"):
        assert_allclose(x["Spring1_" + key], x["M1_" + key] / 2)
        assert_allclose(x["Spring2_" + key], x["Spring1_" + key])


def test_scoped_motion_and_controller_with_electrical_and_thermal_signals(tmp_path):
    data = circuit("F1", "Ref1", "V1", "R1", "GND1", "Mass1", wires=[
        ("F1.p", "drive.input"), ("F1.n", "Ref1.p"),
        ("V1.p", "R1.p"), ("V1.n", "R1.n"), ("R1.n", "GND1.p"),
    ])
    data["settings"].update(time_step=0.01, end_time=0.1,
                            controller_time_step=0.02)
    data["blocks"][0]["controller"] = {"write": ["F"]}
    data["blocks"][3]["controller"] = {"read": ["v"]}
    child = circuit("M1", wires=[("M1.p", "input.p")])
    del child["settings"]
    child["connections"][0]["id"] = "internal"
    child["blocks"][0]["controller"] = {"read": ["v"]}
    child["blocks"].append(dict(name="Port1", id="input", x=0, y=0, type="Port", parameters={},
                                domain="translational", rotation=0))
    data["blocks"].append(dict(name="Axis", id="drive", type="Subsystem", diagram=child,
                               parameters={}, x=0, y=0, rotation=0))
    data["controller_code"] = "F1_F = R1_v - components.Axis.M1.v"
    load_model(tmp_path, data)
    runner.run(tmp_path / "project")
    with np.load(tmp_path / "project/result.npz", allow_pickle=False) as values:
        speed = values["Axis.M1_v"]
        assert_allclose(values["R1_v"], 12)
        assert_allclose(values["Mass1_T"], 293.15)
        assert_allclose(speed[::2], 12 * (1 - 0.98 ** np.arange(6)))
        assert_allclose(values["F1_F"], np.repeat(12 - speed[::2], 2)[:-1])
        assert_allclose(values["Axis.M1_f"], values["F1_F"])


def test_missing_mechanical_reference_is_diagnosed(tmp_path):
    data = circuit("Torque1", "RDamp1", wires=[
                   ("Torque1.p", "RDamp1.p"), ("Torque1.n", "RDamp1.n")])
    model = load_model(tmp_path, data)
    with pytest.raises(NonExplicitSystemError, match="機械系の基準"):
        solve(model, SimulationSettings())
