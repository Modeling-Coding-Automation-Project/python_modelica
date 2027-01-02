"""Signed gaps and common contact points on multibody solids and surfaces."""

from dataclasses import dataclass
from functools import cached_property
from itertools import combinations, product
from math import frexp, hypot, ldexp, sqrt

import numpy as np

from ..i18n import tr
from .spatial import NUMBA_ENABLED, _kernel, _rotation
from .mesh_contact import Surface, surface_points


@dataclass
class Shape:
    node: int
    body: str | None
    kind: str
    half: np.ndarray
    # mesh vertices relative to the bounding-box center
    points: np.ndarray | None = None
    # local center when the origin is not a bounding-box corner
    offset: np.ndarray | None = None
    surface: Surface | None = None
    # connector exposing a deforming section
    beam_port: tuple[str, str] | None = None

    @classmethod
    def imported(cls, node, body, vertices):
        vertices = np.asarray(vertices, dtype=float)
        low, high = vertices.min(axis=0), vertices.max(axis=0)
        center = (low + high) / 2
        return cls(node, body, "import", (high - low) / 2, vertices - center, center)

    @property
    def center(self):
        return self.half if self.offset is None else self.offset

    @property
    def order(self):
        # Put a plane or the larger box second for face contact.
        return ("import", "cylinder", "sphere", "box", "plane").index(self.kind), max(self.half), self.body

    @cached_property
    def polyhedron(self):
        """Triangulate the solid once for contacts against a surface."""
        from scipy.spatial import ConvexHull

        if self.kind == "box":
            vertices = _CORNERS * self.half
        elif self.kind == "cylinder":
            angles = np.arange(32) * (np.pi / 16)
            ring = np.column_stack(
                (np.cos(angles), np.sin(angles), np.ones_like(angles)))
            vertices = np.vstack((ring, ring * [1, 1, -1])) * self.half
        else:
            vertices = self.points
        hull = ConvexHull(vertices)
        faces = hull.simplices.copy()
        a, b, c = vertices[faces].transpose(1, 0, 2)
        flip = np.sum(np.cross(b - a, c - a) *
                      hull.equations[:, :3], axis=1) < 0
        faces[flip] = faces[flip, ::-1]
        return vertices, faces


_CORNERS = np.array(list(product((-1., 1.), repeat=3)))
_RIM = np.array([[1., 0.], [0., 1.], [-1., 0.], [0., -1.]])


def _missing_axis(points):
    """Find a direction normal to a set of collinear or coplanar extrema."""
    edges = np.diff(points, axis=0)
    _, lengths, axes = np.linalg.svd(
        edges, full_matrices=len(edges) < edges.shape[1])
    if len(lengths) < len(axes) or lengths[-1] <= 1e-12 * lengths[0]:
        return axes[-1]
    return None


def _sample_extrema(hull, directions):
    indices = np.unique([np.argmax(hull @ d) for d in directions])
    # A very slender solid can present the same two tips to every sample.
    for _ in range(hull.shape[1] - 1):
        axis = _missing_axis(hull[indices])
        if axis is None:
            break
        projection = hull @ axis
        indices = np.union1d(
            indices, [projection.argmin(), projection.argmax()])
    return indices


def mesh_support_points(vertices: np.ndarray) -> np.ndarray:
    """Build a bounded, convex proxy in file coordinates once per imported mesh."""
    from scipy.spatial import ConvexHull, QhullError

    vertices = np.asarray(vertices, dtype=float)
    try:
        hull = vertices[ConvexHull(vertices).vertices]
    except QhullError:
        # A surface has no volume. Give its planar hull a thin, two-sided
        # collision skin so even two flat imports have a 3D Minkowski sum.
        local = vertices - vertices.mean(axis=0)
        _, axes = np.linalg.eigh(local.T @ local)
        plane = local @ axes[:, 1:]
        indices = ConvexHull(plane).vertices
        if len(indices) > 64:
            angles = np.arange(64) * (np.pi / 32)
            directions = np.column_stack((np.cos(angles), np.sin(angles)))
            indices = indices[_sample_extrema(plane[indices], directions)]
        skin = axes[:, 0] * (5e-5 * np.ptp(vertices, axis=0).max())
        return np.vstack((vertices[indices] - skin, vertices[indices] + skin))
    if len(hull) <= 128:
        return hull

    # Sample 98 directions on a cube and four more close to each axis.
    # Slightly tilted directions retain the corner supports of flat feet.
    directions = [d for d in product(
        range(-2, 3), repeat=3) if max(map(abs, d)) == 2]
    for axis in range(3):
        near = 1e-3 * _CORNERS
        near[:, axis] = _CORNERS[:, axis]
        directions.extend(near)
    return hull[_sample_extrema(hull, directions)]


