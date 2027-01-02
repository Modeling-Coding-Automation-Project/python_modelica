"""Forces, moments and stage timing of contact between spatial frames."""

import math

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.blocks.physical import physical_parts
from src.python_modelica.simulations import runner
from src.python_modelica.simulations.multibody import MultibodySystem
from src.python_modelica.simulations.settings import SimulationSettings
from src.python_modelica.simulations.simulator import AdaptiveIntegrator
from tests.support.circuits import circuit
from tests.support.models import load_model, solve


def pair(shape=2, other="Fixed1"):
    pin = "frame_a" if other == "Body2" else "frame_b"
    data = circuit("Body1", other, "ContactForce1", wires=[
        ("Body1.frame_a", "ContactForce1.frame_a"),
        (other + "." + pin, "ContactForce1.frame_b"),
    ])
    data["blocks"][0]["parameters"]["shape"] = shape
    return data


def mechanism(data, gravity=0.):
    parts, _ = physical_parts(data)
    return MultibodySystem(parts, gravity)


@pytest.mark.parametrize("height, speed, expected", [
    (.01, -1, 0), (0, -1, 0), (-.01, -1, 200), (-.01, 1, 100),
])
def test_sphere_plane_only_damps_compression(height, speed, expected):
    diagram = pair()
    diagram["blocks"][0]["initial"] = dict(z=height, vz=speed)
    y = mechanism(diagram).sample()
    assert_allclose(y["ContactForce1_gap"], height)
    assert_allclose(y["ContactForce1_fn"], expected)
    assert y["ContactForce1_ft"] == 0


def test_box_on_four_points_balances_gravity_without_spurious_rotation():
    diagram = pair(shape=0)
    diagram["blocks"][0]["initial"] = dict(z=-9.80665 / (4 * 1e4))
    model = mechanism(diagram, gravity=9.80665)
    for _ in range(10):
        model.step(.001, "rk4", {})
    y = model.sample()
    assert_allclose(y["ContactForce1_fn"], 9.80665)
    assert_allclose([y["Body1_" + k]
                    for k in ("vz", "wx", "wy", "wz")], 0, atol=1e-12)


@pytest.mark.parametrize("offset", [-1e-5, 0., 1e-5])
def test_box_balanced_on_an_edge_tips_toward_a_small_lean(offset):
    diagram = pair(shape=0)
    box, _, contact = diagram["blocks"]
    box["parameters"].update(lengthX=.5, lengthY=.5, lengthZ=.5,
                             r_CM_x=.25, r_CM_y=.25, r_CM_z=.25)
    contact["parameters"].update(k=1e4, c=60, mu=.4)
    # The two ends of the local X edge each support half the weight.
    # At 45 degrees the center of mass is directly above that edge.
    g = 9.80665
    angle = math.pi / 4 + offset
    box["initial"] = dict(
        z=-g / (2 * 1e4), qw=math.cos(angle / 2), qx=math.sin(angle / 2))
    model = mechanism(diagram, gravity=g)
    assert_allclose(model.sample()["ContactForce1_fn"], g)
    for _ in range(100):
        model.step(.001, "rk4", {})
    y = model.sample()
    lean = 2 * math.atan2(y["Body1_qx"], y["Body1_qw"]) - math.pi / 4
    if offset:
        assert lean / offset > 1
        assert y["Body1_wx"] * offset > 0
    else:
        assert_allclose([lean, y["Body1_wx"]], 0, atol=1e-12)


@pytest.mark.parametrize("reverse", [False, True])
def test_finite_floor_uses_body_surface_in_either_order(reverse):
    diagram = circuit("Body1", "Body2", "ContactForce1", "Fixed1", wires=[
        ("Body1.frame_a", "Fixed1.frame_b"),
        ("Body1.frame_a", "ContactForce1.frame_b" if reverse else "ContactForce1.frame_a"),
        ("Body2.frame_a", "ContactForce1.frame_a" if reverse else "ContactForce1.frame_b"),
    ])
    floor, box = diagram["blocks"][:2]
    floor["parameters"].update(lengthX=10, lengthY=10, lengthZ=.01)
    floor["initial"] = dict(x=-5, y=-5)
    box["initial"] = dict(z=3)
    y = mechanism(diagram).sample()
    assert_allclose(y["ContactForce1_gap"], 2.99)
    assert y["ContactForce1_fn"] == 0
    box["initial"] = dict(z=.009)
    y = mechanism(diagram).sample()
    assert_allclose(y["ContactForce1_gap"], -.001)
    assert_allclose(y["ContactForce1_fn"], 40)
    # Past the edge, a finite floor has neither force nor infinite extent.
    box["initial"].update(x=5.5)
    y = mechanism(diagram).sample()
    assert_allclose(y["ContactForce1_gap"], .5)
    assert y["ContactForce1_fn"] == 0


