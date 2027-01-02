"""Contact patches on finite faces and separating edges of oriented boxes."""

from types import SimpleNamespace

import numpy as np
from numpy.testing import assert_allclose
import pytest
from scipy.spatial.transform import Rotation

from src.python_modelica.simulations import contact_geometry
from src.python_modelica.simulations.contact_geometry import Shape, contact_points


def box(node, half, center, rotation):
    shape = Shape(node, str(node), "box", np.asarray(half))
    pose = SimpleNamespace(position=center - rotation.apply(half),
                           quaternion=np.roll(rotation.as_quat(), 1))
    return shape, pose


@pytest.mark.parametrize("x", [0., 4.95])
def test_accelerated_corner_batch_and_overhang_match_regular_contacts(monkeypatch, x):
    rotation = Rotation.from_rotvec([.3, -.5, .8])
    floor = box(2, [5, 5, .005], rotation.apply([0, 0, .005]), rotation)
    body = box(1, [.25] * 3, rotation.apply([x, 0, .26]),
               rotation * Rotation.from_rotvec([.1, 0, 0]))

    def contacts(forces_only):
        return [(*point, *normal, gap) for point, normal, gap in
                contact_points(*body, *floor, "pair", forces_only=forces_only)]

    monkeypatch.setattr(contact_geometry, "NUMBA_ENABLED", False)
    expected = contacts(False)
    active = [row for row in expected if row[-1] < 0]
    assert active
    monkeypatch.setattr(contact_geometry, "NUMBA_ENABLED", True)
    assert_allclose(contacts(False), expected, atol=1e-13)
    assert_allclose(contacts(True), active, atol=1e-13)


def test_accelerated_sphere_box_culling_keeps_reported_gap_and_ellipsoid_contact(monkeypatch):
    monkeypatch.setattr(contact_geometry, "NUMBA_ENABLED", True)
    floor = box(2, [5, 5, .005], np.array([0, 0, .005]), Rotation.identity())
    # Rotate the long Y semiaxis onto world Z.
    shape, pose = box(1, [.1, .4, .2], np.array(
        [0, 0, .55]), Rotation.from_rotvec([np.pi / 2, 0, 0]))
    shape.kind = "sphere"
    assert not list(contact_points(
        shape, pose, *floor, "pair", forces_only=True))
    (_, _, gap), = contact_points(shape, pose, *floor, "pair")
    assert_allclose(gap, .14)
    pose.position[2] -= .15
    (_, _, gap), = contact_points(shape, pose, *floor, "pair", forces_only=True)
    assert_allclose(gap, -.01)


@pytest.mark.parametrize("x, y, yaw", [
    (4.75, 0, 0),                  # exactly on the boundary
    (4.7500001, 0, 0),            # just past the boundary
    (5, 5.05, 0),                 # overhangs two sides
    (5 - np.sqrt(.125) + 1e-7, 0, np.pi / 4),  # trims one corner
])
def test_overhanging_box_shares_load_and_moment_on_a_rotated_floor(x, y, yaw):
    rotation = Rotation.from_rotvec([.3, -.5, .8])
    center = rotation.apply([x, y, .259])
    body = box(1, [.25] * 3, center, rotation *
               Rotation.from_rotvec([0, 0, yaw]))
    floor = box(2, [5, 5, .005], rotation.apply([0, 0, .005]), rotation)
    patch = [(point, normal, gap) for point, normal, gap in contact_points(*body, *floor, "pair")
             if gap < 0]
    assert len(patch) == 4
    points, normals, gaps = map(np.asarray, zip(*patch))
    forces = -1e4 * gaps[:, None] * normals
    assert_allclose(rotation.inv().apply(
        forces.sum(axis=0)), [0, 0, 40], atol=1e-10)
    # Each face is compressed by 1 mm. The resultant goes through the
    # center of the supported rectangle, offset from the body's center.
    arm = -.5 * np.maximum([x - 4.75, y - 4.75, 0], 0)
    torque = np.cross(points - center, forces).sum(axis=0)
    assert_allclose(rotation.inv().apply(torque),
                    np.cross(arm, [0, 0, 40]), atol=2e-6)
    assert np.max(rotation.inv().apply(points)[:, :2]) <= 5 + 1e-12


@pytest.mark.parametrize("gap", [-.001, .001])
def test_skew_edges_determine_separation_when_all_face_projections_overlap(gap):
    # Long axes are the space diagonal and +X. Their common perpendicular
    # separates the rods even when none of the six face normals does.
    u = np.ones(3) / np.sqrt(3)
    v = np.array([1., -1., 0.]) / np.sqrt(2)
    w = np.cross(u, v)
    normal = np.array([0., 1., -1.]) / np.sqrt(2)
    edge = np.array([0., .05, -.05])
    center = edge + gap * normal - .05 * (v - w)
    a = box(1, [1., .05, .05], center,
            Rotation.from_matrix(np.column_stack((u, v, w))))
    b = box(2, [1., .05, .05], np.zeros(3), Rotation.identity())
    (point, direction, actual), = contact_points(*a, *b, "pair")
    assert_allclose(actual, gap, atol=1e-10)
    assert_allclose(direction, normal, atol=1e-10)
    assert_allclose(point, edge + .5 * gap * normal, atol=1e-10)
