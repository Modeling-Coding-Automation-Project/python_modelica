"""Air-relative lift, drag and wrench transmission at a moving wing frame."""

from math import atan2, hypot

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.simulations import runner
from src.python_modelica.simulations.multibody import MultibodySystem
from tests.simulations.test_multibody import part
from tests.simulations.test_multibody_interfaces import simulate
from tests.support.circuits import circuit
from tests.support.models import load_model


@pytest.mark.parametrize("speed, climb", [(10., -1.), (20., -2.), (10., 1.)])
def test_wind_and_section_forces_follow_the_rotated_wing(speed, climb):
    # A quarter roll maps local +Z to world -Y. The remaining relative
    # velocity along world Z is spanwise and cannot change the section load.
    body = part("Body", 1, initial=dict(
        qw=1, qx=1, vx=3 + speed, vy=2 - climb, vz=7))
    wing = part("FixedWingForce", 1, S=2, rho=1.2, CL0=.05, CLalpha=4, CLmax=1.3,
                CD0=.02, k=.08, incidence=.02, windX=3, windY=2, windZ=1)
    y = MultibodySystem([wing, body], 0).sample()
    v = hypot(speed, climb)
    alpha = atan2(-climb, speed) + .02
    cl = .05 + 4 * alpha
    lift = 1.2 * v * v * cl
    drag = 1.2 * v * v * (.02 + .08 * cl**2)
    assert_allclose([y["FixedWingForce_" + k] for k in ("speed", "alpha", "lift", "drag")],
                    [v, alpha, lift, drag])
    assert_allclose([y["FixedWingForce_f" + a] for a in "xyz"],
                    [(-climb * lift - speed * drag) / v, (climb * drag - speed * lift) / v, 0], atol=1e-12)


def test_zero_relative_airspeed_produces_no_wrench():
    body = part("Body", 1, initial=dict(vx=10, vz=1))
    wing = part("FixedWingForce", 1, windX=10, windZ=1, incidence=.1)
    model = MultibodySystem([body, wing], 0)
    model.step(.01, "rk4", {})
    y = model.sample()
    assert_allclose([y["FixedWingForce_" + k]
                    for k in ("speed", "lift", "drag", "fx", "fy", "fz")], 0)
    assert_allclose([y["Body_v" + a] for a in "xyz"], [10, 0, 1])


def test_wing_point_velocity_creates_a_pitch_moment_at_the_mount(tmp_path):
    data = circuit("FixedWingForce1", "FixedTranslation1", "MBS1", "Body1", wires=[
        ("FixedWingForce1.frame_b", "FixedTranslation1.frame_b"),
        ("FixedTranslation1.frame_a", "MBS1.p"), ("MBS1.n", "Body1.frame_a"),
    ])
    data["settings"].update(gravity=0, solver="euler",
                            time_step=.001, end_time=.001)
    wing, mount, _, body = data["blocks"]
    wing["parameters"].update(S=2, rho=1, incidence=0,
                              CL0=0, CLalpha=3, CLmax=1, CD0=.03, k=0)
    mount["parameters"]["offset_x"] = 2
    body["parameters"].update(m=5, I_22=4, r_CM_x=0, r_CM_y=0, r_CM_z=0)
    body["initial"] = dict(vx=12, wy=1)
    t, y = simulate(tmp_path, data)
    # At x=2 the initial pitch rate contributes -2 m/s along Z.
    v = hypot(12, 2)
    lift, drag = v * v * 3 * atan2(2, 12), v * v * .03
    fx, fz = (2 * lift - 12 * drag) / v, (12 * lift + 2 * drag) / v
    assert_allclose([y["MBS1_fx"][0], y["MBS1_fz"][0],
                    y["MBS1_ty"][0]], [fx, fz, -2 * fz])
    assert_allclose(y["Body1_vx"], 12 + t * fx / 5)
    assert_allclose(y["Body1_vz"], t * fz / 5)
    assert_allclose(y["Body1_wy"], 1 - t * 2 * fz / 4)
    assert_allclose(y["MBS1_power"], -y["FixedWingForce1_drag"]
                    * y["FixedWingForce1_speed"])


def test_quadratic_drag_updates_within_each_integration_step():
    # dv/dt = -0.1 v² has an analytical solution for forward flight.
    body = part("Body", 1, initial=dict(vx=10))
    wing = part("FixedWingForce", 1, S=2, rho=1, CL0=0, incidence=0, CD0=.1)
    model = MultibodySystem([body, wing], 0)
    for _ in range(20):
        model.step(.05, "rk4", {})
    assert_allclose(model.sample()["Body_vx"], 5., rtol=1e-7)


