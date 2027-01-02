"""Rotational and translational motion, reflected inertia and drive losses."""

import math

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.simulations.runner import run
from src.python_modelica.simulations.settings import SimulationSettings
from tests.simulations.test_mechanics import simulate
from tests.support.circuits import circuit
from tests.support.models import load_model, solve


def driven(name, *, back=False, **params):
    """Drive either port at constant speed with a viscous load at the other."""
    shaft, slider = ("S", "N") if name == "Screw1" else ("P", "R")
    if back:
        data = circuit(name, "Vel1", "RDamp1", "RRef1", "Ref1", wires=[
            (name + "." + slider, "Vel1.p"), ("Vel1.n", "Ref1.p"),
            (name + "." + shaft, "RDamp1.p"), ("RDamp1.n", "RRef1.p"),
        ])
        data["blocks"][1]["parameters"]["v0"] = -.1
    else:
        data = circuit(name, "Omega1", "Damp1", "RRef1", "Ref1", wires=[
            (name + "." + shaft, "Omega1.p"), ("Omega1.n", "RRef1.p"),
            (name + "." + slider, "Damp1.p"), ("Damp1.n", "Ref1.p"),
        ])
        data["blocks"][1]["parameters"]["w0"] = math.tau
        data["blocks"][2]["parameters"]["d"] = 1000
    data["blocks"][0]["parameters"].update(params)
    data["settings"]["end_time"] = .01
    return data


@pytest.mark.parametrize("name,shaft,slider,params,travel", [
    ("Screw1", "S", "N", {}, .015),
    ("Screw1", "S", "N", dict(reverse=1, lead=.04), -.04),
    ("Rack1", "P", "R", dict(radius=.05), math.tau * .05),
    ("Rack1", "P", "R", dict(parameterization=1,
     teeth=30, pitch=.004, reverse=1), -.12),
])
def test_travel_per_revolution_and_effort_balance(tmp_path, name, shaft, slider, params, travel):
    t, x = simulate(tmp_path, driven(name, **params))
    assert_allclose(x[name + "_phi" + shaft], math.tau * t)
    assert_allclose(x[name + "_w" + shaft], math.tau)
    assert_allclose(x[name + "_s" + slider], travel * t)
    assert_allclose(x[name + "_v" + slider], travel)
    assert_allclose(x[name + "_f" + slider], -1000 * travel)
    assert_allclose(x[name + "_tau" + shaft], 1000 * travel**2 / math.tau)
    assert_allclose(x[name + "_lossPower"], 0, atol=1e-12)


def test_motor_inertia_and_mass_reflected_through_gear_and_screw(tmp_path):
    data = circuit("Gear1", "Screw1", "J1", "M1", "Torque1", "RRef1", wires=[
        ("Torque1.p", "J1.p"), ("Torque1.n", "RRef1.p"), ("J1.p", "Gear1.B"),
        ("Gear1.F", "Screw1.S"), ("Screw1.N", "M1.p"),
    ])
    data["blocks"][1]["parameters"]["lead"] = .02
    data["blocks"][2]["parameters"]["J"] = .001
    data["blocks"][3]["parameters"]["m"] = 200
    data["settings"]["end_time"] = .05
    t, x = simulate(tmp_path, data)
    # One motor revolution produces half a screw revolution in the opposite direction.
    ratio = -.01 / math.tau
    acceleration = 1 / (.001 + 200 * ratio**2)
    assert_allclose(x["J1_w"], acceleration * t)
    assert_allclose(x["M1_v"], ratio * acceleration * t)
    assert_allclose(x["M1_s"], .5 * ratio * acceleration * t**2)
    assert_allclose(x["Screw1_fN"], -200 * ratio * acceleration)
    assert_allclose(x["Gear1_tauF"], -x["Screw1_tauS"])


def test_linear_force_backdrives_pinion_and_inertia(tmp_path):
    data = circuit("Rack1", "M1", "J1", "F1", "Ref1", wires=[
        ("F1.n", "Ref1.p"), ("F1.p", "M1.p"), ("M1.p",
                                               "Rack1.R"), ("Rack1.P", "J1.p"),
    ])
    data["blocks"][0]["parameters"].update(radius=.2, reverse=1)
    data["blocks"][3]["parameters"]["F"] = 52
    data["settings"]["end_time"] = .05
    t, x = simulate(tmp_path, data)
    # The pinion reflects 1/.2² = 25 kg in addition to the 1 kg mass.
    assert_allclose(x["M1_v"], 2 * t)
    assert_allclose(x["J1_w"], -10 * t)
    assert_allclose(x["Rack1_fR"], 50)
    assert_allclose(x["Rack1_tauP"], 10)


