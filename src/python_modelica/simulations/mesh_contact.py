"""Finite road and two-sided triangle contacts in the imported Body's frame."""

from functools import cached_property
from math import inf

import numpy as np

from .road import unpack_surface
from .triangle_bvh import Bvh
from .triangle_convex import convex_triangle
from .triangle_cylinder import cylinder_triangle


_TRIANGLE_FACES = np.array([[0, 1, 2], [0, 2, 1]])
_EMPTY = np.empty((0, 3))


def _ellipsoid(triangle, center, axes, half, road):
    """In unit sphere coordinates the nearest feature is a face, edge or vertex."""
    scaled = ((triangle - center) @ axes) / half
    edges = scaled[[1, 2, 0]] - scaled
    normal = np.cross(edges[0], edges[1])
    normal /= np.linalg.norm(normal)
    side = -normal @ scaled[0]
    point = -side * normal
    if np.any(np.cross(edges, point - scaled) @ normal < 0):
        fractions = -np.sum(edges * scaled, axis=1) / \
            np.sum(edges * edges, axis=1)
        closest = scaled + fractions.clip(0, 1)[:, None] * edges
        point = closest[np.argmin(np.sum(closest * closest, axis=1))]
    distance = np.linalg.norm(point)
    unit = -point / distance if distance > 1e-14 else normal
    gradient = axes @ (unit / half)
    length = np.linalg.norm(gradient)
    gap = (distance - 1) / length
    if road and side < 0:
        gap = max(0., gap)
    common = center + axes @ (half * (point - unit) * .5)
    return common, gradient / length, gap


class Surface:
    """Share a rigid local index across all poses and contacts of a mesh."""

    def __init__(self, data, road):
        self.road = road
        self.vertices, indices = unpack_surface(data)
        self.faces = indices.reshape(-1, 3)
        self.triangles = self.vertices[self.faces]
        if road:
            a, b, c = self.triangles.transpose(1, 0, 2)
            down = np.cross(b - a, c - a)[:, 2] < 0
            self.triangles[down] = self.triangles[down, ::-1]
        self.native = None

    @cached_property
    def closed(self):
        # A closed mesh has exactly two triangles on every undirected edge.
        a = self.faces.astype(np.int64, copy=False)
        b = np.roll(a, 1, axis=1)
        keys = np.minimum(a, b) * len(self.vertices) + np.maximum(a, b)
        return bool(np.all(np.unique(keys, return_counts=True)[1] == 2))

    def uses_disk(self, partner):
        # Keep the multi-point polyhedral patch for long or elliptic cylinders.
        return (partner.kind == "cylinder" and partner.half[0] == partner.half[1] > partner.half[2]
                and not self.road and self.closed)

    def cylinder_contact(self, center, axis, radius, half, forces_only):
        if self.native is not None:
            return self.native.cylinder_contact(center, axis, radius, half, forces_only)
        extent = np.abs(axis) * half + radius * \
            np.sqrt(np.maximum(0., 1. - axis * axis))
        best = (None, None, 0. if forces_only else inf)

        def visit(i):
            nonlocal best
            hit = cylinder_triangle(
                self.triangles[i], center, axis, radius, half)
            if hit[2] < best[2]:
                best = hit
            return best[2] * 2**.5

        self.tree.query(center - extent, center + extent, visit, best[2])
        return best

    @cached_property
    def tree(self):
        # A C++ simulation constructs only the native hierarchy.
        return Bvh(self.triangles)

    def bind(self, cpp):
        if self.native is None:
            self.native = cpp.ContactSurface(self.triangles, self.road)

    @cached_property
    def bounds(self):
        low, high = self.vertices.min(axis=0), self.vertices.max(axis=0)
        return (low + high) * .5, (high - low) * .5

    def query(self, center, axes, half, vertices, faces, other, forces_only):
        """Return the gap and penetrating contacts in local coordinates."""
        if self.native is not None:
            return self.native.query(center, axes.T, half, vertices, faces,
                                     other.native if other is not None else None, forces_only)

        limit = 0. if forces_only else inf
        hits = []

        def solid(points, facets):
            def visit(i):
                candidates = convex_triangle(
                    self.triangles[i], points, facets, self.road)
                hits.extend(hit for hit in candidates if hit[2] < 0)
                return min((hit[2] for hit in candidates), default=inf)

            return self.tree.query(points.min(axis=0), points.max(axis=0), visit, limit)

        if other is not None:
            # First discard faces of the second mesh outside this mesh's bounds.
            # Only transform surviving triangles into this frame.
            origin, size = self.bounds
            local = axes.T @ (origin - center)
            extent = np.abs(axes.T) @ size

            def visit(j):
                nonlocal limit
                points = center + other.triangles[j] @ axes.T
                limit = solid(points, _TRIANGLE_FACES)
                return limit

            gap = other.tree.query(
                local - extent, local + extent, visit, limit)
        elif len(vertices):
            gap = solid(center + vertices @ axes.T, faces)
        else:
            extent = np.linalg.norm(axes * half, axis=1)

            def visit(i):
                hit = _ellipsoid(
                    self.triangles[i], center, axes, half, self.road)
                if hit[2] < 0:
                    hits.append(hit)
                return hit[2]

            gap = self.tree.query(
                center - extent, center + extent, visit, limit)
        return gap, hits


