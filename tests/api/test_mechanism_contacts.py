"""Mechanical viewer contact origins, reaction directions and moments."""

from math import cos, sin, sqrt

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.mechanism_contacts import contact_vectors
from src.python_modelica.simulations.multibody import MultibodySystem
from tests.simulations.test_multibody import part
from tests.simulations.test_multibody_tire import imported_road


def _vectors(parts, *samples):
    system = MultibodySystem(parts, 0.)
    poses = system.motions(system.state.y)
    if not samples:
        samples = [system.sample()]

    def columns(name, fields, *, optional=False):
        keys = [name + "_" + field for field in fields]
        if optional and any(key not in samples[0] for key in keys):
            return None
        return np.array([[sample[key] for key in keys] for sample in samples], dtype=float)

    return {name: values for name, *values in contact_vectors(parts, poses, columns)}


@pytest.mark.parametrize("reverse", [False, True])
def test_contact_point_is_body_local_and_reaction_is_world_resolved(reverse):
    ball = part("Body", 1, name="Ball", shape=2, r_CM_y=.5, r_CM_z=.5,
                initial=dict(x=2., y=-1., z=-.01, qw=1., qz=1.))
    floor = part("Body", 2, name="Floor", lengthX=4., lengthY=4., lengthZ=.1,
                 initial=dict(y=-2., z=-.1), r_CM_x=1., r_CM_y=1., r_CM_z=.05)
    contact = part("ContactForce", 2 if reverse else 1,
                   parent=1 if reverse else 2)
    parts = [ball, floor, contact, part("Fixed", 2)]
    sample = MultibodySystem(parts, 0.).sample()
    free = dict(sample, Ball_z=1., ContactForce_fn=0., ContactForce_fz=0.)
    assert not _vectors(parts, free)
    assert not _vectors(
        parts, {k: v for k, v in sample.items() if not k.startswith("ContactForce_")})
    result = _vectors(parts, free, sample)
    assert set(result) == {"Ball", "Floor"}
    point, force, center, torque = result["Ball"]
    assert_allclose(point[1], [.5, .5, .005])
    assert_allclose(force, [[0, 0, 0], [0, 0, 100]])
    assert_allclose(center, [0, .5, .5])
    assert_allclose(torque, [[0, 0, 0], [50, 0, 0]], atol=1e-12)
    point, reaction, _, moment = result["Floor"]
    assert_allclose(point[1], [1.5, 1.5, .095])
    assert_allclose(reaction, -force)
    assert_allclose(moment, [[0, 0, 0], [-50, 50, 0]], atol=1e-12)


def test_symmetric_patch_retains_spin_friction_and_omits_a_bare_plane():
    box = part("Body", 1, r_CM_x=.5, r_CM_y=.5, r_CM_z=.5,
               initial=dict(z=-.01, vx=.5, vy=-.5, wz=1.))
    result = _vectors([box, part("Fixed", 0), part("ContactForce", 1)])
    assert set(result) == {"Body"}
    point, force, _, torque = result["Body"]
    # The four corner forces have no net slip force but a nonzero couple.
    assert_allclose(point, [[.5, .5, .005]])
    assert_allclose(force, [[0., 0., 400.]], atol=1e-12)
    assert_allclose(
        torque, [[0., 0., -400 * .4 * .5 / sqrt(.5 + .01**2)]], atol=1e-12)


def test_held_contact_uses_logged_friction_even_without_velocities():
    ball = part("Body", 1, shape=2, r_CM_x=.5, r_CM_y=.5,
                r_CM_z=.5, initial=dict(z=-.01, vx=1.))
    parts = [ball, part("Fixed", 0), part("ContactForce", 0, parent=1)]
    sample = MultibodySystem(parts, 0.).sample()
    for field in ("vx", "vy", "vz", "wx", "wy", "wz"):
        del sample["Body_" + field]
    del sample["ContactForce_fn"]
    point, force, _, torque = _vectors(parts, sample, sample)["Body"]
    fx = sample["ContactForce_fx"]
    assert fx < 0.
    assert_allclose(point, [[.5, .5, .005]] * 2)
    assert_allclose(force, [[fx, 0, 100]] * 2)
    assert_allclose(torque, [[0., -.495 * fx, 0.]] * 2, atol=1e-12)


def test_shared_frame_keeps_each_shape_load_separate():
    boxes = [part("Body", 1, name=name, initial=dict(z=-.01, wy=1.), r_CM_x=.5, r_CM_y=.5)
             for name in ("First", "Second")]
    result = _vectors(
        [*boxes, part("Fixed", 0), part("ContactForce", 1, mu=0.)])
    assert set(result) == {"First", "Second"}
    for point, force, _, torque in result.values():
        # Each shape bears 100 N at the left corners and 200 N on the right.
        assert_allclose(point, [[2 / 3, .5, .005]])
        assert_allclose(force, [[0., 0., 600.]])
        assert_allclose(torque, [[0., -100., 0.]], atol=1e-12)


@pytest.mark.parametrize("model", ["MagicFormulaTire3D", "FialaTire3D", "BrushTire3D"])
def test_tire_on_banked_road_uses_rolling_axes_and_translates_hub_moment(model):
    angle = .35
    c, s = cos(angle), sin(angle)
    rotation = dict(qw=cos(angle / 2), qx=sin(angle / 2))
    road = part("Body", 2, name="Road", lengthX=4.,
                lengthY=3., lengthZ=.2, initial=rotation)
    wheel = part("Body", 1, name="Wheel", initial=dict(
        x=2., y=c - .48 * s, z=s + .48 * c, vx=2., **rotation))
    parts = [wheel, part(model, 1, parent=2), road, part("Fixed", 2)]
    system = MultibodySystem(parts, 0.)
    poses = system.motions(system.state.y)
    f, m, _ = system.tires[0].load(
        poses, system.state.y[system.state.split:], system.state.y)
    result = _vectors(parts)
    point, force, _, torque = result["Wheel"]
    assert_allclose(point, [[0., 0., -.28]], atol=1e-12)
    assert_allclose(force[0], f)
    assert_allclose(torque[0], m, atol=1e-12)
    point, reaction, _, moment = result["Road"]
    assert_allclose(point, [[2., 1., .2]])
    assert_allclose(reaction, -force)
    assert_allclose(moment[0], -np.cross(poses[1].position, f) - m)


def test_tire_follows_mesh_tangent_with_offset_hub(tmp_path):
    parts = imported_road(
        tmp_path, "v 0 0 0\nv 4 1 0\nv 4 1 -3\nv 0 0 -3\nf 1 2 3\nf 1 3 4\n")
    wheel, tire = parts[:2]
    c, s = 4 / sqrt(17), 1 / sqrt(17)
    wheel["initial"].update(x=2., y=1., z=.5 + .28 / c + .1)
    # The hub is 10 cm below the wheel Body's reference frame.
    parts.append(part("FixedTranslation", 99,
                 parent=tire["pins"]["frame_b"], offset_z=-.1))
    tire["pins"]["frame_b"] = 99
    point, force, _, _ = _vectors(parts)["Body1"]
    assert_allclose(point, [[.28 * s, 0., -.28 * c - .1]], atol=1e-12)
    assert_allclose(force, [[-4000 * s, 0., 4000 * c]], atol=1e-12)
