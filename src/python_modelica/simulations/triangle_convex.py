"""Finite triangle against an outward-triangulated convex solid, in mesh axes."""

import numpy as np


def _clip(polygon, origin, inward, tol):
    """Keep the part of an incident face inside one side of the triangle prism."""
    clipped = []
    previous = polygon[-1]
    d = (previous - origin) @ inward
    for point in polygon:
        e = (point - origin) @ inward
        if min(d, e) < -tol and max(d, e) > tol:
            clipped.append(previous + (point - previous) * (d / (d - e)))
        if e >= -tol:
            clipped.append(point)
        previous, d = point, e
    return clipped


def _separation(triangle, edges, inward, vertices, faces, normals):
    """Remaining separating axes after the triangle normal, including edge pairs."""
    # Each edge occurs twice, in opposite directions on the two adjacent faces.
    ends = faces[:, [1, 2, 0]]
    unique = faces < ends
    segments = vertices[ends[unique]] - vertices[faces[unique]]
    segments /= np.linalg.norm(segments, axis=1)[:, None]
    axes = np.cross(segments[:, None], edges).reshape(-1, 3)
    lengths = np.linalg.norm(axes, axis=1)
    good = lengths > 1e-12
    axes = np.vstack((normals, axes[good] / lengths[good, None]))
    if len(vertices) == 3:
        # Coplanar triangles have parallel face and edge-cross-edge axes.
        # The in-plane directions perpendicular to each edge separate them.
        axes = np.vstack((axes, inward, np.cross(normals[0], segments)))
    body = np.einsum("ik,jk->ij", axes, vertices)
    surface = axes @ triangle.T
    forward = body.min(axis=1) - surface.max(axis=1)
    reverse = surface.min(axis=1) - body.max(axis=1)
    i = np.argmax(np.maximum(forward, reverse))
    if forward[i] >= reverse[i]:
        return axes[i], forward[i], body[i].argmin(), surface[i].argmax()
    return -axes[i], reverse[i], body[i].argmax(), surface[i].argmin()


def convex_triangle(triangle, vertices, faces, road):
    """Return (common point, normal toward solid, signed gap) in mesh coordinates.

    Separating axes reject disjoint finite shapes. For overlapping shapes only
    the surface normal carries load, so triangulation seams cannot push sideways.
    """
    triangle = np.asarray(triangle, dtype=float)
    vertices = np.asarray(vertices, dtype=float)
    faces = np.asarray(faces)
    origin = triangle[0]
    triangle = triangle - origin
    vertices = vertices - origin
    sides = triangle[[1, 2, 0]] - triangle
    normal = np.cross(sides[0], sides[1])
    size = np.linalg.norm(normal)
    if not size:
        return []
    normal /= size
    lengths = np.linalg.norm(sides, axis=1)
    edges = sides / lengths[:, None]
    inward = np.cross(normal, edges)
    tol = 64 * np.finfo(float).eps * max(lengths.max(), np.abs(vertices).max())
    if road and normal[2] < 0:
        normal = -normal
    center = vertices.mean(axis=0)
    height = center @ normal
    behind = height < -tol
    if behind:
        normal = -normal
        height = -height

    distances = vertices @ normal
    lowest = vertices[distances.argmin()]
    gap = distances.min()
    limits = np.einsum("ij,ij->i", triangle, inward)
    if gap >= -tol and np.all(inward @ lowest >= limits - tol):
        # The closest support projects inside the face, making this gap exact.
        return [(origin + lowest - .5 * gap * normal, normal, max(0., gap))]

    incident = vertices[faces]
    normals = np.cross(incident[:, 1] - incident[:, 0],
                       incident[:, 2] - incident[:, 0])
    normals /= np.linalg.norm(normals, axis=1)[:, None]
    # A segment from the interior to a low vertex crossing strictly inside
    # the triangle proves overlap without the quadratic cost of the remaining projections.
    overlap = False
    if gap < -tol and height > tol:
        below = distances < -tol
        t = height / (height - distances[below, None])
        crossing = center + t * (vertices[below] - center)
        overlap = np.any(np.all(crossing @ inward.T > limits + tol, axis=1))
    if not overlap:
        axis, separation, i, j = _separation(
            triangle, edges, inward, vertices, faces, normals)
        if separation > gap and separation >= -tol:
            return [(origin + .5 * (vertices[i] + triangle[j]), axis, max(0., separation))]
        if gap >= -tol:
            return [(origin + lowest - .5 * gap * normal, normal, max(0., gap))]
    if road and behind:
        return [(origin + lowest, normal, 0.)]

    # Clip all faces visible from below. Even a small triangle completely
    # inside the projection of a large box face must support the box.
    hits = []
    visible = (normals @ normal < -
               1e-12) & (distances[faces].min(axis=1) < -tol)
    # A triangle represented by its two sides must be clipped once even
    # when it strikes the surface perpendicularly (both dot products zero).
    polygons = incident[:1] if len(vertices) == 3 else incident[visible]
    for polygon in polygons:
        for corner, side in zip(triangle, inward):
            polygon = _clip(polygon, corner, side, tol)
            if not polygon:
                break
        for point in polygon:
            distance = point @ normal
            if distance < -tol:
                hits.append((origin + point - .5 * distance *
                            normal, normal, distance))
    return hits or [(origin + lowest, normal, 0.)]