@_kernel
def _box_support(half, direction):
    return half * np.where(np.abs(direction) < 1e-13, 0., np.sign(direction))


def _support(shape, direction):
    """Local point (relative to center) furthest along the given unit vector."""
    half = shape.half
    if shape.kind == "box":
        return _box_support(half, direction)
    if shape.kind == "import":
        return shape.points[np.argmax(shape.points @ direction)]
    scaled = half * direction
    if shape.kind == "sphere":
        return half * scaled / hypot(*scaled)
    radial = hypot(*scaled[:2])
    point = np.zeros(3)
    if hypot(*direction[:2]) > 1e-13:
        point[:2] = half[:2] * scaled[:2] / radial
    if abs(direction[2]) > 1e-13:
        point[2] = np.copysign(half[2], direction[2])
    return point


def _mesh_patch(points, local, distance):
    """Retain the deepest point and spread the load over up to four supports."""
    gaps = distance - points @ local
    lowest = np.argmin(gaps)
    if gaps[lowest] >= 0:
        return points[[lowest]]
    active = points[gaps < 0]
    if len(active) <= 4:
        return active
    # Greedily maximize the distance to the nearest chosen point in the
    # tangent plane. A densely triangulated foot must not get extra springs.
    patch = [points[lowest]]
    nearest = np.full(len(active), np.inf)
    for _ in range(3):
        delta = active - patch[-1]
        lateral = delta - (delta @ local)[:, None] * local
        nearest = np.minimum(nearest, np.sum(lateral * lateral, axis=1))
        i = np.argmax(nearest)
        if nearest[i] <= 1e-24:
            break
        patch.append(active[i])
    return np.array(patch)


def _on_plane(shape, center, rotation, surface, normal):
    """Sample a face at the corners or rim so tilting produces a moment."""
    local = rotation.T @ -normal
    if shape.kind == "box":
        offsets = _CORNERS * shape.half
    elif shape.kind == "import":
        points = shape.points if shape.surface is None else shape.surface.vertices - shape.center
        offsets = _mesh_patch(points, local, (center - surface) @ normal)
    elif shape.kind == "cylinder":
        # Include the lowest rim point and three quarter turns. A slight
        # tilt then loads the opposite sides of the cap continuously.
        scaled = local[:2] * shape.half[:2]
        rim = _RIM
        if hypot(*local[:2]) > 1e-13:
            x, y = scaled / hypot(*scaled)
            rim = np.array([[x, y], [-y, x], [-x, -y], [y, -x]])
        rim = rim * shape.half[:2]
        offsets = np.array(
            [[x, y, z] for x, y in rim for z in (-shape.half[2], shape.half[2])])
    else:
        offsets = _support(shape, local)[None, :]
    for point in center + offsets @ rotation.T:
        gap = (point - surface) @ normal
        yield point - .5 * gap * normal, normal, gap


@_kernel
def _face_plane(center, extents, half, origin, axes):
    """Use a box face only when the full footprint fits on that face."""
    local = axes.T @ (center - origin)
    axis = np.argmax(np.abs(local) - half - extents)
    for i in range(3):
        if i != axis and abs(local[i]) + extents[i] > half[i] + 1e-12:
            return None
    normal = axes[:, axis] * (1 if local[axis] >= 0 else -1)
    return origin + normal * half[axis], normal


@_kernel
def _square_error(x):
    # Dekker split of a scaled value, used for compensated sums of squares.
    c = 134217729. * x
    hi = c - (c - x)
    lo = x - hi
    return (hi * hi - x * x + 2. * hi * lo) + lo * lo


