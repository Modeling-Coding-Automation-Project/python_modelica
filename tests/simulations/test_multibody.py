"""Analytical motion and conservation laws for three-dimensional frame trees."""

import math

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.blocks.electrical import COMPONENTS
from src.python_modelica.i18n import use_language
from src.python_modelica.simulations.multibody import MultibodySystem


def part(kind, node, *, parent=0, name=None, initial=None, **params):
    component = COMPONENTS[kind]
    parameters = {entry["name"]: entry["default"]
                  for entry in component["parameters"]}
    if kind == "Body":
        parameters.update(r_CM_x=0, r_CM_y=0, r_CM_z=0, I_11=1, I_22=1, I_33=1)
    pins = {pin: node if kind == "Body" or pin ==
            "frame_b" else parent for pin in component["pins"]}
    return dict(type=kind, name=name or kind, pins=pins, parameters=parameters | params,
                initial=component["initial"] | (initial or {}))


def run(model, steps=100, h=0.01, inputs=None):
    for _ in range(steps):
        model.step(h, "rk4", inputs or {})
    return model.sample()


@pytest.mark.parametrize("method", ["rk4", "euler"])
def test_free_fall_and_quaternion_normalization(method):
    body = part("Body", 1, initial=dict(
        x=1, z=7, vx=-1, qw=2, qz=2), r_CM_x=1, r_CM_z=-2)
    model = MultibodySystem([body], 9.80665)
    assert_allclose(model.sample()["Body_qw"], math.sqrt(0.5))
    model.step(0.5, method, {})
    y = model.sample()
    assert_allclose(y["Body_x"], 0.5)
    assert_allclose(y["Body_vz"], -9.80665 * 0.5)
    assert_allclose(y["Body_z"], 7 - (9.80665 *
                    0.125 if method == "rk4" else 0))
    assert_allclose([y["Body_w" + k] for k in "xyz"], 0, atol=1e-14)


def test_force_acts_at_frame_origin_and_torque_is_world_resolved():
    # Initially the local offset +X points along world +Y. A force at the
    # origin has moment (-Y) × X = +Z about the center of mass.
    body = part("Body", 1, m=2, r_CM_x=1, I_33=2, initial=dict(qw=1, qz=1))
    force = part("WorldForce", 1, fx=4)
    torque = part("WorldTorque", 1, tz=2)
    model = MultibodySystem([force, body, torque], 0)
    model.step(0.1, "euler", {})
    y = model.sample()
    assert_allclose(y["Body_wz"], 0.3)
    assert_allclose(y["Body_vx"], 0.5)  # v_CM = v_origin + omega × r_CM


def test_fixed_without_a_shared_body_anchors_the_world_origin():
    anchor = part("Fixed", 1)
    shift = part("FixedTranslation", 2, parent=1, offset_x=2, offset_z=3)
    body = part("Body", 2, initial=dict(y=1, qz=1))
    y = MultibodySystem([body, shift, anchor], 9.80665).sample()
    assert_allclose([y["Body_" + k] for k in ("x", "y", "z", "qw", "qx", "qy", "qz")],
                    [2, 0, 3, 1, 0, 0, 0])


def test_fixed_base_supports_moving_children_with_relative_offsets():
    anchor = part("Fixed", 1)
    # The base rotates local +X into world +Y and local +Y into world -X.
    base = part("Body", 1, name="Base", initial=dict(
        x=2, y=-3, z=5, qz=1, vz=10, wx=2))
    slider = part("Prismatic", 2, parent=1, offset_y=0.5)
    drive = part("WorldForce", 2, fy=4)
    pivot = part("Revolute", 3, parent=1, offset_z=1, initial=dict(w=0.5))
    parts = [base, slider, part("Body", 2, name="Cart", m=2), drive,
             pivot, part("Body", 3, name="Rotor"), anchor]
    y = run(MultibodySystem(parts, 9.80665))
    assert_allclose([y["Base_x"], y["Base_y"], y["Base_z"]], [2, -3, 5])
    assert_allclose([y["Cart_x"], y["Cart_y"], y["Cart_z"]], [1.5, -2, 5])
    assert_allclose([y["Rotor_x"], y["Rotor_y"], y["Rotor_z"]], [2, -3, 6])
    assert_allclose([y["Revolute_phi"], y["Rotor_wz"]], [0.5, 0.5])


