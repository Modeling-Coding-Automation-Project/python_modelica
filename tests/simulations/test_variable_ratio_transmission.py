"""Compliance, directional efficiency and on-line control of a two-shaft transmission."""

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.simulations.runner import run
from tests.simulations.test_mechanics import simulate
from tests.support.circuits import circuit
from tests.support.models import load_model


def prescribed(wb, wf, **params):
    data = circuit("Transmission1", "Omega1", "Omega2", "RRef1", wires=[
        ("Transmission1.p", "Omega1.p"), ("Transmission1.n", "Omega2.p"),
        ("Omega1.n", "RRef1.p"), ("Omega2.n", "RRef1.p"),
    ])
    box, base, follower, _ = data["blocks"]
    box["parameters"].update(kp=100, kv=10)
    box["parameters"].update(params)
    base["parameters"]["w0"] = wb
    follower["parameters"]["w0"] = wf
    data["settings"].update(end_time=.02)
    return data


@pytest.mark.parametrize("ratio,reverse", [(2, 0), (2, 1), (-2, 0), (-2, 1)])
def test_shaft_direction_preload_and_reactions(tmp_path, ratio, reverse):
    g = -ratio if reverse else ratio
    data = prescribed(5, 2, ratio=ratio, reverse=reverse)
    data["blocks"][0]["initial"] = {"tau": 3}
    t, x = simulate(tmp_path, data)
    slip = 2 * g - 5
    torque = 3 - 100 * slip * t - 10 * slip
    assert_allclose(x["Transmission1_twist"], -.03 + slip * t)
    assert_allclose(x["Transmission1_wB"], 5)
    assert_allclose(x["Transmission1_wF"], 2)
    assert_allclose(x["Transmission1_tau"], torque)
    assert_allclose(x["Transmission1_tauF"], -g * torque)
    assert_allclose(x["Omega1_tau"], -torque)
    assert_allclose(x["Omega2_tau"], g * torque)
    assert_allclose(x["Transmission1_lossPower"], 10 * slip**2)


@pytest.mark.parametrize("ratio", [0, .0025, -.005, .01])
def test_partial_engagement_and_release_of_stored_twist(tmp_path, ratio):
    data = prescribed(0, 0, ratio=ratio)
    data["blocks"][0]["initial"] = {"tau": 2}
    t, x = simulate(tmp_path, data)
    u = abs(ratio) / .01
    alpha = u**2 * (3 - 2 * u)
    stored = 2 * np.exp(-10 * (1 - alpha) * t)
    assert_allclose(x["Transmission1_twist"], -stored / 100)
    assert_allclose(x["Transmission1_tau"], alpha * stored)
    assert_allclose(x["Transmission1_tauF"], -ratio * alpha * stored)
    assert_allclose(x["Transmission1_lossPower"], (1 - alpha) * stored**2 / 10)


@pytest.mark.parametrize("preload,drive_factor", [(4, .8), (-4, 1.25), (0, 1.)])
def test_bidirectional_power_transfer_and_viscous_drag(tmp_path, preload, drive_factor):
    data = prescribed(10, 5, ratio=2, losses=1, efficiency=.8, muB=.1, muF=.3)
    data["blocks"][0]["initial"] = {"tau": preload}
    _, x = simulate(tmp_path, data)
    base = preload + .1 * 10
    follower = -2 * preload * drive_factor + .3 * 5
    assert_allclose(x["Transmission1_tau"], base)
    assert_allclose(x["Transmission1_tauF"], follower)
    assert_allclose(x["Transmission1_lossPower"], base * 10 + follower * 5)


def test_ratio_command_disengages_then_reverses_without_a_twist_jump(tmp_path):
    data = prescribed(1, .5, ratio=2)
    data["blocks"][0].update(initial={"tau": 3}, controller={
                             "write": ["ratio", "kp", "kv"]})
    data["controller_code"] = """
Transmission1_ratio = 2 if time < .005 else 0 if time < .015 else -1
Transmission1_kp = 100 if time < .005 else 200 if time < .015 else 50
Transmission1_kv = 10 if time < .015 else 4
"""
    load_model(tmp_path, data)
    result = run(tmp_path / "project")
    t, x = result.time, result.variables
    twist = -.03 * np.exp(-20 * np.clip(t - .005, 0, .01)
                          ) - 1.5 * np.maximum(t - .015, 0)
    reverse_torque = -50 * twist + 4 * 1.5
    assert_allclose(x["Transmission1_twist"], twist)
    assert_allclose(x["Transmission1_tau"], np.where(
        t < .005, 3, np.where(t < .015, 0, reverse_torque)))
    assert_allclose(x["Transmission1_tauF"], np.where(
        t < .005, -6, np.where(t < .015, 0, reverse_torque)))


def test_lossless_transmission_drives_massless_damper(tmp_path):
    data = circuit("Transmission1", "Omega1", "RRef1", "RDamp1", wires=[
        ("Transmission1.p", "Omega1.p"), ("Omega1.n", "RRef1.p"),
        ("Transmission1.n", "RDamp1.p"), ("RDamp1.n", "RRef1.p"),
    ])
    data["blocks"][0]["parameters"].update(ratio=2, kp=100, kv=10)
    data["settings"].update(end_time=.01)
    t, x = simulate(tmp_path, data)
    speed = .5 * (1 - np.exp(-400 / 41 * t) / 41)
    assert_allclose(x["Transmission1_wF"], speed)
    assert_allclose(x["Transmission1_tauF"], -speed)


@pytest.mark.parametrize("ratio", [1, 2, 3])
def test_default_inertias_and_time_step_reach_synchronous_speed(tmp_path, ratio):
    data = circuit("Transmission1", "J1", "J2", wires=[
        ("Transmission1.p", "J1.p"), ("Transmission1.n", "J2.p"),
    ])
    data["blocks"][0]["parameters"]["ratio"] = ratio
    data["blocks"][1]["initial"] = {"w": 10}
    data["settings"]["end_time"] = .2
    _, x = simulate(tmp_path, data)
    # With equal inertias the internal reaction preserves wB + wF/g.
    assert_allclose(x["J1_w"] + x["J2_w"] / ratio, 10)
    assert_allclose(x["J1_w"][-1], ratio * x["J2_w"][-1], atol=1e-8)


def test_two_inertias_approach_synchronism_and_conserve_energy_including_losses(tmp_path):
    data = circuit("Transmission1", "J1", "J2", wires=[
        ("Transmission1.p", "J1.p"), ("Transmission1.n", "J2.p"),
    ])
    data["blocks"][0]["parameters"].update(ratio=2, kp=100, kv=10, losses=1, efficiency=.9,
                                           powerThreshold=10)
    data["blocks"][1]["initial"] = {"w": 10}
    data["settings"].update(end_time=.8, time_step=.0001)
    t, x = simulate(tmp_path, data)
    wb, wf, twist = x["J1_w"], x["J2_w"], x["Transmission1_twist"]
    assert_allclose(wb[-1], 2 * wf[-1], atol=1e-3)
    loss = x["Transmission1_lossPower"]
    assert np.min(loss) >= -1e-10
    energy = .5 * (wb**2 + wf**2 + 100 * twist**2)
    assert_allclose(np.trapezoid(loss, t), energy[0] - energy[-1], rtol=1e-5)
