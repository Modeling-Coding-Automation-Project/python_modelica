"""Axial work, helical thrust and force-actuated static and sliding friction."""

import math

import numpy as np
from numpy.testing import assert_allclose
import pytest

from tests.simulations.test_mechanics import simulate
from tests.support.circuits import circuit


@pytest.mark.parametrize("reverse,slope", [(0, .5), (1, -.5), (1, 0)])
def test_helical_gear_supported_shaft(tmp_path, reverse, slope):
    data = circuit("Helical1", "Omega1", "RDamp1", "RRef1", wires=[
        ("Helical1.B", "Omega1.p"), ("Helical1.F", "RDamp1.p"),
        ("Omega1.n", "RRef1.p"), ("RDamp1.n", "RRef1.p"),
    ])
    gear, drive, damper, _ = data["blocks"]
    gear["parameters"].update(reverse=reverse, helixAngle=math.atan(slope))
    drive["parameters"]["w0"] = 20
    damper["parameters"]["d"] = 3
    data["settings"].update(end_time=.01)
    _, x = simulate(tmp_path, data)
    assert_allclose(x["Helical1_wF"], -10 if reverse else 10)
    assert_allclose(x["Helical1_tauB"], 15)
    assert_allclose(x["Helical1_thrust"], 15 * slope / .04)
    assert_allclose(x["Helical1_fP"], -x["Helical1_thrust"])
    assert_allclose(x["Helical1_vP"], 0)


def test_helical_gear_moving_flange_transfers_axial_power(tmp_path):
    data = circuit("Helical1", "Torque1", "RRef1", "M1", wires=[
        ("Helical1.B", "Torque1.p"), ("Torque1.n", "RRef1.p"),
        ("Helical1.F", "RRef1.p"), ("Helical1.P", "M1.p"),
    ])
    gear, drive, _, mass = data["blocks"]
    gear["parameters"].update(helixAngle=math.atan(.5))
    drive["parameters"]["tau0"] = 8
    mass["parameters"]["m"] = 5
    data["settings"].update(time_step=.001, end_time=.1)
    t, x = simulate(tmp_path, data)
    # With the follower fixed, all input power accelerates the axial mass.
    assert_allclose(x["Helical1_thrust"], 100)
    assert_allclose(x["Helical1_vP"], 20 * t)
    assert_allclose(x["Helical1_phiB"], 12.5 * x["M1_s"])
    assert_allclose(x["Helical1_wB"] * x["Helical1_tauB"], -
                    x["Helical1_vP"] * x["Helical1_fP"])


@pytest.mark.parametrize("force,torque", [(-100, 0), (0, 0), (100, 3), (150, 4)])
def test_axial_force_controls_breakaway(tmp_path, force, torque):
    data = circuit("ForceClutch1", "J1", "Torque1", "RRef1", "F1", "Ref1", wires=[
        ("ForceClutch1.B", "J1.p"), ("J1.n", "Torque1.p"),
        ("Torque1.n", "RRef1.p"), ("ForceClutch1.F", "RRef1.p"),
        ("ForceClutch1.P", "F1.p"), ("F1.n", "Ref1.p"),
    ])
    data["blocks"][2]["parameters"]["tau0"] = 4
    data["blocks"][4]["parameters"]["F"] = force
    data["settings"].update(time_step=.001, end_time=.02)
    t, x = simulate(tmp_path, data)
    assert_allclose(x["ForceClutch1_normalForce"], max(force, 0))
    assert_allclose(x["ForceClutch1_sP"], 0)
    assert_allclose(x["ForceClutch1_tauB"], torque)
    assert_allclose(x["ForceClutch1_tauF"], -torque)
    assert_allclose(x["J1_w"], (4 - torque) * t)
    assert_allclose(x["ForceClutch1_lossPower"], torque * x["J1_w"])
    assert_allclose(x["ForceClutch1_M"], -np.sign(x["J1_w"]))


@pytest.mark.parametrize("static,torque", [(.18, 24 / 13), (.5, 8)])
def test_clutch_reaction_changes_mesh_thrust(tmp_path, static, torque):
    data = circuit("Helical1", "ForceClutch1", "J1", "J2", "Torque1", "RRef1", wires=[
        ("Helical1.B", "J1.p"), ("J1.n", "Torque1.p"), ("Torque1.n", "RRef1.p"),
        ("Helical1.F", "J2.p"), ("J2.n",
                                 "ForceClutch1.B"), ("ForceClutch1.F", "RRef1.p"),
        ("Helical1.P", "ForceClutch1.P"),
    ])
    gear, clutch, _, _, drive, _ = data["blocks"]
    gear["parameters"].update(reverse=0, ratio=1, helixAngle=math.atan(.5))
    clutch["parameters"]["staticFriction"] = static
    drive["parameters"]["tau0"] = 8
    data["settings"].update(time_step=.001, end_time=.02)
    t, x = simulate(tmp_path, data)
    # Two unit inertias give T_mesh = (8 + T_clutch)/2. Sliding requires
    # T_clutch = .375*T_mesh. Holding requires T_clutch = T_mesh = 8.
    assert_allclose(x["ForceClutch1_clutchTorque"], torque)
    assert_allclose(x["Helical1_tauB"], (8 + torque) / 2)
    assert_allclose(x["ForceClutch1_normalForce"], 12.5 * (8 + torque) / 2)
    assert_allclose(x["J1_w"], (8 - torque) * t / 2)


@pytest.mark.parametrize("external,clamping", [(0, 160), (50, 240), (-150, 0)])
def test_clutch_thrust_at_imposed_speed(tmp_path, external, clamping):
    data = circuit("Helical1", "ForceClutch1", "Omega1", "RDamp1", "RRef1", "F1", "Ref1", wires=[
        ("Helical1.B", "Omega1.p"), ("Omega1.n", "RRef1.p"),
        ("Helical1.F", "RDamp1.p"), ("RDamp1.n", "RRef1.p"),
        ("Helical1.F", "ForceClutch1.B"), ("ForceClutch1.F", "RRef1.p"),
        ("Helical1.P", "ForceClutch1.P"), ("F1.p",
                                           "Helical1.P"), ("F1.n", "Ref1.p"),
    ])
    gear, _, drive, damper, _, force, _ = data["blocks"]
    gear["parameters"].update(reverse=0, ratio=1, helixAngle=math.atan(.5))
    drive["parameters"]["w0"] = 8
    damper["parameters"]["d"] = 1
    force["parameters"]["F"] = external
    data["settings"].update(time_step=.001, end_time=.02)
    _, x = simulate(tmp_path, data)
    # An ordinary translational force source shares the thrust node.
    # N = max(0, 12.5 * (8 + .03*N) + external) includes shaft feedback.
    assert_allclose(x["Helical1_fP"] + x["ForceClutch1_fP"] +
                    x["F1_f"], 0, atol=1e-10)
    assert_allclose(x["ForceClutch1_fP"], x["Helical1_thrust"] + external)
    assert_allclose(x["ForceClutch1_normalForce"], clamping)
    assert_allclose(x["ForceClutch1_clutchTorque"], .03 * clamping)
    assert_allclose(x["Helical1_tauB"], 8 + .03 * clamping)
