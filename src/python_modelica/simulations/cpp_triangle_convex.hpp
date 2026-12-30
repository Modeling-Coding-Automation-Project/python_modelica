#pragma once

#include "cpp_spatial.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <limits>
#include <vector>

namespace pm::mesh {

using V = std::array<double, 3>;
using Tri = std::array<V, 3>;
using Face = std::array<int, 3>;

struct Hit {
    V point, normal;
    double gap;
};

namespace convex_detail {
using namespace pm::spatial;

inline double norm(V v) {
    return std::sqrt(dot(v, v));
}

// Project onto one unit separating axis. Keep a positive gap for observations
// even when the nearest support lies outside the finite triangle.
inline void separate(const Tri &triangle, const std::vector<V> &vertices, V axis, Hit &best) {
    V bottom = vertices[0], top = vertices[0];
    double low = dot(bottom, axis), high = low;
    for (const auto &v : vertices) {
        const double d = dot(v, axis);
        if (d < low) {
            low = d;
            bottom = v;
        }
        if (d > high) {
            high = d;
            top = v;
        }
    }
    V a = triangle[0], b = triangle[0];
    double left = dot(a, axis), right = left;
    for (const auto &v : triangle) {
        const double d = dot(v, axis);
        if (d < left) {
            left = d;
            a = v;
        }
        if (d > right) {
            right = d;
            b = v;
        }
    }
    if (low - right > best.gap)
        best = {(bottom + b) * .5, axis, low - right};
    if (left - high > best.gap)
        best = {(top + a) * .5, axis * -1., left - high};
}

inline void separate_edges(const Tri &triangle, const Tri &edges, const Tri &inward,
                           const std::vector<V> &vertices, const std::vector<Face> &faces, Hit &best) {
    // Each edge occurs twice, in opposite directions on adjacent faces.
    for (const auto &face : faces) {
        for (int i = 0; i < 3; ++i) {
            const int a = face[i], b = face[(i + 1) % 3];
            if (a >= b)
                continue;
            V segment = vertices[b] - vertices[a];
            segment = segment * (1. / norm(segment));
            for (const auto &edge : edges) {
                const V axis = cross(segment, edge);
                const double length = norm(axis);
                if (length > 1e-12)
                    separate(triangle, vertices, axis * (1. / length), best);
            }
        }
    }
    if (vertices.size() == 3) {
        // Coplanar triangles also need the in-plane edge normals.
        for (const auto &axis : inward)
            separate(triangle, vertices, axis, best);
        const auto &face = faces.front();
        const auto &a = vertices[face[0]], &b = vertices[face[1]], &c = vertices[face[2]];
        V axis = cross(b - a, c - a);
        axis = axis * (1. / norm(axis));
        for (int i = 0; i < 3; ++i) {
            const V edge = vertices[face[(i + 1) % 3]] - vertices[face[i]];
            separate(triangle, vertices, cross(axis, edge) * (1. / norm(edge)), best);
        }
    }
}

inline void clip(std::vector<V> &polygon, std::vector<V> &scratch, V origin, V inward, double tol) {
    scratch.clear();
    V previous = polygon.back();
    double d = dot(previous - origin, inward);
    for (const auto &point : polygon) {
        const double e = dot(point - origin, inward);
        if (std::min(d, e) < -tol && std::max(d, e) > tol)
            scratch.push_back(previous + (point - previous) * (d / (d - e)));
        if (e >= -tol)
            scratch.push_back(point);
        previous = point;
        d = e;
    }
    polygon.swap(scratch);
}

} // namespace convex_detail

// Mesh-local triangle vs outward-triangulated solid. Only the surface normal
// carries load, so crossing an internal triangle edge adds no lateral force.
inline std::vector<Hit> convex_triangle(const Tri &input, const std::vector<V> &points,
                                        const std::vector<Face> &faces, bool road) {
    using namespace pm::spatial;
    using namespace convex_detail;
    const V origin = input[0];
    const Tri triangle{V{}, input[1] - origin, input[2] - origin};
    Tri edges{triangle[1], triangle[2] - triangle[1], origin - input[2]};
    V normal = cross(edges[0], edges[1]);
    const double size = norm(normal);
    if (size == 0.)
        return {};
    normal = normal * (1. / size);
    double scale = 0.;
    Tri inward;
    for (int i = 0; i < 3; ++i) {
        const double length = norm(edges[i]);
        scale = std::max(scale, length);
        edges[i] = edges[i] * (1. / length);
        inward[i] = cross(normal, edges[i]);
    }
    if (road && normal[2] < 0.)
        normal = normal * -1.;
    std::vector<V> vertices;
    vertices.reserve(points.size());
    V center{};
    for (const auto &point : points) {
        const auto v = point - origin;
        vertices.push_back(v);
        center = center + v;
        for (double x : v)
            scale = std::max(scale, std::abs(x));
    }
    const double tol = 64 * std::numeric_limits<double>::epsilon() * scale;
    center = center * (1. / vertices.size());
    double height = dot(center, normal);
    const bool behind = height < -tol;
    if (behind) {
        normal = normal * -1.;
        height = -height;
    }
    auto inside = [&](V point, double margin) {
        for (int i = 0; i < 3; ++i)
            if (dot(point - triangle[i], inward[i]) <= margin)
                return false;
        return true;
    };

    bool overlap = false;
    V lowest{};
    double gap = std::numeric_limits<double>::infinity();
    for (const auto &v : vertices) {
        const double d = dot(v, normal);
        // A center-to-vertex segment through the interior of the triangle
        // proves overlap, avoiding projections onto all the remaining axes.
        if (!overlap && d < -tol && height > tol)
            overlap = inside(center + (v - center) * (height / (height - d)), tol);
        if (d < gap) {
            gap = d;
            lowest = v;
        }
    }
    Hit best{lowest - normal * (.5 * gap), normal, gap};
    if (gap >= -tol && inside(lowest, -tol))
        return {{origin + best.point, normal, std::max(0., gap)}};

    std::vector<Face> visible;
    for (const auto &face : faces) {
        const auto &a = vertices[face[0]], &b = vertices[face[1]], &c = vertices[face[2]];
        V axis = cross(b - a, c - a);
        axis = axis * (1. / norm(axis));
        if (!overlap)
            separate(triangle, vertices, axis, best);
        if (dot(axis, normal) < -1e-12 &&
            std::min({dot(a, normal), dot(b, normal), dot(c, normal)}) < -tol)
            visible.push_back(face);
    }
    if (!overlap)
        separate_edges(triangle, edges, inward, vertices, faces, best);
    if (vertices.size() == 3) {
        // Clip a triangle only once, even if perpendicular to the target.
        visible = {faces.front()};
    }
    if (best.gap >= -tol)
        return {{origin + best.point, best.normal, std::max(0., best.gap)}};
    if (road && behind)
        return {{origin + lowest, normal, 0.}};

    // Clip incident faces against the triangle prism. A small triangle can
    // support a large face even if every vertex projects outside it.
    std::vector<Hit> hits;
    std::vector<V> polygon, scratch;
    for (const auto &face : visible) {
        polygon = {vertices[face[0]], vertices[face[1]], vertices[face[2]]};
        for (int i = 0; i < 3 && !polygon.empty(); ++i)
            clip(polygon, scratch, triangle[i], inward[i], tol);
        for (const auto &point : polygon) {
            const double d = dot(point, normal);
            if (d < -tol)
                hits.push_back({origin + point - normal * (.5 * d), normal, d});
        }
    }
    if (hits.empty())
        hits.push_back({origin + lowest, normal, 0.});
    return hits;
}

} // namespace pm::mesh