def test_tilted_box_is_supported_only_by_the_two_lowest_corners():
    diagram = pair(shape=0)
    box = diagram["blocks"][0]
    angle = math.pi / 6
    box["initial"] = dict(z=-.01, qw=math.cos(angle / 2),
                          qx=math.sin(angle / 2))
    model = mechanism(diagram)
    assert_allclose(model.sample()["ContactForce1_gap"], -.01)
    assert_allclose(model.sample()["ContactForce1_fn"], 2 * 100)
    model.step(.001, "euler", {})
    assert model.sample()["Body1_wx"] < 0


def test_sliding_friction_uses_spin_and_applies_torque_at_the_common_point():
    diagram = pair()
    body, _, contact = diagram["blocks"]
    body["parameters"].update(I_22=1)
    # Velocity of the center is (1,0,0) after adding omega x r_CM.
    body["initial"] = dict(z=-.01, vz=1, wy=2)
    contact["parameters"].update(mu=.3)
    model = mechanism(diagram)
    # Surfaces overlap by 1 cm. Contact at the midpoint has lever arm 0.495 m.
    slip = 1 - 2 * .495
    friction = .3 * 100 * slip / math.hypot(slip, .01)
    assert_allclose(model.sample()["ContactForce1_ft"], friction)
    model.step(.001, "rk4", {})
    y = model.sample()
    assert center_state(y, "Body1_")[1][0] < 1
    assert y["Body1_wy"] > 2
    model = mechanism(diagram)
    model.step(.001, "euler", {})
    y = model.sample()
    assert_allclose(y["Body1_wy"], 2 + .001 * .495 * friction)


def test_box_normal_rotates_with_second_body_and_uses_its_velocity():
    diagram = pair(other="Body2")
    sphere, plane, _ = diagram["blocks"]
    sphere["initial"] = dict(x=-.01)
    # unit-normalized (1,0,1,0) turns +Z into +X
    plane["initial"] = dict(x=-1, z=1, qy=1, vx=.25)
    y = mechanism(diagram).sample()
    assert_allclose(y["ContactForce1_gap"], -.01)
    assert_allclose(y["ContactForce1_fn"], 100 + .25 * 100)


def center_state(y, prefix, half=.5):
    from scipy.spatial.transform import Rotation

    q = [y[prefix + "q" + key] for key in "xyzw"]
    offset = Rotation.from_quat(q).apply([half] * 3)
    x, v, w = (np.array([y[prefix + key + axis]
               for axis in "xyz"]) for key in ("", "v", "w"))
    return x + offset, v + np.cross(w, offset)


@pytest.mark.parametrize("mu", [0., .3])
def test_tilted_drop_transfers_contact_impulse_to_the_center_of_mass(mu):
    diagram = circuit("Body1", "Body2", "ContactForce1", "Fixed1", wires=[
        ("Body1.frame_a", "Fixed1.frame_b"),
        ("Body2.frame_a", "ContactForce1.frame_a"),
        ("Body1.frame_a", "ContactForce1.frame_b"),
    ])
    floor, box, contact, _ = diagram["blocks"]
    floor["parameters"].update(lengthX=10, lengthY=10, lengthZ=.01)
    floor["initial"] = dict(x=-5, y=-5)
    contact["parameters"].update(c=40, mu=mu)
    box["parameters"].update(lengthX=.5, lengthY=.5,
                             lengthZ=.5, r_CM_x=.25, r_CM_y=.25, r_CM_z=.25)
    # Start 0.75 s into a 3 m drop, shortly before the first corner hits.
    g = 9.80665
    box["initial"] = dict(qw=.9, qx=.1, qy=.1, z=3 -
                          g * .75**2 / 2, vz=-g * .75)
    model = mechanism(diagram, g)
    x0, v0 = center_state(model.sample(), "Body2_", .25)
    dt = .0001
    forces = []
    for _ in range(800):
        model.step(dt, "rk4", {})
        y = model.sample()
        forces.append([y["ContactForce1_f" + axis] for axis in "xyz"])
    x, v = center_state(y, "Body2_", .25)
    forces = np.array(forces)
    assert v[2] > 0 and abs(y["Body2_wx"]) > 1
    # Over the impact, the impulse of the recorded world force plus
    # gravity equals the change in momentum of the 1 kg body.
    assert_allclose(v - v0, dt * forces.sum(axis=0) -
                    [0, 0, g * len(forces) * dt], atol=.025)
    if mu:
        assert (x - x0)[0] < -.05 and (x - x0)[1] > .05
        assert forces[:, 0].min() < -50 and forces[:, 1].max() > 50
        assert np.all(np.linalg.norm(
            forces[:, :2], axis=1) <= mu * forces[:, 2] + 1e-10)
    else:
        assert_allclose(x[:2], x0[:2], atol=1e-8)
        assert_allclose(forces[:, :2], 0)