@_kernel
def _length(x, y, z=0., w=0.):
    # Preserve the precision of math.hypot for the rim direction and slip
    # regularization. A chain of pairwise norms introduces extra rounding.
    largest = max(abs(x), abs(y), abs(z), abs(w))
    if largest == 0.:
        return 0.
    exponent = frexp(largest)[1]
    total, correction = 1., 0.
    for value in (x, y, z, w):
        v = ldexp(value, -exponent)
        sq = v * v
        s = total + sq
        correction += ((total - s) + sq) + _square_error(v)
        total = s
    length = sqrt((total - 1.) + correction)
    residual = ((total - 1.) - length * length) + \
        (correction - _square_error(length))
    return ldexp(length + residual / (2. * length), exponent)


@_kernel
def _cylinder_face(half, pa, qa, box, pb, qb):
    """Project an elliptical cylinder onto a box face only if it fits completely."""
    ra, rb = _rotation(qa), _rotation(qb)
    center, origin = pa + ra @ half, pb + rb @ box
    directions = rb.T @ ra
    extents = np.empty(3)
    for i in range(3):
        d = directions[i]
        support = np.zeros(3)
        if _length(d[0], d[1]) > 1e-13:
            scaled = d[:2] * half[:2]
            support[:2] = half[:2] * scaled / _length(scaled[0], scaled[1])
        if abs(d[2]) > 1e-13:
            support[2] = np.copysign(half[2], d[2])
        extents[i] = d @ support
    plane = _face_plane(center, extents, box, origin, rb)
    if plane is None:
        return None
    surface, normal = plane
    local = ra.T @ -normal
    x, y = 1., 0.
    if _length(local[0], local[1]) > 1e-13:
        scaled = local[:2] * half[:2]
        x, y = scaled / _length(scaled[0], scaled[1])
    offsets = np.empty((8, 3))
    for i in range(4):
        for j in range(2):
            offsets[2 * i + j, 0] = x * half[0]
            offsets[2 * i + j, 1] = y * half[1]
            offsets[2 * i + j, 2] = (2 * j - 1) * half[2]
        x, y = -y, x
    return center + offsets @ ra.T, surface, normal


@_kernel
def _box_patch(half, center, rotation, box_half, origin, axes, forces_only):
    """Batch the eight corner projections without changing the contact order."""
    directions = axes.T @ rotation
    extents = np.empty(3)
    for i in range(3):
        d = directions[i]
        extents[i] = d @ _box_support(half, d)
    plane = _face_plane(center, extents, box_half, origin, axes)
    if plane is None:
        return None
    surface, normal = plane
    points = center + (_CORNERS * half) @ rotation.T
    gaps = np.empty(len(points))
    count = 0
    for point in points:
        gap = (point - surface) @ normal
        if gap < 0 or not forces_only:
            points[count] = point - .5 * gap * normal
            gaps[count] = gap
            count += 1
    return points[:count], normal, gaps[:count]


def _box_face(first, center, rotation, box, origin, axes, forces_only):
    if NUMBA_ENABLED and first.kind == "box":
        patch = _box_patch(first.half, center, rotation,
                           box.half, origin, axes, forces_only)
        if patch is None:
            return None
        points, normal, gaps = patch
        return ((point, normal, gap) for point, gap in zip(points, gaps))
    directions = axes.T @ rotation
    footprint = center
    if first.kind == "import":
        # An arbitrary hull can extend different distances along ±d.
        projections = first.points @ directions.T
        low, high = projections.min(axis=0), projections.max(axis=0)
        footprint = center + axes @ ((low + high) / 2)
        extents = (high - low) / 2
    else:
        extents = np.array([d @ _support(first, d) for d in directions])
    plane = _face_plane(footprint, extents, box.half, origin, axes)
    if plane is None:
        return None
    return _on_plane(first, center, rotation, *plane)


