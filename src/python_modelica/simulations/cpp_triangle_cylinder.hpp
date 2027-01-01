#pragma once

#include "cpp_triangle_convex.hpp"

namespace pm::mesh {

// Minimum offset at which a coaxial cylinder of radius r+g and half-length
// h+g touches the triangle. Negative g is the deepest signed distance inside
// the disk. The construction uses the axis only and is invariant under spin.
inline Hit cylinder_triangle(const Tri &triangle, V center, V axis, double r, double h) {
    using namespace pm::spatial;
    using convex_detail::norm;
    const Tri v{triangle[0] - center, triangle[1] - center, triangle[2] - center};
    V face = cross(v[1] - v[0], v[2] - v[0]);
    const double area = norm(face);
    face = area > 0. ? face * (1. / area) : axis;
    const double side = dot(v[0], face);
    const V n = side > 0 ? face * -1. : face;
    const double height = std::abs(side), nz = dot(n, axis);
    const V radial = n - axis * nz;
    const double nr = norm(radial);
    const double offset = (height - r * nr - h * std::abs(nz)) / (nr + std::abs(nz));
    const double floor = -std::min(r, h);
    V p{};
    if (offset < floor) {
        // One dimension collapses before the supporting plane is reached.
        if (h < r && nr > 0.)
            p = radial * (-height / (nr * nr));
        else if (nz != 0.)
            p = axis * (-height / nz);
    } else {
        if (nr > 1e-12)
            p = radial * (-(r + offset) / nr);
        if (std::abs(nz) > 1e-12)
            p = p - axis * std::copysign(h + offset, nz);
    }
    bool inside = area > 0.;
    for (int i = 0; i < 3; ++i)
        inside &= dot(cross(v[(i + 1) % 3] - v[i], p - v[i]), face) >= -1e-12;
    if (inside) {
        const double gap = std::max(offset, floor);
        return {center + p + n * (.5 * gap), n, gap};
    }

    // On an edge the maximum of the radial and axial clearances can
    // attain its minimum at an endpoint, a stationary point or a tie.
    Hit best{{}, {}, std::numeric_limits<double>::infinity()};
    for (int i = 0; i < 3; ++i) {
        const V a = v[i], edge = v[(i + 1) % 3] - a;
        const double z = dot(a, axis), dz = dot(edge, axis);
        const V u = a - axis * z, du = edge - axis * dz;
        const double l2 = dot(du, du), proj = dot(u, du);
        auto consider = [&](double t) {
            if (t < 0. || t > 1.)
                return;
            const double y = z + t * dz, end = std::abs(y) - h;
            if (end >= best.gap)
                return;
            const V d = u + du * t;
            const double length = norm(d), rim = length - r;
            if (rim >= best.gap)
                return;
            const V cap = axis * (y < 0 ? 1. : -1.);
            const V wall = length > 1e-12 ? d * (-1. / length) : n;
            V direction = end >= rim ? cap : wall;
            if (std::abs(rim - end) <= 1e-12) {
                // A normal on the circular rim is in the cone between the
                // cap and wall normals and perpendicular to the edge.
                const double s = dot(wall, edge), e = dot(cap, edge);
                if (s * e <= 0. && std::abs(e) + std::abs(s) > 1e-12) {
                    const V blend = wall * std::abs(e) + cap * std::abs(s);
                    direction = blend * (1. / norm(blend));
                }
            }
            const double gap = std::max(end, rim);
            best = {center + a + edge * t + direction * (.5 * gap), direction, gap};
        };
        consider(0.);
        if (l2 > 0.)
            consider(-proj / l2);
        if (dz != 0.)
            consider(-z / dz);
        for (double sign : {-1., 1.}) {
            const double w = r - h + sign * z;
            const double A = l2 - dz * dz, B = proj - w * sign * dz, C = dot(u, u) - w * w;
            auto root = [&](double t) {
                if (sign * (z + t * dz) >= 0. && w + sign * t * dz >= 0.)
                    consider(t);
            };
            if (std::abs(A) <= 1e-14 * dot(edge, edge)) {
                if (B != 0.)
                    root(-.5 * C / B);
            } else if (const double disc = B * B - A * C; disc >= 0.) {
                const double delta = std::sqrt(disc);
                root((-B - delta) / A);
                root((-B + delta) / A);
            }
        }
    }
    return best;
}

} // namespace pm::mesh
