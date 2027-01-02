"""Analytical speed ratios, shaft reactions and power balances of rigid gear trains."""

from numpy.testing import assert_allclose
import pytest

from tests.simulations.test_mechanics import simulate
from tests.support.circuits import circuit
from tests.support.models import load_model


def check_ideal(x, name, **shafts):
    """Positive torque at each port enters the gear, including at the housing."""
    power = 0
    for pin, (speed, torque) in shafts.items():
        w, tau = x[name + "_w" + pin], x[name + "_tau" + pin]
        assert_allclose(w, speed, atol=1e-11)
        assert_allclose(tau, torque, atol=1e-11)
        power += w * tau
    assert_allclose(power, 0, atol=1e-10)
    assert_allclose(x[name + "_lossPower"], 0, atol=1e-11)


@pytest.mark.parametrize("name,base,follower,case,settings,ratio", [
    ("Gear1", "B", "F", None, {}, -2),
    ("Gear1", "B", "F", None, dict(ratio=.5, reverse=0), .5),
    ("VariableEffGear1", "B", "F", None, {}, -2),
    ("WormGear1", "W", "G", None, {}, 25),
    ("WormGear1", "W", "G", None, dict(reverse=1), -25),
    ("Cycloidal1", "B", "F", "R", {}, -5),
    ("Harmonic1", "B", "F", "C", {}, -50),
])
def test_output_inertia_reflected_to_input(tmp_path, name, base, follower, case, settings, ratio):
    data = circuit(name, "Torque1", "J1", "J2", "RRef1", wires=[
        (name + "." + base, "J1.p"), ("J1.n",
                                      "Torque1.p"), ("Torque1.n", "RRef1.p"),
        (name + "." + follower, "J2.p"),
    ])
    gear, source, _, load, _ = data["blocks"]
    gear["parameters"].update(settings)
    source["parameters"]["tau0"] = 2
    load["parameters"]["J"] = 3
    data["settings"]["end_time"] = .1
    t, x = simulate(tmp_path, data)
    # The input inertia is 1 kg·m² and the output rotates at 1/ratio.
    acceleration = 2 / (1 + 3 / ratio**2)
    assert_allclose(x[name + "_phi" + base], .5 * acceleration * t**2)
    assert_allclose(x[name + "_phi" + follower], .5 *
                    acceleration * t**2 / ratio)
    input_torque, output_torque = 2 - acceleration, -3 * acceleration / ratio
    ports = {base: (acceleration * t, input_torque),
             follower: (acceleration * t / ratio, output_torque)}
    if case:
        # The unconnected ring or circular spline is fixed and takes the net torque.
        ports[case] = (0, -input_torque - output_torque)
    check_ideal(x, name, **ports)


@pytest.mark.parametrize("name,case", [("Cycloidal1", "R"), ("Harmonic1", "C")])
def test_reducer_motion_relative_to_rotating_case(tmp_path, name, case):
    data = circuit(name, "Omega1", "Omega2", "RDamp1", "RRef1", wires=[
        (name + ".B", "Omega1.p"), (name + "." +
                                    case, "Omega2.p"), (name + ".F", "RDamp1.p"),
        ("Omega1.n", "RRef1.p"), ("Omega2.n", "RRef1.p"), ("RDamp1.n", "RRef1.p"),
    ])
    gear, base, housing, _, _ = data["blocks"]
    gear["parameters"].update(teeth=40, ringTeeth=42)
    base["parameters"]["w0"] = 23
    housing["parameters"]["w0"] = 3
    data["settings"]["end_time"] = .05
    _, x = simulate(tmp_path, data)
    # Relative speeds are +20 and −1 rad/s. The stationary damper sees +2 rad/s.
    check_ideal(x, name, B=(23, -.1), F=(2, -2), **{case: (3, 2.1)})


@pytest.mark.parametrize("name,settings,leverage", [
    ("Planetary1", {}, 2),
    ("Compound1", dict(ratio=3, planetRatio=.5), 1.5),
    ("DoublePinion1", dict(ratio=3, planetRatio=.5), -3),
])
def test_two_moving_inputs_drive_loaded_carrier(tmp_path, name, settings, leverage):
    data = circuit(name, "Omega1", "Omega2", "RDamp1", "RRef1", wires=[
        (name + ".S", "Omega1.p"), (name + ".R",
                                    "Omega2.p"), (name + ".C", "RDamp1.p"),
        ("Omega1.n", "RRef1.p"), ("Omega2.n", "RRef1.p"), ("RDamp1.n", "RRef1.p"),
    ])
    gear, sun, ring, _, _ = data["blocks"]
    gear["parameters"].update(settings)
    sun["parameters"]["w0"] = 11
    ring["parameters"]["w0"] = 3
    data["settings"]["end_time"] = .05
    t, x = simulate(tmp_path, data)
    carrier = (11 + leverage * 3) / (1 + leverage)
    torque = carrier / (1 + leverage)
    assert_allclose(x[name + "_phiC"], carrier * t)
    check_ideal(x, name, S=(11, torque), R=(
        3, leverage * torque), C=(carrier, -carrier))


def test_ravigneaux_suns_rotate_in_opposite_directions_relative_to_carrier(tmp_path):
    data = circuit("Ravigneaux1", "Omega1", "Omega2", "RDamp1", "RDamp2", "RRef1", wires=[
        ("Ravigneaux1.C", "Omega1.p"), ("Ravigneaux1.R", "Omega2.p"),
        ("Ravigneaux1.SL", "RDamp1.p"), ("Ravigneaux1.SS", "RDamp2.p"),
        *[(part + ".n", "RRef1.p")
          for part in ("Omega1", "Omega2", "RDamp1", "RDamp2")],
    ])
    _, carrier, ring, _, small_load, _ = data["blocks"]
    carrier["parameters"]["w0"] = 8
    ring["parameters"]["w0"] = -2
    small_load["parameters"]["d"] = 2
    data["settings"]["end_time"] = .05
    t, x = simulate(tmp_path, data)
    # Ring speed relative to C is −10, so the two suns have relative speeds +20, −30.
    assert_allclose(x["Ravigneaux1_phiSL"], 28 * t)
    assert_allclose(x["Ravigneaux1_phiSS"], -22 * t)
    check_ideal(x, "Ravigneaux1", C=(8, 172),
                R=(-2, -188), SL=(28, -28), SS=(-22, 44))