@_kernel
def _sphere_box_separated(pa, qa, ha, pb, qb, hb):
    """The largest semiaxis also bounds a rotated ellipsoid."""
    rb = _rotation(qb)
    ca = pa + _rotation(qa) @ ha
    cb = pb + rb @ hb
    local = rb.T @ (ca - cb)
    return np.max(np.abs(local) - hb) > max(ha) + 1e-12


def _clip_face(vertices, axis, sign, limit, tol):
    """Clip an ordered polygon against one side of the reference face."""
    clipped = []
    previous = vertices[-1]
    d = sign * previous[axis] - limit
    for point in vertices:
        e = sign * point[axis] - limit
        # Keep a vertex on the boundary just once, even at a shared corner.
        if min(d, e) < -tol and max(d, e) > tol:
            clipped.append(previous + d / (d - e) * (point - previous))
        if e <= tol:
            clipped.append(point)
        previous, d = point, e
    return clipped


def _partial_box_face(first, ca, ra, second, cb, rb, forces_only):
    """Resolve an overhanging box on the actual overlap of the two faces."""
    delta = ca - cb
    tol = 1e-12 * max(max(first.half), max(second.half))

    # Separating axes for two oriented boxes: six face normals and nine
    # edge cross products. Prefer a face in a tie, especially on a thin floor.
    def gaps(axes):
        return abs(axes @ delta) - abs(axes @ ra) @ first.half - abs(axes @ rb) @ second.half

    faces = np.vstack((rb.T, ra.T))
    distances = gaps(faces)
    axis = np.argmax(distances)
    gap = distances[axis]
    if gap >= 0:
        return () if forces_only else None
    edges = np.cross(ra.T[:, None], rb.T).reshape(-1, 3)
    if np.any(gaps(edges) > gap * np.linalg.norm(edges, axis=1) + tol):
        # An edge pair determines the normal; use the convex solver.
        return None

    normal = faces[axis] * np.copysign(1., faces[axis] @ delta)
    outward = normal
    if axis >= 3:
        first, ca, ra, second, cb, rb = second, cb, rb, first, ca, ra
        axis -= 3
        outward = -normal

    # Take the face most opposed to the reference normal. Work in the
    # reference frame so the four clipping planes are coordinate bounds.
    local = ra.T @ outward
    side = np.argmax(abs(local))
    corners = _CORNERS[_CORNERS[:, side] * local[side] < 0][[0, 1, 3, 2]]
    polygon = ((corners * first.half) @ ra.T + (ca - cb)) @ rb
    for i in range(3):
        if i != axis:
            for sign in (-1, 1):
                polygon = _clip_face(polygon, i, sign, second.half[i], tol)
                if not polygon:
                    return None

    points = np.asarray(polygon) @ rb.T
    separations = points @ outward - second.half[axis]
    indices = np.flatnonzero(separations < 0)
    if not len(indices):
        return None
    if len(indices) > 4:
        # Clipping one corner can produce five vertices. Keep the widest
        # four-point support containing a deepest point, so trimming a
        # corner does not add another spring to the face.
        quads = np.array(list(combinations(indices, 4)))
        quads = quads[separations[quads].min(
            axis=1) <= separations.min() + tol]
        a, b, c, d = points[quads.T]
        indices = quads[np.argmax(abs(np.cross(c - a, d - b) @ outward))]
    return [(cb + points[i] - .5 * separations[i] * outward, normal, separations[i])
            for i in indices]


