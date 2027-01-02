"""Spring and damper forces on free coordinates of MultiBody joints."""

from math import exp, pi

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.simulations.multibody import MultibodySystem
from .test_multibody import part, run


@pytest.mark.parametrize("kind,params,initial,acceleration", [
    ("Prismatic", dict(k=4, d=1, offset_x=8), dict(s=.5, v=-1), dict(v=-1)),
    ("Revolute", dict(k=4, d=1), dict(phi=4, w=-1), dict(w=-15)),
    ("Cylindrical", dict(k_s=4, d_s=1, k_phi=6, d_phi=.5),
     dict(s=.5, v=-1, phi=-.25, w=.5), dict(v=-1, w=1.25)),
    ("Planar", dict(k_s=4, d_s=1, k_phi=6, d_phi=.5),
     dict(s1=.5, v1=1, s2=-.75, v2=2, phi=.25, w=-.5), dict(v1=-3, v2=1, w=-1.25)),
    ("Universal", dict(k1=4, d1=1, k2=6, d2=.5),
     dict(phi1=.5, w1=1, phi2=-.25, w2=-.5), dict(w1=-3, w2=1.75)),
])
def test_each_free_coordinate_gets_its_own_restoring_force(kind, params, initial, acceleration):
    # Unit mass, unit isotropic inertia and a centered body give q'' = -k q - d q'.
    joint = part(kind, 1, initial=initial, **params)
    model = MultibodySystem([joint, part("Body", 1)], 0)
    model.step(.1, "euler", {})
    y = model.sample()
    for key, a in acceleration.items():
        assert_allclose(y[f"{kind}_{key}"], initial[key] + .1 * a)


@pytest.mark.parametrize("sign", [-1, 1])
def test_spherical_spring_uses_short_rotation_independent_of_quaternion_sign(sign):
    # Both inputs represent +90 degrees around (3/5, -4/5, 0).
    initial = dict(qw=5 * sign, qx=3 * sign, qy=-4 * sign, wx=-1, wy=.5, wz=2)
    joint = part("Spherical", 1, initial=initial, k=2, d=3)
    model = MultibodySystem([joint, part("Body", 1)], 0)
    model.step(.1, "euler", {})
    y = model.sample()
    w = np.array([-1, .5, 2])
    torque = -pi * np.array([.6, -.8, 0]) - 3 * w
    assert_allclose([y["Body_w" + axis] for axis in "xyz"], w + .1 * torque)


def test_joint_forces_are_internal_to_a_free_pair():
    base = part("Body", 1, name="Base", m=3, initial=dict(vx=2))
    slide = part("Prismatic", 2, parent=1, k=2, d=1, initial=dict(s=1, v=-.5))
    model = MultibodySystem([base, slide, part("Body", 2)], 0)
    model.step(.2, "euler", {})
    y = model.sample()
    # A reaction of 1.5 N on the base and -1.5 N on the slider preserves momentum.
    assert_allclose([y["Base_vx"], y["Body_vx"]], [2.1, 1.2])


def test_reversed_cut_hinge_supplies_the_spring_and_damping_in_a_loop():
    # Start beyond pi to check that the return spring retains its winding.
    hinge = part("Revolute", 1, name="Hinge", initial=dict(phi=4))
    cut = part("Revolute", 0, name="Return", parent=1,
               k=4, d=4, initial=dict(phi=-4))
    y = run(MultibodySystem(
        [part("Fixed", 0), hinge, cut, part("Body", 1)], 0))
    # Critically damped free motion: phi(t) = 4 (1 + 2t) exp(-2t).
    assert_allclose([y["Hinge_phi"], y["Hinge_w"], y["Return_phi"], y["Return_w"]],
                    4 * exp(-2) * np.array([3, -4, -3, 4]), rtol=0, atol=1e-8)