# A square thread is self-locking when tan(lead angle) < friction.
LOCKING_THREAD = dict(losses=1, leadAngle=math.atan(.05),
                      halfAngle=0, friction=.08)


def self_locking_screw(force, torque):
    data = circuit("Screw1", "M1", "J1", "F1", "Ref1", "Torque1", "RRef1", wires=[
        ("F1.n", "Ref1.p"), ("F1.p", "M1.p"), ("M1.p",
                                               "Screw1.N"), ("Screw1.S", "J1.p"),
        ("Torque1.p", "J1.p"), ("Torque1.n", "RRef1.p"),
    ])
    data["blocks"][0]["parameters"].update(LOCKING_THREAD)
    data["blocks"][3]["parameters"]["F"] = force
    data["blocks"][5]["parameters"]["tau0"] = torque
    data["settings"]["end_time"] = .1
    return data


@pytest.mark.parametrize("force", [-1000, 1000])
def test_self_locking_thread_holds_the_load_without_motor_torque(tmp_path, force):
    _, x = simulate(tmp_path, self_locking_screw(force, 0))
    assert_allclose(x["Screw1_fN"], force)
    for key in ("tauS", "wS", "vN", "lossPower"):
        assert_allclose(x["Screw1_" + key], 0, atol=1e-12)


@pytest.mark.parametrize("factor", [.9, 1.1])
def test_screw_motor_torque_must_exceed_release_threshold(tmp_path, factor):
    # Load and motor push in the same direction. The nut alone cannot turn the screw.
    release = 1000 * .015 / math.tau * (.08 / .05 - 1) / (1 + .08 * .05)
    _, x = simulate(tmp_path, self_locking_screw(1000, factor * release))
    if factor < 1:
        assert_allclose(x["Screw1_wS"], 0, atol=1e-12)
        assert_allclose(x["Screw1_tauS"], factor * release)
    else:
        assert x["Screw1_wS"][-1] > 0
        assert x["Screw1_vN"][-1] > 0
        assert x["Screw1_lossPower"][-1] > 0
    power = x["Screw1_tauS"] * x["Screw1_wS"] + x["Screw1_fN"] * x["Screw1_vN"]
    assert_allclose(x["Screw1_lossPower"], power, atol=1e-12)


def test_sliding_screw_stops_and_holds_under_continuing_nut_load(tmp_path):
    data = self_locking_screw(1000, 0)
    ratio = .015 / math.tau
    data["blocks"][1]["initial"] = dict(v=.5 * ratio)
    data["blocks"][2]["initial"] = dict(w=.5)
    data["settings"]["end_time"] = .5
    t, x = simulate(tmp_path, data)
    # The nut pushes in the direction of travel, yet the negative backdrive
    # efficiency brings the shaft to rest. Both J and m are one in SI units.
    efficiency = (1 - .08 / .05) / (1 + .08 * .05)
    acceleration = efficiency * ratio * 1000 / (1 + efficiency * ratio**2)
    speed = np.maximum(.5 + acceleration * t, 0)
    assert_allclose(x["Screw1_wS"], speed, atol=1e-11)
    assert_allclose(x["Screw1_vN"], ratio * speed, atol=1e-11)
    assert_allclose(x["Screw1_fN"][speed == 0], 1000)
    assert_allclose(x["Screw1_lossPower"][speed == 0], 0, atol=1e-12)
    assert np.all(x["Screw1_lossPower"][speed > 0] > 0)


def test_self_locking_screw_can_drive_a_damper_from_the_shaft(tmp_path):
    _, x = simulate(tmp_path, driven("Screw1", **LOCKING_THREAD))
    efficiency = (1 - .08 * .05) / (1 + .08 / .05)
    assert_allclose(-math.tau * x["Omega1_tau"], 1000 * .015**2 / efficiency)


