"""Efficiency in both power directions and differential clutch dynamics."""

import math

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.simulations.runner import run
from tests.simulations.test_mechanics import simulate
from tests.support.circuits import circuit
from tests.support.models import load_model


def driven(name="Gear1", *, back=False, **params):
    """Impose 10 rad/s on the driver and load the other shaft with 1 N·m·s/rad."""
    b, f = ("W", "G") if name.startswith("Worm") else ("B", "F")
    if back:
        b, f = f, b
    data = circuit(name, "Omega1", "RDamp1", "RRef1", wires=[
        (name + "." + b, "Omega1.p"), (name + "." + f, "RDamp1.p"),
        ("Omega1.n", "RRef1.p"), ("RDamp1.n", "RRef1.p"),
    ])
    data["blocks"][0]["parameters"].update(params)
    data["blocks"][1]["parameters"]["w0"] = 10
    data["settings"]["end_time"] = .01
    return data


@pytest.mark.parametrize("name,params,forward,backward", [
    ("Gear1", {"efficiency": .9}, .9, .9),
    ("WormGear1", {"frictionModel": 1}, .74, .65),
    ("WormGear1", {"leadAngle": math.pi / 4,
     "pressureAngle": math.pi / 3, "friction": .1}, 2 / 3, 2 / 3),
    ("Cycloidal1", {}, .9, .05),
    ("Harmonic1", {}, .95, .95),
])
@pytest.mark.parametrize("back", [False, True])
def test_forward_and_back_drive(tmp_path, name, params, forward, backward, back):
    _, x = simulate(tmp_path, driven(name, losses=1, back=back, **params))
    input_power = -10 * x["Omega1_tau"]
    output_power = x["RDamp1_w"]**2
    assert_allclose(output_power / input_power, backward if back else forward)
    assert_allclose(x[name + "_lossPower"], input_power - output_power)


def test_controller_changes_efficiency_and_saturates_command(tmp_path):
    data = driven("VariableEffGear1", minEfficiency=.2)
    data["blocks"][0]["controller"] = {
        "write": ["efficiency"], "read": ["wF", "tauB", "lossPower"]}
    data["controller_code"] = "VariableEffGear1_efficiency = 1.2 if time < .003 else .8 if time < .006 else 0"
    load_model(tmp_path, data)
    result = run(tmp_path / "project")
    expected = np.where(result.time < .003, 1.,
                        np.where(result.time < .006, .8, .2))
    x = result.variables
    assert_allclose(x["VariableEffGear1_wF"], -5)
    assert_allclose(x["VariableEffGear1_tauB"], 2.5 / expected)
    assert_allclose(x["VariableEffGear1_lossPower"], 25 / expected - 25)


@pytest.mark.parametrize("name", ["Gear1", "Harmonic1"])
def test_load_table_uses_input_torque_not_output_torque(tmp_path, name):
    data = driven(name, losses=2, torqueTable=[
                  0, 5, 10], efficiencyTable=[.4, .5, .6])
    # Choose the same reflected load on either reducer.
    if name == "Harmonic1":
        data["blocks"][2]["parameters"]["d"] = 625
    _, x = simulate(tmp_path, data)
    assert_allclose(x[name + "_tauB"], 5)
    assert_allclose(x[name + "_lossPower"], 25)


def test_cascade_includes_drag_and_solves_both_mesh_torques(tmp_path):
    data = circuit("Gear1", "Gear2", "Omega1", "RDamp1", "RRef1", wires=[
        ("Gear1.B", "Omega1.p"), ("Gear1.F", "Gear2.B"), ("Gear2.F", "RDamp1.p"),
        ("Omega1.n", "RRef1.p"), ("RDamp1.n", "RRef1.p"),
    ])
    first, second, drive, *_ = data["blocks"]
    first["parameters"].update(losses=1, efficiency=.9, muB=.1)
    second["parameters"].update(losses=1, efficiency=.8)
    drive["parameters"]["w0"] = 20
    data["settings"]["end_time"] = .01
    _, x = simulate(tmp_path, data)
    power = 25 / (.8 * .9) + .1 * 20**2
    assert_allclose(-20 * x["Omega1_tau"], power)
    assert_allclose(x["Gear1_lossPower"] + x["Gear2_lossPower"], power - 25)


def differential(**params):
    data = circuit("LSD1", "J1", "J2", "J3", wires=[
        ("LSD1.D", "J1.p"), ("LSD1.S1", "J2.p"), ("LSD1.S2", "J3.p"),
    ])
    data["blocks"][0]["parameters"].update(params)
    data["blocks"][1]["initial"] = dict(w=10)
    data["settings"]["end_time"] = .12
    return data


