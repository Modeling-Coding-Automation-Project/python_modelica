"""Circular cylinder against a finite triangle, independent of wheel spin."""

from math import copysign, inf, sqrt

import numpy as np


def cylinder_triangle(triangle, center, axis, radius, half_length):
    """Find the first triangle point touched as both cylinder dimensions grow.

    At point p relative to the centre the required increment is the larger
    of the radial and axial clearances. A negative minimum gives penetration.
    Return the common point, unit normal toward the cylinder and signed gap.
    """
    corners = np.asarray(triangle, dtype=float) - center
    edges = corners[[1, 2, 0]] - corners
    plane = np.cross(edges[0], corners[2] - corners[0])
    normal = axis
    length = sqrt(plane @ plane)
    if length:
        plane /= length
        height = -plane @ corners[0]
        normal = plane if height >= 0 else -plane
        height = abs(height)
        nz = normal @ axis
        radial = normal - nz * axis
        nr = sqrt(radial @ radial)
        gap = (height - radius * nr - half_length * abs(nz)) / (nr + abs(nz))

        # The supporting plane can intersect the limiting disk or segment
        # when one dimension has already shrunk to zero.
        if gap < -min(radius, half_length):
            gap = -min(radius, half_length)
            if radius > half_length and nr > 0:
                point = -height * radial / (nr * nr)
            elif nz:
                point = -height * axis / nz
            else:
                point = np.zeros(3)
        else:
            point = np.zeros(3)
            if nr > 1e-12:
                point -= (radius + gap) * radial / nr
            if abs(nz) > 1e-12:
                point -= copysign(half_length + gap, nz) * axis
        if np.all(np.cross(edges, point - corners) @ plane >= -1e-12):
            return center + point + .5 * gap * normal, normal, gap

    best = inf
    face_normal = normal
    for start, edge in zip(corners, edges):
        z0, dz = start @ axis, edge @ axis
        r0, dr = start - z0 * axis, edge - dz * axis
        rr, rd, dd = r0 @ r0, r0 @ dr, dr @ dr
        # Edge minima are endpoints, extrema of either clearance, or a
        # switch between them. Squaring the switch equation gives a quadratic.
        candidates = [0.]
        if dd:
            candidates.append(-rd / dd)
        if dz:
            candidates.append(-z0 / dz)
        a = dd - dz * dz
        for sign in (-1., 1.):
            offset = radius - half_length + sign * z0
            b = rd - offset * sign * dz
            c = rr - offset * offset
            if abs(a) <= 1e-14 * (edge @ edge):
                roots = (-.5 * c / b,) if b else ()
            elif (disc := b * b - a * c) >= 0:
                root = sqrt(disc)
                roots = ((-b - root) / a, (-b + root) / a)
            else:
                continue
            for t in roots:
                if sign * (z0 + t * dz) >= 0 and offset + sign * t * dz >= 0:
                    candidates.append(t)

        for t in candidates:
            if not 0 <= t <= 1:
                continue
            z = z0 + t * dz
            radial = r0 + t * dr
            distance = sqrt(radial @ radial)
            side, cap = distance - radius, abs(z) - half_length
            gap = max(side, cap)
            if gap >= best:
                continue
            best = gap
            point = start + t * edge
            end = axis if z < 0 else -axis
            rim = -radial / distance if distance > 1e-12 else face_normal
            normal = end if cap >= side else rim
            if abs(side - cap) <= 1e-12:
                # At a rim crossing choose the normal perpendicular to the edge.
                u, v = rim @ edge, end @ edge
                if u * v <= 0 and abs(u) + abs(v) > 1e-12:
                    normal = abs(v) * rim + abs(u) * end
                    normal /= sqrt(normal @ normal)
    return center + point + .5 * best * normal, normal, best