def contact_points(first, a, second, b, name, *, forces_only=False, solve=np.linalg.solve):
    """Yield (midpoint, normal from B to A, signed separation) in world axes."""
    if NUMBA_ENABLED and forces_only and first.kind == "sphere" and first.offset is None and second.kind == "box":
        if _sphere_box_separated(a.position, a.quaternion, first.half,
                                 b.position, b.quaternion, second.half):
            return
    ra, rb = _rotation(a.quaternion), _rotation(b.quaternion)
    ca = a.position + ra @ first.center
    cb = b.position + rb @ second.center
    if second.kind == "plane":
        yield from _on_plane(first, ca, ra, cb, rb[:, 2])
        return
    if first.surface is not None or second.surface is not None:
        yield from surface_points(first, a.position, ra, second, b.position, rb, forces_only)
        return
    if second.kind == "box":
        face = _box_face(first, ca, ra, second, cb, rb, forces_only)
        if face is None and first.kind == "box":
            face = _partial_box_face(
                first, ca, ra, second, cb, rb, forces_only)
        if face is not None:
            yield from face
            return
    if first.kind == "sphere" and np.ptp(first.half) == 0:
        if second.kind == "sphere" and np.ptp(second.half) == 0:
            delta = ca - cb
            distance = hypot(*delta)
            if not distance:
                raise ValueError(tr("server.contactCenters", name=name))
            normal = delta / distance
            gap = distance - first.half[0] - second.half[0]
            yield ca - (first.half[0] + .5 * gap) * normal, normal, gap
            return
        if second.kind == "box":
            local = rb.T @ (ca - cb)
            delta = local - np.clip(local, -second.half, second.half)
            distance = hypot(*delta)
            if distance:
                normal = rb @ delta / distance
            else:
                margins = second.half - abs(local)
                axis = np.argmin(margins)
                normal = np.copysign(1., local[axis]) * rb[:, axis]
                distance = -margins[axis]
            gap = distance - first.half[0]
            yield ca - (first.half[0] + .5 * gap) * normal, normal, gap
            return
    if first.kind == second.kind == "sphere":
        point = _ellipsoids(first, ca, ra, second, cb, rb, solve)
        if point is not None:
            yield point
            return
    if first.kind == "cylinder" and first.half[0] == first.half[1]:
        if second.kind == "sphere" and np.ptp(second.half) == 0:
            yield _round_cylinder(first, ca, ra, second, cb)
            return
        if (second.kind == "cylinder" and second.half[0] == second.half[1]
                and hypot(*(ra.T @ rb[:, 2])[:2]) < 1e-12):
            yield _round_cylinder(first, ca, ra, second, cb)
            return
    if forces_only:
        # During integration, a separating plane suffices to rule out
        # contact. Only output samples require the actual positive gap.
        delta = ca - cb
        distance = hypot(*delta)
        if distance:
            direction = delta / distance
            u, v = ra.T @ -direction, rb.T @ direction
            if distance > u @ _support(first, u) + v @ _support(second, v):
                return
    yield _convex_contact(first, ca, ra, second, cb, rb)


def _round_cylinder(first, ca, ra, second, cb):
    """A circular cylinder against a sphere or a parallel circular cylinder.

    In the plane containing both centers and the cylinder axis, the contact
    reduces to two rectangles, or a rectangle and a disk.
    """
    axis = ra[:, 2]
    height = (cb - ca) @ axis
    radial = cb - ca - height * axis
    distance = hypot(*radial)
    directions = np.array([radial / distance if distance else ra[:, 0],
                           axis if height >= 0 else -axis])
    center = np.array([distance, abs(height)])
    a = first.half[[0, 2]]
    sphere = second.kind == "sphere"
    b = np.zeros(2) if sphere else second.half[[0, 2]]
    offsets = center - a - b
    gap = hypot(*np.maximum(offsets, 0.))
    if gap > 0:
        normal = -(np.maximum(offsets, 0.) @ directions) / gap
    else:
        i = np.argmax(offsets)
        gap, normal = offsets[i], -directions[i]
    if sphere:
        gap -= second.half[0]
        return cb + (second.half[0] + .5 * gap) * normal, normal, gap
    # Midpoint of the overlap along the tangent and between the two
    # opposing surfaces along the separating direction.
    point = (np.maximum(-a, center - b) + np.minimum(a, center + b)) / 2
    i = np.argmax(offsets)
    point[i] = (a[i] + center[i] - b[i]) / 2
    return ca + point @ directions, normal, gap