def test_self_locking_screw_rejects_forced_nut_speed_against_passive_shaft(tmp_path):
    # A velocity source on the nut cannot supply the required release torque on the shaft.
    data = driven("Screw1", back=True, **LOCKING_THREAD)
    model = load_model(tmp_path, data)
    with pytest.raises(ValueError, match="セルフロック|self-locking"):
        solve(model, SimulationSettings(**data["settings"]))
    with pytest.raises(ValueError, match="セルフロック|self-locking"):
        run(tmp_path / "project")


@pytest.mark.parametrize("name,params,forward,backward", [
    ("Screw1", dict(losses=1, frictionModel=1), .75, .45),
    ("Screw1", dict(losses=1, leadAngle=math.atan(.5), halfAngle=math.acos(.8), friction=.1),
     .75, .6 / .85),
    ("Screw1", dict(losses=2, temperature=290), .725, .475),
    ("Rack1", dict(losses=1, reverse=1), .8, .8),
    ("Rack1", dict(losses=2, temperature=310), .875, .875),
])
@pytest.mark.parametrize("back", [False, True])
def test_efficiency_in_both_power_directions(tmp_path, name, params, forward, backward, back):
    _, x = simulate(tmp_path, driven(name, back=back, **params))
    if back:
        power_in = .1 * x["Vel1_f"]
        power_out = x["RDamp1_w"]**2
    else:
        power_in = -math.tau * x["Omega1_tau"]
        power_out = 1000 * x["Damp1_v"]**2
    assert_allclose(power_out / power_in, backward if back else forward)
    assert_allclose(x[name + "_lossPower"], power_in - power_out)


def test_mesh_loss_fades_at_low_power(tmp_path):
    data = driven("Rack1", losses=1, efficiency=.8, powerThreshold=1)
    data["blocks"][1]["parameters"]["w0"] = .01
    _, x = simulate(tmp_path, data)
    # With 1 mW output, the full-efficiency loss would be .25 mW.
    loss = x["Rack1_lossPower"]
    assert np.all((0 < loss) & (loss < .00025))
    assert_allclose(-.01 * x["Omega1_tau"], .001 + loss)


@pytest.mark.parametrize("name,params,drag", [
    ("Screw1", dict(muS=.1), .1),
    ("Rack1", dict(muP=.1, muR=2), .1 + 2 * .1**2),
])
def test_viscous_losses_without_mesh_friction(tmp_path, name, params, drag):
    _, x = simulate(tmp_path, driven(name, **params))
    assert_allclose(x[name + "_lossPower"], drag * math.tau**2)
    assert_allclose(-math.tau * x["Omega1_tau"],
                    1000 * x["Damp1_v"]**2 + drag * math.tau**2)


def test_gear_then_screw_efficiencies_multiply(tmp_path):
    data = circuit("Gear1", "Screw1", "Omega1", "Damp1", "RRef1", "Ref1", wires=[
        ("Omega1.n", "RRef1.p"), ("Omega1.p", "Gear1.B"), ("Gear1.F", "Screw1.S"),
        ("Screw1.N", "Damp1.p"), ("Damp1.n", "Ref1.p"),
    ])
    gear, screw, motor, load, *_ = data["blocks"]
    gear["parameters"].update(losses=1, efficiency=.85)
    screw["parameters"].update(losses=2, temperature=280)
    motor["parameters"]["w0"] = -2 * math.tau
    load["parameters"]["d"] = 1000
    data["settings"]["end_time"] = .01
    _, x = simulate(tmp_path, data)
    output_power = 1000 * .015**2
    input_power = output_power / (.75 * .85)
    assert_allclose(2 * math.tau * x["Omega1_tau"], input_power)
    assert_allclose(x["Gear1_lossPower"] +
                    x["Screw1_lossPower"], input_power - output_power)


def test_controller_updates_temperature_during_backdrive(tmp_path):
    data = driven("Screw1", back=True, losses=2, temperatureTable=[280, 320],
                  efficiencyTable=[.9, .8], backEfficiencyTable=[.6, .2])
    data["blocks"][0]["controller"] = {
        "write": ["temperature"], "read": ["vN", "tauS", "lossPower"]}
    data["controller_code"] = "Screw1_temperature = 280 if time < .003 else 300 if time < .006 else 320"
    load_model(tmp_path, data)
    result = run(tmp_path / "project")
    x = result.variables
    expected = np.where(result.time < .003, .6,
                        np.where(result.time < .006, .4, .2))
    assert_allclose(x["RDamp1_w"]**2 / (.1 * x["Vel1_f"]), expected)