@pytest.mark.parametrize("name,reverse", [("Diff1", 0), ("Diff1", 1), ("LSD1", 0)])
def test_differential_splits_torque_equally_between_unequal_wheels(tmp_path, name, reverse):
    data = circuit(name, "Torque1", "J1", "J2", "RRef1", wires=[
        (name + ".D", "Torque1.p"), ("Torque1.n", "RRef1.p"),
        (name + ".S1", "J1.p"), (name + ".S2", "J2.p"),
    ])
    gear, source, _, wheel, _ = data["blocks"]
    gear["parameters"]["reverse"] = reverse
    if name == "LSD1":
        gear["parameters"]["preloadForce"] = 0
    source["parameters"]["tau0"] = 3
    wheel["parameters"]["J"] = 3
    data["settings"]["end_time"] = .1
    t, x = simulate(tmp_path, data)
    # With the clutch unloaded a 4:1 final drive splits 12 N·m equally.
    torque = -6 if reverse else 6
    check_ideal(x, name, D=(16 * t, 3), S1=(torque * t, -torque),
                S2=(torque * t / 3, -torque))


def test_two_simple_stages_and_a_fixed_ring_planetary_stage(tmp_path):
    data = circuit("Gear1", "Gear2", "Planetary1", "Omega1", "RDamp1", "RRef1", wires=[
        ("Omega1.p", "Gear1.B"), ("Gear1.F",
                                  "Gear2.B"), ("Gear2.F", "Planetary1.S"),
        ("Planetary1.C", "RDamp1.p"), ("Planetary1.R", "RRef1.p"),
        ("Omega1.n", "RRef1.p"), ("RDamp1.n", "RRef1.p"),
    ])
    _, stage, planetary, drive, load, _ = data["blocks"]
    stage["parameters"]["ratio"] = 3
    planetary["parameters"]["ratio"] = 3
    drive["parameters"]["w0"] = 24
    load["parameters"]["d"] = 6
    data["settings"]["end_time"] = .05
    _, x = simulate(tmp_path, data)
    # Two reversals and a carrier reduction give a 24:1 speed ratio.
    check_ideal(x, "Gear1", B=(24, .25), F=(-12, .5))
    check_ideal(x, "Gear2", B=(-12, -.5), F=(4, -1.5))
    check_ideal(x, "Planetary1", S=(4, 1.5), R=(0, 4.5), C=(1, -6))


def test_conflicting_imposed_speeds_are_not_silently_replaced(tmp_path):
    data = circuit("Gear1", "Omega1", "Omega2", "RRef1", wires=[
        ("Omega1.p", "Gear1.B"), ("Omega2.p", "Gear1.F"),
        ("Omega1.n", "RRef1.p"), ("Omega2.n", "RRef1.p"),
    ])
    model = load_model(tmp_path, data)
    with pytest.raises(ValueError, match="歯車"):
        model.generate()


def test_backdriven_gear_preserves_independent_output_initial_state(tmp_path):
    data = circuit("Gear1", "J1", wires=[("Gear1.F", "J1.p")])
    gear, inertia = data["blocks"]
    gear["parameters"]["JB"] = 3
    inertia["initial"] = dict(phi=1.2, w=-3)
    data["settings"]["end_time"] = .1
    t, x = simulate(tmp_path, data)
    # The connected inertia supplies the initial state, including in reverse drive.
    assert_allclose(x["Gear1_phiF"], 1.2 - 3 * t)
    assert_allclose(x["Gear1_phiB"], -2.4 + 6 * t)
    check_ideal(x, "Gear1", B=(6, 0), F=(-3, 0))


@pytest.mark.parametrize("planet_ratio,spin", [(1, -4), (2, -6)])
def test_internal_shaft_and_pinion_inertias_store_input_work(tmp_path, planet_ratio, spin):
    data = circuit("DoublePinion1", "Torque1", "RRef1", wires=[
        ("DoublePinion1.S", "Torque1.p"), ("DoublePinion1.C",
                                           "RRef1.p"), ("Torque1.n", "RRef1.p"),
    ])
    gear, source, _ = data["blocks"]
    gear["parameters"].update(planetRatio=planet_ratio, JS=1, JR=4, JPlanet=.5)
    source["parameters"]["tau0"] = 10
    data["settings"]["end_time"] = .1
    t, x = simulate(tmp_path, data)
    # With the carrier fixed the ring always turns at half the sun speed.
    # Changing the relative pinion diameters changes the reflected inertia only.
    equivalent = 1 + 4 / 2**2 + .5 * spin**2
    sun, ring = x["DoublePinion1_wS"], x["DoublePinion1_wR"]
    assert_allclose(sun, 10 * t / equivalent)
    assert_allclose(ring, sun / 2)
    assert_allclose(x["DoublePinion1_tauR"], 0)
    assert_allclose(x["DoublePinion1_tauS"], 10)
    energy = .5 * (sun**2 + 4 * ring**2 + .5 * (spin * sun)**2)
    assert_allclose(energy, 10 * x["DoublePinion1_phiS"])
    assert_allclose(x["DoublePinion1_lossPower"], 0)