@pytest.mark.parametrize("locked", [0, 1])
def test_differential_clutch_synchronizes_without_reversing_slip(tmp_path, locked):
    data = differential(initialLocked=locked)
    t, x = simulate(tmp_path, data)
    # 4 surfaces * 300 N * .13 m * .3 on each wheel. The two wheel
    # speeds sum to 5 rad/s, irrespective of the differential torque.
    slip = np.zeros_like(t) if locked else np.minimum(0, -5 + 2 * 46.8 * t)
    assert_allclose(x["LSD1_slip"], slip, atol=1e-11)
    assert_allclose(x["LSD1_wS1"], (5 + slip) / 2, atol=1e-11)
    assert_allclose(x["LSD1_wS2"], (5 - slip) / 2)
    assert_allclose(x["LSD1_lossPower"], -46.8 * slip, atol=1e-10)
    assert_allclose(x["LSD1_wD"], 10)


def test_differential_holds_against_unequal_load_below_breakaway(tmp_path):
    data = differential(initialLocked=1, muS2=2, losses=1)
    data["blocks"][3]["parameters"]["J"] = 2
    _, x = simulate(tmp_path, data)
    assert_allclose(x["LSD1_wS1"], x["LSD1_wS2"], atol=1e-11)
    assert np.all(x["LSD1_clutchTorque"] > 0)
    assert np.all(x["LSD1_clutchTorque"] < 4 * 300 * .13 * .35)
    power = sum(x["LSD1_w" + p] * x["LSD1_tau" + p] for p in ("D", "S1", "S2"))
    assert_allclose(x["LSD1_lossPower"], power)


def test_clutch_table_varies_with_absolute_slip(tmp_path):
    data = differential(frictionModel=1, speedTable=[
                        0, 2.5, 5], frictionTable=[.3, .2, .1])
    _, x = simulate(tmp_path, data)
    torque = x["LSD1_clutchTorque"]
    expected = 4 * .13 * 300 * (.3 - .04 * abs(x["LSD1_slip"]))
    assert_allclose(abs(torque), np.where(x["LSD1_slip"] == 0, 0, expected))
    assert x["LSD1_slip"][-1] == 0


@pytest.mark.parametrize("losses,direction", [(0, 1), (1, -1), (2, 1)])
def test_backlash_free_travel_then_tooth_contact(tmp_path, losses, direction):
    data = circuit("Gear1", "J1", "J2", wires=[
                   ("Gear1.B", "J1.p"), ("Gear1.F", "J2.p")])
    data["blocks"][0]["parameters"].update(losses=losses, backlash=1, gap=.002)
    data["blocks"][1]["initial"] = {"w": direction}
    data["settings"].update(time_step=.0001, end_time=.025)
    t, x = simulate(tmp_path, data)
    # With r = .1 m the initial free travel takes 10 ms to the first flank.
    free = t < .01
    assert_allclose(x["Gear1_backlashPosition"]
                    [free], direction * .1 * t[free])
    assert_allclose(x["Gear1_tauF"][free], 0)
    assert_allclose(x["Gear1_lossPower"][free], 0)
    assert np.all(x["Gear1_lossPower"] >= 0)
    assert direction * x["J2_w"][-1] < -.4


def test_static_torque_after_uneven_geared_shaft_speeds_synchronize(tmp_path):
    # wS1 - wS2 = 2*wS1 - (2/3)*wD. Roundoff in 2/3 should not cause
    # spurious ±46.8 N·m kinetic torque spikes while carrying a small load.
    data = differential(ratio=3, muS2=1)
    data["blocks"][1]["initial"] = {"w": 10.1}
    data["settings"]["end_time"] = .25
    t, x = simulate(tmp_path, data)
    held = t > .1
    assert_allclose(x["LSD1_slip"][held], 0)
    assert_allclose(x["LSD1_clutchTorque"][held], .5 * x["LSD1_wS2"][held])


def test_dissipated_power_can_drive_a_thermal_mass(tmp_path):
    data = circuit("Gear1", "Omega1", "RDamp1", "RRef1", "Qsrc1", "Mass1", "Tref1", wires=[
        ("Gear1.B", "Omega1.p"), ("Gear1.F", "RDamp1.p"), ("Omega1.n", "RRef1.p"),
        ("RDamp1.n", "RRef1.p"), ("Qsrc1.n", "Mass1.p"), ("Qsrc1.p", "Tref1.p"),
    ])
    gear, drive, _, _, heat, mass, _ = data["blocks"]
    gear["parameters"].update(losses=1, efficiency=.8)
    drive["parameters"]["w0"] = 10
    gear["controller"] = {"read": ["lossPower"]}
    heat["controller"] = {"write": ["Q0"]}
    mass["parameters"].update(m=1, c=50)
    data["controller_code"] = "Qsrc1_Q0 = Gear1_lossPower"
    load_model(tmp_path, data)
    result = run(tmp_path / "project")
    assert_allclose(result.variables["Gear1_lossPower"], 6.25)
    assert_allclose(result.variables["Mass1_T"],
                    293.15 + 6.25 * result.time / 50)