def _ellipsoids(first, ca, ra, second, cb, rb, solve):
    """Find the shared surface normal by Newton iteration in its tangent plane."""
    delta = ca - cb
    if not hypot(*delta):
        return None
    normal = delta / hypot(*delta)
    qa = (ra * first.half**2) @ ra.T
    qb = (rb * second.half**2) @ rb.T
    # Inside the minimum radius of curvature, two opposing support
    # points give the nearest boundary. Deeper overlaps use the hull.
    radius = sum(min(s.half)**2 / max(s.half) for s in (first, second))
    for _ in range(10):
        a, b = qa @ normal, qb @ normal
        da, db = np.sqrt(a @ normal), np.sqrt(b @ normal)
        a, b = a / da, b / db
        separation = delta - a - b
        gap = separation @ normal
        tangent = separation - gap * normal
        if gap <= -radius:
            return None
        if hypot(*tangent) < 1e-12 * (da + db):
            return (ca + cb - a + b) / 2, normal, gap
        curvature = (qa - np.outer(a, a)) / da + (qb - np.outer(b, b)) / db
        jac = curvature + gap * \
            np.eye(3) + (da + db) * np.outer(normal, normal)
        normal += solve(jac, tangent)
        normal /= hypot(*normal)
    return None


def _nearest_facet(points, query):
    """Closest point on a convex hull to the query, with barycentric weights.

    If the query lies inside, its closest boundary is on the nearest face plane.
    Outside, a closest point can also lie on a visible edge or vertex.
    """
    from scipy.spatial import ConvexHull

    hull = ConvexHull(points)
    normals = hull.equations[:, :3]
    gaps = normals @ query + hull.equations[:, 3]
    gap = max(gaps)
    candidates = np.flatnonzero(gaps >= gap - 1e-13)
    for i in candidates:
        indices = hull.simplices[i]
        a, b, c = points[indices]
        target = query - gaps[i] * normals[i]
        u, v = np.linalg.lstsq(np.column_stack(
            (b - a, c - a)), target - a, rcond=None)[0]
        if min(u, v, 1 - u - v) >= -1e-10:
            return gaps[i], normals[i], indices, [1 - u - v, u, v]

    faces = hull.simplices[gaps >= min(0., gap)]
    start = faces.ravel()
    end = np.roll(faces, -1, axis=1).ravel()
    a = points[start]
    d = points[end] - a
    t = np.clip(np.sum((query - a) * d, axis=1) /
                np.sum(d * d, axis=1), 0., 1.)
    closest = a + t[:, None] * d - query
    i = np.argmin(np.sum(closest * closest, axis=1))
    distance = hypot(*closest[i])
    if distance <= 1e-14:
        return 0., normals[candidates[0]], [start[i], end[i]], [1 - t[i], t[i]]
    return distance, -closest[i] / distance, [start[i], end[i]], [1 - t[i], t[i]]


def _convex_contact(first, ca, ra, second, cb, rb):
    """Refine the closest face of an inner approximation to A minus B.

    Each support point also stores the midpoint of its two witnesses on
    the original surfaces. Interpolating these gives a common force point
    even if the nearest feature is an edge or a flat face.
    """
    scale = max(max(first.half), max(second.half))
    # Keep the hull local. Adding a large center separation to each support
    # point can round all vertices to the same coordinate before triangulation.
    query = (cb - ca) / scale

    def support(direction):
        x = ra @ _support(first, ra.T @ direction)
        y = rb @ _support(second, rb.T @ -direction)
        return (x - y) / scale, (ca + cb + x + y) / 2

    points, midpoints = [], []
    for direction in (*ra.T, *-ra.T):
        point, midpoint = support(direction)
        points.append(point)
        midpoints.append(midpoint)
    if first.kind == "import":
        # The six axial extrema of an irregular hull may all lie on one
        # edge or face. Add extrema on missing axes before triangulation.
        for _ in range(2):
            axis = _missing_axis(points)
            if axis is None:
                break
            for direction in (axis, -axis):
                point, midpoint = support(direction)
                points.append(point)
                midpoints.append(midpoint)
    for _ in range(64):
        gap, direction, indices, weights = _nearest_facet(
            np.array(points), query)
        point, midpoint = support(direction)
        bound = (query - point) @ direction
        # The inner hull and its parallel supporting plane bracket the gap.
        if gap - bound <= 1e-9:
            break
        points.append(point)
        midpoints.append(midpoint)
    center = weights @ np.array(midpoints)[indices]
    return center, -direction, (0. if abs(gap) < 1e-9 else gap * scale)
