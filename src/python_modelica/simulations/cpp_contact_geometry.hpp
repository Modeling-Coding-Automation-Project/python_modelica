#pragma once

#include <algorithm>

namespace pm::contact {

// A convex quadrilateral gains at most one vertex per clipping plane.
struct BoxFace {
    std::array<Vec3, 8> vertices;
    int count = 0;

    bool append(Vec3 point) {
        // Guard the geometric bound even if rounding breaks convexity.
        if (count == static_cast<int>(vertices.size()))
            return false;
        vertices[count++] = point;
        return true;
    }

    bool clip(int axis, int sign, double limit, double tol) {
        auto previous = vertices[count - 1];
        double d = sign * previous[axis] - limit;
        BoxFace clipped;
        for (int i = 0; i < count; ++i) {
            const auto &point = vertices[i];
            const double e = sign * point[axis] - limit;
            // Avoid duplicating a vertex that already lies on the plane.
            if (std::min(d, e) < -tol && std::max(d, e) > tol) {
                if (!clipped.append(previous + (point - previous) * (d / (d - e))))
                    return false;
            }
            if (e <= tol && !clipped.append(point))
                return false;
            previous = point;
            d = e;
        }
        count = clipped.count;
        std::copy_n(clipped.vertices.begin(), count, vertices.begin());
        return count > 0;
    }