def test_impulse_between_independent_bodies_preserves_linear_and_angular_momentum():
    diagram = pair(other="Body2")
    a, b, contact = diagram["blocks"]
    a["initial"] = dict(x=-.99, y=-.5, z=-.5, vy=1)
    b["initial"] = dict(x=-.01, y=-.5, z=-.5)
    for body in (a, b):
        body["parameters"].update(shape=2, I_33=1)
    contact["parameters"].update(mu=.25)
    model = mechanism(diagram)
    for _ in range(4):
        model.step(.00025, "rk4", {})
    y = model.sample()
    xa, va = center_state(y, "Body1_")
    xb, vb = center_state(y, "Body2_")
    assert va[0] < 0 and vb[1] > 0
    assert_allclose(va + vb, [0, 1, 0], atol=1e-11)
    moment = (np.cross(xa, va) + np.cross(xb, vb)
              )[2] + y["Body1_wz"] + y["Body2_wz"]
    assert_allclose(moment, -.49, atol=1e-9)


def test_fast_spheres_do_not_pass_through_one_another_between_samples():
    diagram = pair(other="Body2")
    a, b, contact = diagram["blocks"]
    a["initial"] = dict(x=-1, vx=20)
    b["initial"] = dict(x=1, vx=-20)
    for body in (a, b):
        body["parameters"].update(shape=2, lengthX=.02, lengthY=.02, lengthZ=.02,
                                  r_CM_x=.01, r_CM_y=.01, r_CM_z=.01)
    contact["parameters"].update(k=1e8, c=0)
    model = mechanism(diagram)
    model.step(.1, AdaptiveIntegrator("RK45", .1, 1e-9, 1e-12), {})
    y = model.sample()
    assert_allclose([y["Body1_vx"], y["Body2_vx"]], [-20, 20], atol=1e-4)
    assert y["Body1_x"] < y["Body2_x"]


def test_stiff_sphere_rebound_in_generated_and_direct_rk45(tmp_path):
    diagram = pair()
    # Total mechanical energy corresponds to a 100 mm drop. First contact
    # occurs between output samples, with less than 1 ms in compression.
    diagram["blocks"][0]["initial"] = dict(
        z=.0005, vz=-math.sqrt(2 * 9.80665 * .0995))
    diagram["blocks"][2]["parameters"].update(k=1e7, c=1e3)
    diagram["settings"].update(time_step=.00075, end_time=.003, solver="rk45",
                               max_step=.001, rtol=1e-9, atol=1e-12)
    model = load_model(tmp_path, diagram)
    direct = solve(model, SimulationSettings(**diagram["settings"]))
    generated = runner.run(tmp_path / "project")
    for result in (direct, generated):
        y = result.variables
        assert_allclose(result.time, np.linspace(0, .003, 5))
        assert_allclose(y["ContactForce1_gap"], y["Body1_z"], atol=1e-12)
        assert y["ContactForce1_fn"][1] > 0
        assert y["ContactForce1_fn"][-1] == 0
        assert_allclose(y["ContactForce1_ft"], 0)
        # At maximum compression d, energy conservation during rebound
        # gives an apex of k*d**2/(2*m*g) - d for the 1 kg sphere.
        apex = y["Body1_z"][-1] + y["Body1_vz"][-1]**2 / (2 * 9.80665)
        assert_allclose(apex, .06353299, atol=1e-6)


def test_coincident_sphere_centers_have_no_contact_direction():
    diagram = pair(other="Body2")
    diagram["blocks"][1]["parameters"].update(shape=2)
    with pytest.raises(ValueError, match="ContactForce1"):
        mechanism(diagram).sample()


