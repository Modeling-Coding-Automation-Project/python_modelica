"""Bounding volume hierarchy for nearest and overlapping mesh triangles."""

from heapq import heappop, heappush
from math import inf, sqrt

import numpy as np


class Bvh:
    """Index triangle bounds once in the mesh's local coordinates."""

    def __init__(self, triangles: np.ndarray):
        triangles = np.asarray(triangles, dtype=float)
        low, high = triangles.min(axis=1), triangles.max(axis=1)
        # Triangle nodes keep their input indices. Use plain floats in the
        # query loop, which only examines a few boxes at a time.
        self._bounds = np.column_stack((low, high)).tolist()
        self._children = [()] * len(triangles)
        if len(triangles):
            self._build(np.arange(len(triangles)), low, high, (low + high) / 2)

    def _build(self, indices, low, high, centers):
        if len(indices) <= 8:
            children = indices.tolist()
        else:
            # Split at the median along the widest spread of box centers.
            points = centers[indices]
            axis = np.ptp(points, axis=0).argmax()
            indices = indices[np.lexsort((indices, points[:, axis]))]
            mid = len(indices) // 2
            children = (self._build(indices[:mid], low, high, centers),
                        self._build(indices[mid:], low, high, centers))
        self._bounds.append(low[indices].min(
            axis=0).tolist() + high[indices].max(axis=0).tolist())
        self._children.append(children)
        return len(self._bounds) - 1

    def query(self, low, high, visit, limit=inf):
        """Visit candidates nearest first and return the smallest signed distance.

        The callback receives a triangle index and returns infinity to reject
        it. Even after penetration, every overlapping box can be a deeper hit.
        """
        if not self._bounds:
            return limit
        xmin, ymin, zmin = map(float, low)
        xmax, ymax, zmax = map(float, high)

        def distance(index):
            x0, y0, z0, x1, y1, z1 = self._bounds[index]
            dx = max(0., x0 - xmax, xmin - x1)
            dy = max(0., y0 - ymax, ymin - y1)
            dz = max(0., z0 - zmax, zmin - z1)
            return sqrt(dx * dx + dy * dy + dz * dz)

        root = len(self._bounds) - 1
        queue = [(distance(root), root)]
        while queue:
            cutoff = max(0., limit) + 1e-12
            gap, index = heappop(queue)
            if gap > cutoff:
                break
            children = self._children[index]
            if not children:
                limit = min(limit, visit(index))
                continue
            for child in children:
                gap = distance(child)
                if gap <= cutoff:
                    heappush(queue, (gap, child))
        return limit