def test_fixed_shared_frame_uses_first_body_pose():
    first = part("Body", 1, name="First", initial=dict(x=3, qw=0, qx=2, vx=1))
    second = part("Body", 1, name="Second", initial=dict(z=8, wz=1))
    y = MultibodySystem([first, part("Fixed", 1), second], 9.80665).sample()
    for name in ("First", "Second"):
        assert_allclose([y[name + "_" + k] for k in ("x", "z", "qw", "qx", "vx", "wz")],
                        [3, 0, 0, 1, 0, 0])


def test_only_world_fixed_bodies_are_omitted_from_inertia_assembly():
    # Traverse the first translation backwards. The second follows a moving slider.
    parts = [
        part("Fixed", 1), part("Body", 1, name="Base"),
        part("FixedTranslation", 1, parent=2, name="Offset", offset_x=2),
        part("FixedRotation", 3, parent=2, angle=math.pi / 2),
        part("Body", 3, name="Mount"),
        part("Prismatic", 4, parent=3),
        part("FixedTranslation", 5, parent=4, name="Bracket", offset_x=1),
        part("Body", 5, name="Payload", m=2), part("WorldForce", 5, fy=4),
    ]
    model = MultibodySystem(parts, 0)
    assert set(model.inertias) == {5}
    model.step(1, "rk4", {})
    y = model.sample()
    assert_allclose([y["Base_x"], y["Mount_x"], y["Mount_y"]], [0, -2, 0])
    assert_allclose([y["Payload_y"], y["Payload_vy"]], [2, 2])


def test_momentum_of_a_tumbling_free_body_with_full_inertia():
    body = part("Body", 1, I_11=2, I_22=3, I_33=4, I_21=0.2, I_31=-0.3, I_32=0.1,
                initial=dict(wx=1, wy=-2, wz=0.5))
    y = run(MultibodySystem([body], 0), steps=200, h=0.005)
    q = np.array([y["Body_q" + k] for k in "wxyz"])
    assert_allclose(q @ q, 1, atol=1e-14)
    # Construct the rotation independently using quaternion vector products.
    cross = np.cross(q[1:], np.eye(3))
    rotation = (np.eye(3) + 2 * (q[0] * cross + np.cross(q[1:], cross))).T
    inertia = np.array([[2, 0.2, -0.3], [0.2, 3, 0.1], [-0.3, 0.1, 4]])
    omega = np.array([y["Body_w" + k] for k in "xyz"])
    assert_allclose(rotation @ inertia @ rotation.T @ omega,
                    inertia @ [1, -2, 0.5], atol=1e-9)


def test_anchored_slider_projects_loads_onto_unit_axis_and_uses_live_inputs():
    slider = part("Prismatic", 1, nx=0, nz=3, offset_x=2,
                  offset_z=1, initial=dict(s=3, v=1))
    body = part("Body", 1, m=2, initial=dict(x=42, vz=12))
    force = part("WorldForce", 1, name="Drive.Load", fx=100, fz=20)
    model = MultibodySystem([slider, body, force], 4)
    y = run(model, inputs={"Drive.Load_fz": 12})
    assert_allclose([y["Prismatic_s"], y["Prismatic_v"]], [5, 3])
    assert_allclose([y["Body_x"], y["Body_z"], y["Body_vz"]], [2, 6, 3])
    y = run(model)
    assert_allclose([y["Prismatic_s"], y["Prismatic_v"]], [11, 9])


