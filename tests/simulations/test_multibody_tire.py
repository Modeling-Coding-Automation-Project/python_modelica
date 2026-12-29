"""Ground contact, wheel axes, slip and six-axis transmission through a hub."""

from math import atan, atan2, cos, hypot, sin, tanh

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.simulations.multibody import MultibodySystem
from tests.simulations.test_multibody import part, run
from tests.simulations.test_multibody_interfaces import simulate
from tests.support.circuits import circuit


def wheel(initial, **parameters):
    body = part("Body", 1, m=20, initial={"z": .28, **initial})
    tire = part("MagicFormulaTire3D", 1, name="Wheel", **parameters)
    return MultibodySystem([body, tire], 0.)


@pytest.mark.parametrize("z,vz,fz", [(.31, -10., 0.), (.28, 3., 0.), (.28, -1., 5500.)])
def test_contact_gives_no_tension_and_no_traction_in_air(z, vz, fz):
    y = wheel(dict(z=1+z, vz=vz, vx=10., vy=.5, wy=45.), groundZ=1).sample()
    assert_allclose(y["Wheel_gap"], z-.3)
    assert_allclose(y["Wheel_fz"], fz)
    if not fz:
        assert_allclose([y["Wheel_" + key] for key in ("fx", "fy", "mx", "my", "mz")], 0.)


def test_vertical_rebound_refreshes_the_spring_force_at_each_stage():
    # The 20 kg wheel rebounds at sqrt(k/m) = 100 rad/s until it loses contact.
    model = wheel({}, c=0)
    y = run(model, steps=20, h=.0005)
    assert_allclose(y["Body_z"], .3 - .02*cos(1.), atol=2e-9, rtol=0)
    assert_allclose(y["Body_vz"], 2*sin(1.), atol=2e-7, rtol=0)
    y = run(model, steps=10, h=.001)
    assert y["Wheel_gap"] > 0 and y["Wheel_fz"] == 0
    assert_allclose(run(model, steps=10, h=.001)["Body_vz"], y["Body_vz"])


@pytest.mark.parametrize("v,w,slip", [(0., 0., 0.), (14., 50., 0.), (14., 0., -1.),
                                      (-14., 0., 1.), (14., 55., .1), (0., -80., -1.5)])
def test_longitudinal_slip_and_reaction_about_loaded_radius(v, w, slip):
    # The wheel can be anywhere in a revolution without changing its heading.
    y = wheel(dict(vx=v, wy=w, qw=.6, qy=.8)).sample()
    x = 10 * slip
    fx = 4000 * sin(1.9 * atan(x - .97 * (x - atan(x))))
    torque = -.28 * (fx + .012 * 4000 * tanh(.28*w))
    assert_allclose([y["Wheel_slip"], y["Wheel_fx"], y["Wheel_my"]], [slip, fx, torque], atol=3e-11)
    assert v*y["Wheel_fx"] + w*y["Wheel_my"] <= 1e-10


def test_combined_slip_limited_by_friction_ellipse():
    y = wheel(dict(vx=10., vy=2., wy=42.), D=.8, Dy=1.2).sample()
    assert_allclose(hypot(y["Wheel_fx"]/.8, y["Wheel_fy"]/1.2), 4000.)
    assert_allclose(y["Wheel_alpha"], atan2(2., 10.))
    assert y["Wheel_fx"] > 0 > y["Wheel_fy"]
    assert_allclose(y["Wheel_mx"], .28 * y["Wheel_fy"])
    assert_allclose(y["Wheel_mz"], -.045 * tanh(10.) * y["Wheel_fy"])


def test_camber_shifts_the_patch_and_affects_the_normal_load():
    gamma = .1
    z = .3 * cos(gamma) - .02
    y = wheel(dict(z=z, qw=cos(gamma/2), qx=sin(gamma/2))).sample()
    assert_allclose([y["Wheel_camber"], y["Wheel_fz"]], [gamma, 4000.])
    assert_allclose(y["Wheel_mx"], 4000 * z * sin(gamma) / cos(gamma))


def test_steered_tire_load_reaches_hub_and_sensor_in_world_axes(tmp_path):
    data = circuit("MagicFormulaTire3D1", "MBS1", "Body1", wires=[
        ("MagicFormulaTire3D1.frame_b", "MBS1.p"), ("MBS1.n", "Body1.frame_a"),
    ])
    tire, _, body = data["blocks"]
    data["settings"].update(gravity=0., time_step=.001, end_time=.001, solver="euler")
    body["parameters"].update(m=20., r_CM_x=0, r_CM_y=0, r_CM_z=0, I_11=1, I_22=1, I_33=1)
    # Yaw by 90 degrees. The wheel heads towards world +Y and spins about -X.
    body["initial"] = dict(z=.28, qw=1., qz=1., vx=-1., vy=10., wx=-40.)
    tire["controller"] = {"read": ["slip", "fx", "fy", "fz", "mx", "my", "mz"]}
    _, y = simulate(tmp_path, data)
    keys = ("fx", "fy", "fz", "mx", "my", "mz")
    fx, fy, fz, mx, my, mz = (y["MagicFormulaTire3D1_" + key][0] for key in keys)
    assert_allclose(y["MagicFormulaTire3D1_slip"][0], .12)
    world_wrench = np.array([-fy, fx, fz, -my, mx, mz])
    assert np.all(abs(world_wrench) > .1)
    assert_allclose([y["MBS1_" + key][0] for key in ("fx", "fy", "fz", "tx", "ty", "tz")], world_wrench)
    speeds = np.array([y["Body1_" + key] for key in ("vx", "vy", "vz", "wx", "wy", "wz")])
    assert_allclose((speeds[:, 1] - speeds[:, 0]) / .001, world_wrench / [20., 20., 20., 1., 1., 1.])