@pytest.mark.parametrize("missing", [True, False])
def test_contact_requires_two_distinct_frames(missing):
    diagram = pair()
    if missing:
        diagram["connections"].pop()
    else:
        diagram["connections"][1]["from"] = dict(block="Body1", pin="frame_a")
    with pytest.raises(ValueError, match="ContactForce1"):
        mechanism(diagram)


@pytest.mark.parametrize("first, second", [(0, 0), (0, 1), (0, 2), (1, 1), (1, 2), (2, 2)])
def test_all_body_pairs_use_their_dimensions_and_are_interchangeable(first, second):
    diagram = pair(first, "Body2")
    a, b, contact = diagram["blocks"]
    # Different Y and Z dimensions, aligned geometric centers. Changing
    # the center of mass separately must not move the contact surface.
    a["parameters"].update(lengthX=1.5, lengthY=.8, lengthZ=.6, r_CM_x=.2)
    b["parameters"].update(shape=second, lengthX=1.2)
    b["initial"] = dict(x=1.499, y=-.1, z=-.2)
    contact["parameters"].update(k=2000)
    direct = mechanism(diagram)
    y = direct.sample()
    assert_allclose(y["ContactForce1_gap"], -.001, atol=1e-8)
    assert y["ContactForce1_fn"] > 0
    for wire in diagram["connections"]:
        wire["to"]["pin"] = "frame_b" if wire["to"]["pin"] == "frame_a" else "frame_a"
    reversed_model = mechanism(diagram)
    direct.step(.0001, "euler", {})
    reversed_model.step(.0001, "euler", {})
    forward, backward = direct.sample(), reversed_model.sample()
    for key in ("ContactForce1_fx", "ContactForce1_fy", "ContactForce1_fz"):
        assert backward.pop(key) == pytest.approx(-forward.pop(key))
    assert backward == pytest.approx(forward)
    b["initial"]["x"] = 1.52
    separated = mechanism(diagram).sample()
    assert_allclose(separated["ContactForce1_gap"], .02, atol=1e-8)
    assert separated["ContactForce1_fn"] == 0


@pytest.mark.parametrize("shape", [1, 2])
def test_curved_surfaces_do_not_touch_at_bounding_box_corners(shape):
    diagram = pair(shape, "Body2")
    a, b, _ = diagram["blocks"]
    b["parameters"].update(shape=shape)
    b["initial"] = dict(x=.8, y=.8)
    y = mechanism(diagram).sample()
    assert_allclose(y["ContactForce1_gap"], math.hypot(.8, .8) - 1, atol=1e-8)
    assert y["ContactForce1_fn"] == 0


@pytest.mark.parametrize("shape, radius", [
    (0, 1.5 / math.sqrt(2)), (1, 1.5 / math.sqrt(2)), (2, math.sqrt(.625)),
])
def test_tilted_unequal_dimensions_are_projected_onto_plane(shape, radius):
    diagram = pair(shape)
    body = diagram["blocks"][0]
    body["parameters"].update(lengthX=2)
    # After +45 degrees about Y the center is at z = 1.2.
    body["initial"] = dict(z=1.2 + .5 / math.sqrt(2),
                           qw=math.cos(math.pi / 8), qy=math.sin(math.pi / 8))
    y = mechanism(diagram).sample()
    assert_allclose(y["ContactForce1_gap"], 1.2 - radius)


def test_rigid_transforms_move_the_plane_but_keep_a_body_at_its_own_frame():
    diagram = circuit("Fixed1", "FixedTranslation1", "FixedRotation1", "ContactForce1",
                      "FixedTranslation2", "Body1", wires=[
                          ("Fixed1.frame_b", "FixedTranslation1.frame_a"),
                          ("FixedTranslation1.frame_b", "FixedRotation1.frame_a"),
                          ("FixedRotation1.frame_b", "ContactForce1.frame_a"),
                          ("Body1.frame_a", "FixedTranslation2.frame_a"),
                          ("FixedTranslation2.frame_b", "ContactForce1.frame_b"),
                      ])
    _, shift, turn, _, attachment, body = diagram["blocks"]
    shift["parameters"].update(offset_x=2)
    turn["parameters"].update(ny=1, nz=0, angle=math.pi / 2)
    attachment["parameters"].update(offset_x=4)
    body["parameters"].update(shape=2)
    body["initial"] = dict(x=1.99)
    y = mechanism(diagram).sample()
    assert_allclose(y["ContactForce1_gap"], -.01)
    assert_allclose(y["ContactForce1_fn"], 100)