def test_pendulum_inertia_at_pivot_and_energy():
    pivot = part("Revolute", 1, ny=2, nz=0, offset_z=3)
    body = part("Body", 1, m=2, r_CM_x=1, I_22=1)
    model = MultibodySystem([body, pivot], 9)
    model.step(0.01, "euler", {})
    assert_allclose(model.sample()["Revolute_w"], 0.01 * 18 / 3)
    y = run(MultibodySystem([body, pivot], 9), steps=200, h=0.005)
    angle, speed = y["Revolute_phi"], y["Revolute_w"]
    assert_allclose(1.5 * speed**2, 18 * math.sin(angle), atol=1e-8)
    assert_allclose([y["Body_z"], y["Body_wy"], y["Body_qy"]],
                    [3, speed, math.sin(angle / 2)])


def test_free_parent_and_child_share_transverse_acceleration():
    base = part("Body", 1, name="Base", m=3)
    slider = part("Prismatic", 2, parent=1)
    body = part("Body", 2)
    force = part("WorldForce", 2, fy=8)
    y = run(MultibodySystem([body, force, slider, base], 0))
    assert_allclose([y["Base_y"], y["Body_y"], y["Body_vy"]], [1, 1, 2])
    assert_allclose(y["Prismatic_s"], 0)


def test_rotating_slider_conserves_axial_momentum_and_energy():
    rotor = part("Body", 1, name="Rotor")
    joint = part("Revolute", 1, initial=dict(w=2))
    slider = part("Prismatic", 2, parent=1, offset_x=0.5, initial=dict(s=0.5))
    body = part("Body", 2)
    y = run(MultibodySystem(
        [body, slider, rotor, joint], 0), steps=200, h=0.005)
    radius, speed, spin = y["Prismatic_s"] + \
        0.5, y["Prismatic_v"], y["Revolute_w"]
    assert radius > 1
    assert_allclose([y["Body_wz"], y["Rotor_wz"]], spin)
    assert_allclose(math.hypot(y["Body_x"], y["Body_y"]), radius)
    inertia = 2 + radius**2
    assert_allclose(inertia * spin, 6, atol=1e-9)
    assert_allclose(inertia * spin**2 + speed**2, 12, atol=1e-9)


def test_nested_revolute_axes_compose_in_parent_frame():
    yaw = part("Revolute", 1, name="Yaw", initial=dict(phi=math.pi / 2))
    roll = part("Revolute", 2, name="Roll", parent=1, nx=1, nz=0, offset_x=2)
    # The second hinge's +X axis and offset point along world +Y after the yaw.
    torque = part("WorldTorque", 2, ty=1)
    body = part("Body", 2)
    y = run(MultibodySystem([body, yaw, roll, torque], 0))
    assert_allclose([y["Body_x"], y["Body_y"], y["Roll_phi"],
                    y["Body_wy"]], [0, 2, 0.5, 1], atol=1e-12)
    c, s = math.cos(0.25), math.sin(0.25)
    assert_allclose([y["Body_q" + axis] for axis in "wxyz"],
                    np.array([c, s, s, c]) / math.sqrt(2))


@pytest.mark.parametrize("parts,reason", [
    ([part("WorldForce", 1)], "Connect"),
    ([part("Revolute", 1)], "Connect"),
    ([part("Revolute", 1), part("Prismatic", 1)], "single parent"),
    ([part("Fixed", 1), part("Fixed", 1, name="Fixed2")], "single parent"),
    ([part("Revolute", 1), part("Fixed", 1)], "single parent"),
    ([part("Fixed", 1), part("Prismatic", 1)], "single parent"),
    ([part("Revolute", 1, parent=2), part("Prismatic", 2, parent=1)], "closed loop"),
    ([part("Prismatic", 1), part("Prismatic", 2, parent=1), part("Body", 2)], "inertia"),
])
def test_invalid_or_underdetermined_mechanisms(parts, reason):
    with use_language("en"), pytest.raises(ValueError, match=reason):
        MultibodySystem(parts, 0).step(0.1, "rk4", {})