def test_hinged_wing_uses_its_own_angle_and_point_velocity_without_a_controller(tmp_path):
    data = circuit("FixedWingForce1", "FixedTranslation1", "RInterface1", "Omega1", "Body1", "Fixed1", wires=[
        ("Fixed1.frame_b", "RInterface1.frame_a"), ("RInterface1.frame_b", "Body1.frame_a"),
        ("Omega1.p", "RInterface1.p"), ("Omega1.n", "RInterface1.n"),
        ("Body1.frame_a", "FixedTranslation1.frame_a"), ("FixedTranslation1.frame_b",
                                                         "FixedWingForce1.frame_b"),
    ])
    data["settings"].update(time_step=.01, end_time=.2, gravity=0)
    wing, mount, hinge, drive = data["blocks"][:4]
    wing["parameters"].update(windX=-10, S=2, rho=1, CLalpha=4, CD0=0, k=0)
    mount["parameters"]["offset_x"] = 1
    hinge["parameters"].update(ny=1, nz=0)
    drive["parameters"]["w0"] = 1
    t, y = simulate(tmp_path, data)
    # The point 1 m ahead of the hinge rotates around +Y. Its velocity
    # relative to the air is (10 - sin(t), 0, -cos(t)) in the world frame.
    s, c = np.sin(t), np.cos(t)
    speed = np.hypot(10 - s, c)
    alpha = np.arctan2(1 - 10 * s, 10 * c)
    lift = speed**2 * 4 * alpha
    fx, fz = c * lift / speed, (10 - s) * lift / speed
    assert_allclose(y["FixedWingForce1_alpha"], alpha, atol=1e-12)
    assert_allclose(y["FixedWingForce1_fx"], fx, atol=1e-11)
    assert_allclose(y["FixedWingForce1_fz"], fz, atol=1e-11)
    assert_allclose(y["RInterface1_tau"], c * fz + s * fx, atol=1e-11)


def test_incidence_command_immediately_updates_the_wind_tunnel_support(tmp_path):
    data = circuit("FixedWingForce1", "MBS1", "Fixed1", wires=[
        ("FixedWingForce1.frame_b", "MBS1.p"), ("MBS1.n", "Fixed1.frame_b"),
    ])
    data["settings"].update(time_step=.01, end_time=.04)
    wing = data["blocks"][0]
    wing["parameters"].update(windX=-10, S=2, rho=1, CL0=0, CLalpha=4, CLmax=1)
    wing["controller"] = {
        "read": ["speed", "alpha", "lift"], "write": ["incidence"]}
    data["controller_code"] = """
        assert FixedWingForce1_speed == 10
        assert abs(FixedWingForce1_lift - 400*FixedWingForce1_alpha) < 1e-10
        FixedWingForce1_incidence = .02 - time
    """
    load_model(tmp_path, data)
    result = runner.run(tmp_path / "project")
    y = result.variables
    assert_allclose(y["FixedWingForce1_alpha"], .02 - result.time, atol=1e-12)
    assert_allclose(y["FixedWingForce1_lift"], 400 *
                    (.02 - result.time), atol=1e-10)
    assert_allclose(y["MBS1_fz"], y["FixedWingForce1_lift"])
    assert_allclose(y["MBS1_power"], 0)


@pytest.mark.parametrize("velocity, expected_cl", [((10, -4), 1), ((10, 4), -1), ((0, 10), 0), ((-10, 0), 0)])
def test_lift_is_limited_and_drag_dissipates_energy(velocity, expected_cl):
    x, z = velocity
    body = part("Body", 1, initial=dict(vx=x, vz=z))
    wing = part("FixedWingForce", 1, S=2, rho=1,
                CLalpha=5, CLmax=1, CD0=.05, k=.1)
    y = MultibodySystem([body, wing], 0).sample()
    speed = hypot(x, z)
    assert_allclose(y["FixedWingForce_lift"], speed**2 * expected_cl)
    assert_allclose(y["FixedWingForce_drag"], speed **
                    2 * (.05 + .1 * expected_cl**2))
    power = x * y["FixedWingForce_fx"] + z * y["FixedWingForce_fz"]
    assert_allclose(power, -speed * y["FixedWingForce_drag"])
