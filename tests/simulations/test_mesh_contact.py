"""Convex contact proxies for imported rigid bodies in file coordinates."""

from itertools import product
from types import SimpleNamespace

import numpy as np
from numpy.testing import assert_allclose
import pytest
from scipy.spatial.transform import Rotation

from src.python_modelica.blocks.physical import physical_parts
from src.python_modelica.simulations.contact_geometry import Shape, contact_points, mesh_support_points
from src.python_modelica.simulations.multibody import MultibodySystem
from tests.support.circuits import circuit


def pose(origin, rotation=Rotation.identity()):
    return SimpleNamespace(position=rotation.apply(origin), quaternion=np.roll(rotation.as_quat(), 1))


def landing_gear():
    # Many vertices around the chassis and only four points on the ground.
    angle = np.linspace(0., 2 * np.pi, 360, endpoint=False)
    rim = np.column_stack(
        (.1 * np.cos(angle), .1 * np.sin(angle), np.full_like(angle, .06)))
    feet = list(product([-.04, .04], [-.05, .05], [0.]))
    return np.vstack((rim, feet))


@pytest.mark.parametrize("floor", ["box", "plane"])
def test_import_preserves_feet_and_file_origin_on_rotated_floor(floor):
    rotation = Rotation.from_rotvec([.24, -.7, .31])
    offset = np.array([.6, -.4, 1.])
    points = mesh_support_points(landing_gear() + offset)
    assert len(points) <= 128
    body = Shape.imported(1, "Aircraft", points)
    half = np.array([.5, .5, .02]) if floor == "box" else np.zeros(3)
    ground = Shape(2, "Floor", floor, half)
    aircraft = pose([0, 0, -.0001] - offset, rotation)
    base = pose([-half[0], -half[1], -2 * half[2]], rotation)
    patch = list(contact_points(body, aircraft, ground, base, "Pair"))
    assert len(patch) == 4
    locations, normals, gaps = map(np.asarray, zip(*patch))
    assert_allclose(gaps, -.0001)
    assert_allclose(rotation.inv().apply(normals), [[0, 0, 1]] * 4, atol=1e-12)
    assert_allclose(np.abs(rotation.inv().apply(locations)),
                    [[.04, .05, .00005]] * 4)


def test_import_balances_weight_and_transmits_sliding_friction():
    data = circuit("Body1", "Fixed1", "ContactForce1", wires=[
        ("Body1.frame_a", "ContactForce1.frame_a"), ("Fixed1.frame_b",
                                                     "ContactForce1.frame_b")
    ])
    gravity = 9.80665
    data["blocks"][0]["initial"] = {"z": -gravity / 4e4}
    parts, _ = physical_parts(data)
    body = parts[0]
    body["parameters"].update(shape=3, r_CM_x=0., r_CM_y=0., r_CM_z=.04)
    body["mesh_points"] = mesh_support_points(landing_gear()).tolist()
    system = MultibodySystem(parts, gravity)
    for _ in range(20):
        system.step(.001, "rk4", {})
    result = system.sample()
    assert_allclose(result["ContactForce1_fn"], gravity)
    assert_allclose([result["Body1_" + k]
                    for k in ("vz", "wx", "wy", "wz")], 0, atol=1e-12)
    body["initial"]["vx"] = 1.
    moving = MultibodySystem(parts, gravity)
    assert_allclose(
        moving.sample()["ContactForce1_fx"], -.4 * gravity / np.hypot(1., .01))
    moving.step(.001, "rk4", {})
    assert moving.sample()["Body1_wy"] > 0


def test_flat_import_limits_number_of_simultaneous_contact_springs():
    angle = np.linspace(0., 2 * np.pi, 256, endpoint=False)
    plate = np.column_stack(
        (np.cos(angle), np.sin(angle), np.zeros_like(angle)))
    points = mesh_support_points(plate)
    assert len(points) <= 128
    assert_allclose(np.ptp(points[:, 2]), .0002)
    body = Shape.imported(1, "Plate", points)
    ground = Shape(2, None, "plane", np.zeros(3))
    patch = list(contact_points(body, pose(
        [0, 0, 0]), ground, pose([0, 0, 0]), "Pair"))
    assert len(patch) == 4
    locations, _, gaps = map(np.asarray, zip(*patch))
    assert_allclose(gaps, -.0001)
    assert_allclose(locations.mean(axis=0), [0, 0, -.00005], atol=1e-12)


@pytest.mark.parametrize("kind", ["import", "sphere", "cylinder", "box"])
@pytest.mark.parametrize("gap", [-.1, .1])
def test_import_convex_gap_and_normal(kind, gap):
    vertices = np.array(list(product([-1., 1.], repeat=3)))
    body = Shape.imported(1, "First", vertices)
    other = Shape.imported(2, "Second", vertices) if kind == "import" else Shape(
        2, "Second", kind, np.ones(3))
    base = pose([2 + gap, 0, 0] - other.center)
    patch = list(contact_points(body, pose([0, 0, 0]), other, base, "Pair"))
    assert patch
    for point, normal, distance in patch:
        assert_allclose(distance, gap, atol=1e-8)
        assert_allclose(normal, [-1, 0, 0], atol=1e-8)
        assert_allclose(point[0], 1 + gap / 2, atol=1e-8)


def test_two_slender_imports_can_share_only_two_axial_extrema():
    # Axial support alone samples only the two ends of this tetrahedron.
    vertices = [[1, 1, 1], [-1, -1, -1], [.25, -.25, 0], [-.25, -.25, .25]]
    body = Shape.imported(1, "Needle", vertices)
    (_, _, gap), = contact_points(body, pose(
        [0, 0, 0]), body, pose([2.1] * 3), "Pair")
    assert_allclose(gap, np.sqrt(3) * .1)


def test_distant_import_keeps_distinct_support_points_for_gap_measurement():
    body = Shape.imported(1, "Body", mesh_support_points(landing_gear()))
    floor = Shape(2, "Floor", "box", np.array([5., .6, .03]))
    # The separation exceeds the precision available for the local vertices.
    offset = np.array([9.2e25, 5.6e23, 4.6e25])
    (point, normal, gap), = contact_points(
        body, pose(offset), floor, pose([0, 0, 0]), "Pair")
    assert_allclose(point, offset / 2)
    assert_allclose(gap, np.linalg.norm(offset))
    assert_allclose(normal, offset / gap)


def test_direction_sampling_preserves_thickness_of_a_diagonal_spindle():
    angle = np.linspace(0., 2 * np.pi, 360, endpoint=False)
    waist = np.column_stack(
        (1e-4 * np.cos(angle), 1e-4 * np.sin(angle), np.zeros_like(angle)))
    spindle = np.vstack(([0, 0, 1], [0, 0, -1], waist))
    points = mesh_support_points(
        Rotation.from_rotvec([.72, .4, .22]).apply(spindle))
    assert np.linalg.matrix_rank(points - points.mean(axis=0)) == 3


def test_force_culling_looks_toward_the_other_body_on_asymmetric_import():
    # A tetrahedron reaches much further towards the sphere than away from it.
    body = Shape.imported(1, "Tetrahedron", [[1, 1, 1], [
                          1, -1, -1], [-1, 1, -1], [-1, -1, 1]])
    other = Shape(2, "Sphere", "sphere", np.full(3, .2))
    (_, _, gap), = contact_points(body, pose(
        [0, 0, 0]), other, pose([.9] * 3), "Pair", forces_only=True)
    assert_allclose(gap, np.sqrt(3) * .1 - .2, atol=1e-6)
