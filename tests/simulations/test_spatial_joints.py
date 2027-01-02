"""Independent joint motions, frame transforms and constrained spatial mechanisms."""

from math import cos, pi, sin

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.i18n import use_language
from src.python_modelica.simulations.kinematics import joint_tree
from src.python_modelica.simulations.multibody import MultibodySystem
from src.python_modelica.simulations.simulator import AdaptiveIntegrator
from .test_multibody import part, run


def test_cylindrical_has_independent_axial_and_torsional_accelerations():
    model = MultibodySystem([part("Cylindrical", 1, offset_x=.5), part("Body", 1, m=2),
                             part("WorldForce", 1, fz=4, fy=8), part("WorldTorque", 1, tz=3)], 1)
    y = run(model)
    assert_allclose([y["Cylindrical_s"], y["Cylindrical_v"], y["Cylindrical_phi"], y["Cylindrical_w"]],
                    [.5, 1, 1.5, 3])
    assert_allclose([y["Body_x"], y["Body_y"], y["Body_z"],
                    y["Body_wz"]], [.5, 0, .5, 3])


def test_planar_joint_supports_normal_load_and_in_plane_motion():
    model = MultibodySystem([part("Planar", 1, offset_z=7, initial=dict(s1=1, v2=2, w=1)),
                             part("Body", 1), part("WorldForce", 1, fx=-2, fy=4, fz=15)], 9.80665)
    y = run(model)
    assert_allclose([y["Body_x"], y["Body_y"], y["Body_z"],
                    y["Body_wz"]], [0, 4, 7, 1], atol=1e-13)
    assert_allclose([y["Planar_v1"], y["Planar_v2"],
                    y["Planar_phi"]], [-2, 6, 1])


def test_universal_composes_two_revolute_axes_in_sequence():
    body = part("Body", 2, I_11=2, I_22=3, I_33=4, r_CM_z=.5)
    common = [body, part("WorldTorque", 2, tz=2)]
    joint = part("Universal", 2, initial=dict(phi1=.8, w1=.4, phi2=-.9, w2=.5))
    first = part("Revolute", 1, name="A", nx=1,
                 nz=0, initial=dict(phi=.8, w=.4))
    second = part("Revolute", 2, name="B", parent=1,
                  ny=1, nz=0, initial=dict(phi=-.9, w=.5))
    a = run(MultibodySystem([joint, *common], 9.81))
    b = run(MultibodySystem([first, second, *common], 9.81))
    for key in a:
        if key.startswith("Body_"):
            assert_allclose(a[key], b[key], atol=1e-12)
    assert_allclose([a["Universal_phi1"], a["Universal_phi2"]], [
                    b["A_phi"], b["B_phi"]])


def test_spherical_and_subsequent_slider_have_distinct_coordinate_and_velocity_indices():
    ball = part("Spherical", 1, initial=dict(qw=3, wx=2), offset_y=1)
    model = MultibodySystem([ball, part("Body", 1, name="Rotor"),
                             part("Prismatic", 2, parent=1,
                                  initial=dict(s=.5, v=1)),
                             part("Body", 2, name="Mass")], 0)
    y = run(model)
    assert_allclose([y["Spherical_qw"], y["Spherical_qx"], y["Spherical_wx"]],
                    [cos(1), sin(1), 2], atol=1e-9)
    assert_allclose([y["Mass_x"], y["Mass_y"], y["Mass_z"]], [1.5, 1, 0])
    assert_allclose([y["Prismatic_s"], y["Prismatic_v"]], [1.5, 1])


def test_fixed_translation_and_rotation_around_a_reversed_hinge():
    # World -> +90 deg about Z -> +2 local X -> reversed hinge -> body.
    parts = [part("FixedRotation", 1, angle=pi / 2), part("FixedTranslation", 2, parent=1, offset_x=2),
             part("Revolute", 2, parent=3), part("Body", 3), part("WorldTorque", 3, tz=2)]
    y = run(MultibodySystem(parts, 0))
    assert_allclose([y["Body_x"], y["Body_y"], y["Body_z"]],
                    [0, 2, 0], atol=1e-13)
    assert_allclose([y["Revolute_phi"], y["Revolute_w"],
                    y["Body_wz"]], [-1, -2, 2])


def test_batched_revolute_tree_matches_joint_traversal_on_reversed_and_branched_links():
    parts = [
        part("Fixed", 0), part("Body", 0, name="Base", initial=dict(x=2, qy=1)),
        part("Revolute", 1, name="Yaw", nx=1, ny=2, offset_x=.7),
        part("FixedRotation", 1, parent=2, angle=.8, ny=1, offset_x=.4),
        part("FixedTranslation", 2, parent=3, offset_z=-.2),
        part("Revolute", 3, parent=4, name="Roll", ny=2, nz=-1, offset_y=.5),
        part("Body", 4, name="Tip"),
        part("Revolute", 5, parent=1, name="Branch", offset_z=.9),
        part("Body", 5, name="Side"),
    ]
    _check_batched_poses(MultibodySystem(parts, 0))