    // Retain the widest four-point support containing a deepest point.
    // Extra corners introduced by clipping must not add extra springs.
    std::array<int, 4> support_quad(const std::array<double, 8> &gaps, Vec3 outward, double tol) const {
        std::array<int, 4> indices{0, 1, 2, 3};
        if (count <= 4)
            return indices;
        const double deepest = *std::min_element(gaps.begin(), gaps.begin() + count);
        double best = -1.;
        for (int i = 0; i < count - 3; ++i)
            for (int j = i + 1; j < count - 2; ++j)
                for (int k = j + 1; k < count - 1; ++k)
                    for (int l = k + 1; l < count; ++l) {
                        if (std::min({gaps[i], gaps[j], gaps[k], gaps[l]}) > deepest + tol)
                            continue;
                        const auto area = cross(vertices[k] - vertices[i], vertices[l] - vertices[j]);
                        const double projected = std::abs(dot(area, outward));
                        if (projected > best) {
                            best = projected;
                            indices = {i, j, k, l};
                        }
                    }
        return indices;
    }
};

inline bool partial_box_face(const Pair &pair, const Pose &a, const Pose &b, Vec3 ca, Vec3 cb,
                             bool forces_only, Patch &patch) {
    const auto delta = ca - cb;
    const auto &ha = pair.a.half, &hb = pair.b.half;
    const double tol = 1e-12 * std::max({ha[0], ha[1], ha[2], hb[0], hb[1], hb[2]});
    auto extent = [](Vec3 d, const Rotation &r, Vec3 h) {
        const auto local = inverse_rotate(r, d);
        return std::abs(local[0]) * h[0] + std::abs(local[1]) * h[1] + std::abs(local[2]) * h[2];
    };
    auto gap = [&](Vec3 d) {
        return std::abs(dot(d, delta)) - extent(d, a.axes, ha) - extent(d, b.axes, hb);
    };

    // Test the six faces first, preferring B in a tie. For an edge-edge
    // normal or an exact distance across a gap, use the convex solver.
    double best = -std::numeric_limits<double>::infinity();
    int face = 0;
    for (int i = 0; i < 6; ++i) {
        const double distance = gap(i < 3 ? b.axes[i] : a.axes[i - 3]);
        if (distance > best) {
            best = distance;
            face = i;
        }
    }
    patch.count = 0;
    if (best >= 0.)
        return forces_only;
    for (const auto &u : a.axes)
        for (const auto &v : b.axes) {
            const auto d = cross(u, v);
            if (gap(d) > best * length(d) + tol)
                return false;
        }

    const bool swap = face >= 3;
    const int axis = face % 3;
    const auto &reference = swap ? a.axes : b.axes, &incident = swap ? b.axes : a.axes;
    const auto &bounds = swap ? ha : hb, &half = swap ? hb : ha;
    const auto origin = swap ? ca : cb;
    const auto offset = (swap ? cb : ca) - origin;
    const auto normal = reference[axis] * std::copysign(1., dot(reference[axis], delta));
    const auto outward = swap ? normal * -1. : normal;

    // Clip the most opposed face in reference coordinates. Visit the two
    // free axes in the same cyclic corner order as _partial_box_face.
    const auto local = inverse_rotate(incident, outward);
    int side = 0;
    for (int i = 1; i < 3; ++i)
        if (std::abs(local[i]) > std::abs(local[side]))
            side = i;
    BoxFace polygon;
    for (int corner : {0, 1, 3, 2}) {
        Vec3 point;
        int bit = 2;
        for (int i = 0; i < 3; ++i) {
            if (i == side)
                point[i] = -std::copysign(half[i], local[i]);
            else {
                point[i] = (corner & bit) ? half[i] : -half[i];
                bit >>= 1;
            }
        }
        polygon.append(inverse_rotate(reference, rotate(incident, point) + offset));
    }
    for (int i = 0; i < 3; ++i)
        if (i != axis)
            for (int sign : {-1, 1})
                if (!polygon.clip(i, sign, bounds[i], tol))
                    return false;

    std::array<double, 8> gaps;
    int active = 0;
    for (int i = 0; i < polygon.count; ++i) {
        const auto point = rotate(reference, polygon.vertices[i]);
        const double separation = dot(point, outward) - bounds[axis];
        if (separation < 0.) {
            polygon.vertices[active] = point;
            gaps[active++] = separation;
        }
    }
    if (!active)
        return false;
    polygon.count = active;
    const auto indices = polygon.support_quad(gaps, outward, tol);
    patch.count = std::min(active, 4);
    for (int i = 0; i < patch.count; ++i) {
        const int j = indices[i];
        const auto common = origin + polygon.vertices[j] - outward * (.5 * gaps[j]);
        patch.points[i] = {common, gaps[j], normal};
    }
    return true;
}

// In the plane through the axes, parallel circular cylinders are rectangles.
inline void parallel_cylinders(const Pair &pair, const Pose &a, const Pose &, Vec3 ca, Vec3 cb,
                               Patch &patch) {
    const auto &ha = pair.a.half, &hb = pair.b.half;
    const auto delta = cb - ca, axis = a.axes[2];
    const double height = dot(delta, axis), axial = std::abs(height);
    const auto radial = delta - axis * height;
    const double distance = length(radial);
    const auto side = distance > 0. ? radial * (1. / distance) : a.axes[0];
    const auto end = height >= 0. ? axis : axis * -1.;
    const double dr = distance - ha[0] - hb[0], dz = axial - ha[2] - hb[2];
    const double outside = std::hypot(std::max(0., dr), std::max(0., dz));
    const bool rim = dr >= dz;
    const double gap = outside > 0. ? outside : std::max(dr, dz);
    const auto normal = outside > 0. ? (side * std::max(0., dr) + end * std::max(0., dz)) * (-1. / gap)
                                     : (rim ? side : end) * -1.;
    // Use the midpoint of the overlap along the tangent and the midpoint
    // between opposing surfaces along the separating direction.
    auto overlap = [](double x, double u, double v) {
        return .5 * (std::max(-u, x - v) + std::min(u, x + v));
    };
    const double r = rim ? .5 * (ha[0] + distance - hb[0]) : overlap(distance, ha[0], hb[0]);
    const double z = rim ? overlap(axial, ha[2], hb[2]) : .5 * (ha[2] + axial - hb[2]);
    patch.count = 1;
    patch.points[0] = {ca + (side * r + end * z), gap, normal};
}

// Q = R diag(h²) Rᵀ maps the contact normal to an unscaled support vector.
inline std::array<Vec3, 3> ellipsoid_matrix(const Rotation &axes, Vec3 half) {
    std::array<Vec3, 3> q;
    for (int i = 0; i < 3; ++i) {
        Vec3 row;
        for (int j = 0; j < 3; ++j)
            row[j] = axes[j][i] * (half[j] * half[j]);
        q[i] = rotate(axes, row);
    }
    return q;
}

inline bool ellipsoids(const Pair &pair, const Pose &a, const Pose &b, Vec3 ca, Vec3 cb, Patch &patch) {
    const auto delta = ca - cb;
    const double distance = length(delta);
    if (distance == 0.)
        return false;
    auto normal = delta * (1. / distance);
    const auto qa = ellipsoid_matrix(a.axes, pair.a.half), qb = ellipsoid_matrix(b.axes, pair.b.half);
    auto min_radius = [](Vec3 half) {
        const auto [lo, hi] = std::minmax_element(half.begin(), half.end());
        return *lo * *lo / *hi;
    };
    const double radius = min_radius(pair.a.half) + min_radius(pair.b.half);
    // Newton iterations seek a common normal, correcting only in its tangent
    // plane. Deep overlaps and ill-conditioned solves use the convex hull.
    for (int iteration = 0; iteration < 10; ++iteration) {
        auto x = inverse_rotate(qa, normal), y = inverse_rotate(qb, normal);
        const double da = std::sqrt(dot(x, normal)), db = std::sqrt(dot(y, normal));
        if (!(da > 0. && db > 0.))
            return false;
        x = x * (1. / da);
        y = y * (1. / db);
        const auto separation = delta - x - y;
        const double gap = dot(separation, normal);
        if (gap <= -radius)
            return false;
        const auto tangent = separation - normal * gap;
        if (length(tangent) < 1e-12 * (da + db)) {
            patch.count = 1;
            patch.points[0] = {(ca + cb - x + y) * .5, gap, normal};
            return true;
        }
        double jac[9];
        for (int i = 0; i < 3; ++i)
            for (int j = 0; j < 3; ++j)
                jac[3 * i + j] = (qa[i][j] - x[i] * x[j]) / da + (qb[i][j] - y[i] * y[j]) / db
                                 + (i == j ? gap : 0.) + (da + db) * normal[i] * normal[j];
        Dense<3, 3> matrix;
        Dense<3, 1> rhs;
        constexpr auto rows = std::make_index_sequence<3>{};
        detail::load(matrix, jac, rows);
        detail::load(rhs, tangent.data(), rows);
        detail::LU<Dense<3, 3>> lu;
        lu.set_division_min(std::numeric_limits<double>::denorm_min());
        const auto step = lu.solve_refined<1, long double>(matrix, rhs);
        if (!lu.is_valid())
            return false;
        Vec3 correction;
        detail::store(step, correction.data(), rows);
        normal = normal + correction;
        normal = normal * (1. / length(normal));
    }
    return false;
}

} // namespace pm::contact