def test_contact_cannot_join_two_fixed_planes():
    diagram = circuit("Fixed1", "Fixed2", "ContactForce1", wires=[
        ("Fixed1.frame_b", "ContactForce1.frame_a"),
        ("Fixed2.frame_b", "ContactForce1.frame_b"),
    ])
    with pytest.raises(ValueError, match="ContactForce1"):
        mechanism(diagram)


def test_perpendicular_cylinders_meet_on_their_curved_sides():
    diagram = pair(1, "Body2")
    second = diagram["blocks"][1]
    second["parameters"]["shape"] = 1
    # The two axes point along Z and -Y with 0.99 m between them along X.
    second["initial"] = dict(x=.99, y=1, qx=1)
    model = mechanism(diagram)
    assert_allclose(model.sample()["ContactForce1_gap"], -.01, atol=1e-9)
    model.step(.001, "euler", {})
    y = model.sample()
    assert_allclose([y["Body1_vx"], y["Body2_vx"]], [-.1, .1], atol=1e-8)
    assert_allclose([y["Body1_wy"], y["Body2_wy"]], 0, atol=1e-8)


def test_sphere_contacts_the_rim_of_a_cylinder():
    diagram = pair(1, "Body2")
    second = diagram["blocks"][1]
    second["parameters"]["shape"] = 2
    # The center is 0.27 m beyond the radius and 0.36 m beyond the cap.
    second["initial"] = dict(x=.77, z=.86)
    y = mechanism(diagram).sample()
    assert_allclose(y["ContactForce1_gap"], math.hypot(.27, .36) - .5)
    assert_allclose(y["ContactForce1_fn"], 500)


def test_divergence_includes_the_initial_penetration_and_force():
    diagram = pair(0)
    body, _, contact = diagram["blocks"]
    body["initial"] = dict(z=-.01, qx=.1)
    # Two corners loaded, with deliberately excessive stiffness.
    contact["parameters"]["k"] = 1e200
    model = mechanism(diagram)
    with pytest.raises(FloatingPointError, match=r"ContactForce1.*-0.01 m.*2e\+198 N"):
        model.step(.001, "rk4", {})


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("angle,x,z", [
    (0., 0., .09),                  # both end faces parallel, four supports
    (math.pi / 2, 0., .09),        # cylinder on two rim points
    (math.pi / 2 + .15, 0., .06),  # unequal loads at the two ends
    (.04, 0., .8),                 # separated
    (0., 2.8, .09),                # overhanging a finite floor
])
@pytest.mark.parametrize("options", [{}, {"v_static": .01, "mu_static": 0., "mu_stribeck": .1, "viscous": .2}])
def test_roller_face_matches_generic_contact(monkeypatch, reverse, angle, x, z, options):
    from src.python_modelica.simulations import contact

    diagram = pair(1, "Body2")
    roller, floor, block = diagram["blocks"]
    roller["parameters"].update(lengthX=.8, lengthY=.6, lengthZ=.4)
    roller["initial"] = dict(x=x, y=.2, z=z, qw=math.cos(angle / 2), qx=math.sin(angle / 2),
                             wx=2, wy=.7, vz=-.1)
    floor["parameters"].update(lengthX=6, lengthY=6, lengthZ=.1)
    floor["initial"] = dict(x=-3, y=-3, vx=.2, wz=-.1)
    block["parameters"].update(
        k=12000, c=300, mu=.4, v_small=1 if reverse else .01, **options)
    if reverse:
        for wire in diagram["connections"]:
            wire["to"]["pin"] = "frame_b" if wire["to"]["pin"] == "frame_a" else "frame_a"
    system = mechanism(diagram)
    poses = system.motions(system.state.y)
    u = system.state.y[system.state.split:]
    args = system.contacts, poses, u

    def evaluate(enabled):
        monkeypatch.setattr(contact, "NUMBA_ENABLED", enabled)
        rhs = np.zeros_like(u)
        output = {}
        contact.evaluate_contacts(*args, rhs)
        contact.evaluate_contacts(*args, None, output)
        return rhs, output

    expected_rhs, expected = evaluate(False)
    actual_rhs, actual = evaluate(True)
    assert_allclose(actual_rhs, expected_rhs, atol=1e-10, rtol=1e-12)
    assert actual.keys() == expected.keys()
    for key in actual:
        assert_allclose(actual[key], expected[key], atol=1e-10, rtol=1e-12)
