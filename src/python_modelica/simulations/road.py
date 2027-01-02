"""Finite road surfaces in the local coordinates of an imported Body."""

from base64 import b64decode, b64encode
from collections import defaultdict
from functools import cached_property
from math import floor, hypot
import zlib

import numpy as np


def pack_surface(triangles):
    """Weld equal positions and retain the triangle topology after import."""
    points, first, inverse = np.unique(
        triangles.reshape(-1, 3), axis=0, return_index=True, return_inverse=True)
    # Preserve encounter order. Nearby faces then reuse nearby indices and
    # the difference stream compresses well even for long stretches of road.
    order = first.argsort()
    indices = order.argsort()[inverse].astype("<i4")
    vertices = points[order].astype("<f4")
    deltas = np.diff(indices, prepend=np.int32(0)).astype("<i4")
    return {key: b64encode(zlib.compress(data.tobytes())).decode("ascii")
            for key, data in (("vertices", vertices), ("indices", deltas))}


def unpack_surface(packed):
    points = np.frombuffer(zlib.decompress(
        b64decode(packed["vertices"])), "<f4").reshape(-1, 3).astype(float)
    indices = np.frombuffer(zlib.decompress(
        b64decode(packed["indices"])), "<i4").cumsum()
    return points, indices


class RoadMesh:
    """Index projected triangles once, sharing the lookup among all wheels."""

    def __init__(self, packed):
        points, indices = unpack_surface(packed)
        self.faces = indices.reshape(-1, 3)
        a, b, c = points[self.faces].transpose(1, 0, 2)
        normals = np.cross(b - a, c - a)
        # Smooth the normal across shared edges while retaining the actual
        # elevations for calculating spring compression.
        summed = np.zeros_like(points)
        np.add.at(summed, indices, np.repeat(
            normals * np.sign(normals[:, 2:]), 3, axis=0))
        summed /= np.linalg.norm(summed, axis=1)[:, None]
        self.vertices = np.column_stack((points, summed))

    @cached_property
    def _grid(self):
        """Build only on the Python path. The C++ batch owns its own index."""
        triangles = self.vertices[self.faces]
        a, b, c = triangles[:, :, :2].transpose(1, 0, 2)
        ab, ac = b - a, c - a
        determinant = ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0]
        # Barycentric coefficients for B and C relative to A in local XY.
        weights = np.column_stack(
            (ac[:, 1], -ac[:, 0], -ab[:, 1], ab[:, 0])) / determinant[:, None]
        rows = np.column_stack(
            (a, weights, triangles[:, :, 2:].reshape(-1, 12)))

        # Scale the grid by the RMS triangle bounds to limit the number of
        # entries even for meshes with a few disproportionately large faces.
        low, high = triangles[:, :, :2].min(
            axis=1), triangles[:, :, :2].max(axis=1)
        scale = float(4 / np.sqrt(np.mean(np.sum((high - low)**2, axis=1))))
        cells = defaultdict(list)
        bounds = np.floor(np.column_stack((low, high)) * scale).astype(int)
        for row, (i0, j0, i1, j1) in zip(rows.tolist(), bounds):
            for i in range(i0, i1 + 1):
                for j in range(j0, j1 + 1):
                    cells[i, j].append(row)
        return scale, cells

    @property
    def scale(self):
        return self._grid[0]

    @property
    def cells(self):
        return self._grid[1]

    @cached_property
    def _boundary(self):
        """Only wheels outside the surface need a closest-edge search."""
        from scipy.spatial import cKDTree

        sides = np.stack((self.faces, np.roll(
            self.faces, 1, axis=1)), axis=2).reshape(-1, 2)
        edges, counts = np.unique(
            np.sort(sides, axis=1), axis=0, return_counts=True)
        if np.any(counts == 1):
            edges = edges[counts == 1]
        start, end = self.vertices[edges.T]
        delta = end - start
        squared = np.sum(delta[:, :2]**2, axis=1)
        centers = cKDTree((start[:, :2] + end[:, :2]) / 2)
        return centers, .5 * squared.max()**.5, start, delta, squared

    def _nearest(self, x, y):
        """Locate the nearest point on a finite road edge in local XY."""
        centers, radius, start, delta, squared = self._boundary
        # Any segment closer than the closest midpoint must have its own
        # midpoint within this search radius, regardless of segment length.
        distance, _ = centers.query((x, y))
        rows = centers.query_ball_point((x, y), distance + radius)
        a, d = start[rows], delta[rows]
        projection = np.sum(((x, y) - a[:, :2])
                            * d[:, :2], axis=1) / squared[rows]
        points = a + d * projection.clip(0, 1)[:, None]
        i = np.argmin(np.sum((points[:, :2] - (x, y))**2, axis=1))
        px, py, h, nx, ny, nz = points[i]
        length = hypot(nx, ny, nz)
        return px, py, h, nx / length, ny / length, nz / length

    def _sample(self, x, y, z):
        """Prefer the nearest deck below the hub at overpasses."""
        scale, cells = self._grid
        key = floor(x * scale), floor(y * scale)
        result = None
        for x0, y0, bx, by, cx, cy, za, ax, ay, az, zb, ux, uy, uz, zc, vx, vy, vz in cells.get(key, ()):
            dx, dy = x - x0, y - y0
            b, c = bx * dx + by * dy, cx * dx + cy * dy
            a = 1. - b - c
            if a < -1e-9 or b < -1e-9 or c < -1e-9:
                continue
            h = a * za + b * zb + c * zc
            priority = (h > z, abs(z - h))
            if result is None or priority < best:
                nx, ny, nz = a * ax + b * ux + c * vx, a * ay + \
                    b * uy + c * vy, a * az + b * uz + c * vz
                length = hypot(nx, ny, nz)
                best = priority
                result = x, y, h, nx / length, ny / length, nz / length
        return result if result is not None else self._nearest(x, y)

    def contact(self, position, axle, radius):
        """Evaluate the road at the patch, allowing for wheel camber and bank."""
        x, y, z = map(float, position)
        ax, ay, az = map(float, axle)
        px, py, h, nx, ny, nz = self._sample(x, y, z)
        edge = hypot(px - x, py - y)
        # Project the downward normal into the wheel plane and intersect
        # the loaded radius with the road tangent. Recheck the real boundary.
        tilt = ax * nx + ay * ny + az * nz
        horizontal = max(0., 1. - tilt * tilt)
        distance = (x - px) * nx + (y - py) * ny + (z - h) * nz
        if horizontal > 1e-12:
            length = min(radius / horizontal**.5,
                         max(distance, 0.) / horizontal)
            qx, qy = x - length * (nx - tilt * ax), y - \
                length * (ny - tilt * ay)
            px, py, h, nx, ny, nz = self._sample(qx, qy, z)
            edge = hypot(px - qx, py - qy)
            distance = (x - px) * nx + (y - py) * ny + (z - h) * nz

        # Orthonormal tangent frame. The wheel heading within it is determined
        # independently by the axle, exactly as on a planar road.
        length = hypot(nx, nz)
        c, s = nz / length, nx / length
        tangent = np.array(
            ((c, -s * ny, nx), (0., length, ny), (-s, -c * ny, nz)))
        return distance, tangent, edge