def _patch(hits, center, axes, radii):
    """Merge seams and spread at most four supports over the contact region."""
    points, normals, gaps = (np.asarray(values) for values in zip(*hits))
    if len(hits) == 1:
        yield points[0], normals[0], gaps[0]
        return
    if radii is not None:
        # Reconstruct the triangle points from the midpoints and the opposing
        # ellipsoid supports. Midpoints alone are not coplanar at a seam.
        local = (normals @ axes) * radii
        local /= np.linalg.norm(local, axis=1)[:, None]
        surface = 2 * points - center + (local * radii) @ axes.T
    # Start at the deepest support. Break ties at the outside of the patch
    # so a seam through the middle of a flat foot does not unbalance it.
    radius = np.sum((points - points.mean(axis=0))**2, axis=1)
    eligible = gaps <= gaps.min() + 1e-12
    nearest = np.full(len(hits), np.inf)
    chosen = []
    for _ in range(4):
        scores = np.where(eligible, radius, -1.)
        i = np.argmax(scores)
        if scores[i] < 0:
            return
        yield points[i], normals[i], gaps[i]
        if len(chosen) == 3:
            return
        d = points - points[i]
        nearest = np.minimum(nearest, np.sum(d * d, axis=1))
        if radii is None:
            # A seam cutting a straight contact edge produces an interpolated
            # point between its ends. It must not add a third spring.
            for previous in chosen:
                edge = previous - points[i]
                t = np.clip((d @ edge) / (edge @ edge), 0., 1.)
                nearest = np.minimum(nearest, np.sum(
                    (d - t[:, None] * edge)**2, axis=1))
        chosen.append(points[i])
        eligible = nearest > 1e-20
        if radii is not None:
            # One smooth support per side. An adjacent triangle's edge can
            # also intersect the sphere, but lies behind this tangent plane.
            eligible &= (
                (surface - surface[i]) @ normals[i] > 1e-10) & (normals @ normals[i] < .999999)
            nearest[~eligible] = 0.
            if eligible.any():
                eligible &= gaps <= gaps[eligible].min() + 1e-12
        radius = nearest


def surface_points(first, pa, ra, second, pb, rb, forces_only):
    """Map the partner to the surface frame, and the reaction back to world axes."""
    a, b = first.surface, second.surface
    if a is not None and (b is None or (a.road, len(a.triangles)) >= (b.road, len(b.triangles))):
        surface, origin, rotation, partner, position, orientation, sign = a, pa, ra, second, pb, rb, -1
    else:
        surface, origin, rotation, partner, position, orientation, sign = b, pb, rb, first, pa, ra, 1
    axes = rotation.T @ orientation
    center = rotation.T @ (position - origin)
    vertices, faces = _EMPTY, _EMPTY
    if partner.surface is None:
        center += axes @ partner.center
        if surface.uses_disk(partner):
            point, normal, depth = surface.cylinder_contact(
                center, axes[:, 2], partner.half[0], partner.half[2], forces_only)
            if depth < 0. or not forces_only:
                yield origin + rotation @ point, sign * (rotation @ normal), depth
            return
        if partner.kind != "sphere":
            vertices, faces = partner.polyhedron
    radii = partner.half if partner.kind == "sphere" else None
    if surface.native is not None and surface.road and radii is not None and radii[0] == radii[1] == radii[2]:
        gap, patch = surface.native.sphere_contacts(
            center, axes.T, radii[0], forces_only)
    else:
        gap, hits = surface.query(
            center, axes, partner.half, vertices, faces, partner.surface, forces_only)
        patch = _patch(hits, center, axes, radii) if hits else ()
    if patch:
        for point, normal, depth in patch:
            yield origin + rotation @ point, sign * (rotation @ normal), depth
    elif not forces_only:
        # Separated contacts only contribute a gap to the observation.
        yield origin, rotation[:, 2], gap