def test_batched_mixed_forest_matches_reversed_sliders_and_hinges():
    parts = [
        part("Fixed", 10), part("Prismatic", 11, parent=10,
                                name="Track"), part("Body", 11, name="Car"),
        part("Body", 0, name="Base"),
        part("Prismatic", 1, name="Lift", ny=2, nz=-1, offset_x=.7),
        part("Revolute", 1, parent=2, name="Roll", ny=2, nz=-1, offset_y=.5),
        part("Prismatic", 2, parent=3, name="Slide",
             nx=-1, ny=3, offset_x=.4, offset_z=-.2),
        part("Body", 3, name="Tip"),
        part("Body", 20, name="Boat"),
        part("Revolute", 21, parent=20, name="Spin",
             offset_y=.5), part("Body", 21, name="Rotor"),
    ]
    system = MultibodySystem(parts, 0)
    assert len(system.state.bases) == 2
    assert {j.name for j in system.order if j.reverse} == {"Roll", "Slide"}
    _check_batched_poses(system)


def _check_batched_poses(system):
    batched = joint_tree(system.frames, system.roots,
                         system.order, system.state.bases, system.identity)
    assert batched is not None
    # Compare against Joint.follow even with Numba enabled.
    system._tree_motions = None
    stages = np.random.default_rng(42).normal(size=(len(system.state.y), 4))
    # Integrators can pass non-unit quaternions and strided columns.
    for stage in stages.T:
        poses = batched(stage)
        for node, expected in system.motions(stage).items():
            for key, values in vars(expected).items():
                assert_allclose(
                    getattr(poses[node], key), values, atol=1e-14, rtol=1e-14)


@pytest.mark.parametrize("kind", ["Cylindrical", "Universal", "Planar", "Spherical"])
def test_multi_axis_mechanisms_use_general_traversal(kind):
    system = MultibodySystem(
        [part("Fixed", 0), part(kind, 1), part("Body", 1)], 0)
    assert joint_tree(system.frames, system.roots, system.order,
                      system.state.bases, system.identity) is None


@pytest.mark.parametrize("kind,initial", [
    ("Spherical", dict(wz=1)), ("Universal", dict(w1=1)), ("Planar", dict(w=1)),
    ("Cylindrical", dict(w=1)),
])
def test_cut_joint_recovers_motion_in_a_loop(kind, initial):
    # The second parallel joint is the cut. Only one physical rotation is free.
    first = part("Revolute", 1, initial=dict(w=1))
    if kind == "Universal":
        first["parameters"].update(nx=1, nz=0)
    second = part(kind, 1)
    y = run(MultibodySystem(
        [part("Fixed", 0), first, second, part("Body", 1)], 0))
    for key, value in initial.items():
        assert_allclose(y[f"{kind}_{key}"], value)
    key = dict(Spherical="qz", Universal="phi1").get(kind, "phi")
    assert_allclose(y[f"{kind}_{key}"], sin(.5) if kind ==
                    "Spherical" else 1, atol=1e-12)


def test_spatial_redundant_hinges_constrain_a_spherical_joint():
    # A ball joint and an offset second ball joint constrain one body to
    # rotate about the line between their centers.
    parts = [part("Fixed", 1), part("FixedTranslation", 2, parent=1, offset_x=1),
             part("Spherical", 3, parent=1, name="BallA",
                  initial=dict(wx=1, wz=2)),
             part("Spherical", 2, parent=3, name="BallB", offset_x=1),
             part("Body", 3), part("WorldTorque", 3, tx=1, ty=5, tz=9)]
    model = MultibodySystem(parts, 0)
    assert_allclose(model.sample()["Body_wz"], 0, atol=1e-13)
    model.step(.2, AdaptiveIntegrator("RK45", .01, 1e-10, 1e-12), {})
    y = model.sample()
    assert_allclose([y["Body_wx"], y["Body_wy"], y["Body_wz"]], [
                    1.2, 0, 0], atol=1e-11)
    assert_allclose([y["BallA_qx"], y["BallB_qx"]], [
                    sin(.11), -sin(.11)], atol=1e-10)


def test_mismatched_anchor_rejects_even_a_redundant_position_constraint():
    with use_language("en"), pytest.raises(ValueError, match="BadAnchor"):
        MultibodySystem([part("Fixed", 1), part("Revolute", 2, parent=1),
                         part("Body", 2), part("Revolute", 1, parent=2, name="BadAnchor", offset_z=1)], 0)


def test_shared_parent_frame_between_two_children_falls_freely():
    shift = part("FixedTranslation", 1, parent=3, offset_x=1)
    hinge = part("Revolute", 2, parent=3)
    a, b = part("Body", 1, name="A"), part("Body", 2, name="B")
    model = MultibodySystem([shift, hinge, a, b], 9.81)
    y = run(model, 10)
    assert_allclose([y["A_z"], y["B_z"]], -.04905)
    assert_allclose([y["A_x"], y["B_x"]], [0, -1])


def test_load_on_reversed_translation_has_lever_arm():
    shift = part("FixedTranslation", 1, parent=2, offset_x=1)
    model = MultibodySystem(
        [shift, part("Body", 1), part("WorldForce", 2, fy=3)], 0)
    model.step(.1, "euler", {})
    assert_allclose([model.sample()["Body_vy"],
                    model.sample()["Body_wz"]], [.3, -.3])


def test_cut_angle_counts_turns_even_when_outputs_are_not_sampled():
    pivot = part("Revolute", 1, name="A", initial=dict(w=8))
    parallel = part("Revolute", 1, name="B")
    y = run(MultibodySystem(
        [part("Fixed", 0), pivot, parallel, part("Body", 1)], 0))
    assert_allclose([y["A_phi"], y["B_phi"]], 8)
