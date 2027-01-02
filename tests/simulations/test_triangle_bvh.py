"""Nearest and overlapping queries on triangles in parallel YZ planes."""

import numpy as np

from src.python_modelica.simulations.triangle_bvh import Bvh


def planes(x):
    triangles = np.tile([[0., 0., 0.], [0., 1., 0.], [
                        0., 0., 1.]], (len(x), 1, 1))
    triangles[:, :, 0] = x[:, None]
    return Bvh(triangles)


def test_nearest_skips_rejected_triangle_and_prunes_more_distant_faces():
    x = np.arange(100., 0., -1.)
    seen = []

    def visit(i):
        seen.append(i)
        return np.inf if x[i] == 1 else x[i]

    assert planes(x).query(np.zeros(3), np.zeros(3), visit) == 2
    assert seen == [99, 98]


def test_negative_gap_keeps_every_overlapping_triangle():
    tree = planes(np.arange(64.))
    seen = []

    def visit(i):
        seen.append(i)
        return -(i + 1.)

    assert tree.query(np.zeros(3), np.array([31., 1., 1.]), visit, -0.5) == -32
    assert sorted(seen) == list(range(32))


def test_limit_includes_boundary_and_uses_euclidean_box_distance():
    tree = planes(np.arange(1., 33.))
    point = np.array([0., -1., 0.])
    seen = []

    def visit(i):
        seen.append(i)
        return np.inf

    assert tree.query(point, point, visit, 1.4) == 1.4
    assert not seen
    assert tree.query(point, point, visit, np.sqrt(2.)) == np.sqrt(2.)
    assert seen == [0]
