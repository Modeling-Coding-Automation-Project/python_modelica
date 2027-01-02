#pragma once

#include "cpp_spatial.hpp"
#include "cpp_triangle_bvh.hpp"
#include "cpp_triangle_convex.hpp"
#include "cpp_triangle_cylinder.hpp"

#include <pybind11/numpy.h>
#include <pybind11/stl.h>
#include <memory>
#include <tuple>

namespace pm::mesh {

using namespace pm::spatial;
namespace py = pybind11;

inline V quotient(V a, V b) {
    return {a[0] / b[0], a[1] / b[1], a[2] / b[2]};
}

// Map the ellipsoid to a unit sphere. Outside the projected face the
// nearest point belongs to a finite edge (including its endpoints).
inline Hit ellipsoid(const Tri &triangle, V center, const Rotation &axes, V half, bool road) {
    Tri scaled;
    for (int i = 0; i < 3; ++i)
        scaled[i] = quotient(inverse_rotate(axes, triangle[i] - center), half);
    V normal = cross(scaled[1] - scaled[0], scaled[2] - scaled[1]);
    normal = normal * (1. / std::sqrt(dot(normal, normal)));
    const double side = -dot(normal, scaled[0]);
    V point = normal * -side;
    bool outside = false;
    for (int i = 0; i < 3; ++i) {
        const V a = scaled[i], edge = scaled[(i + 1) % 3] - a;
        outside |= dot(cross(edge, point - a), normal) < 0.;
    }
    if (outside) {
        double best = std::numeric_limits<double>::infinity();
        for (int i = 0; i < 3; ++i) {
            const V a = scaled[i], edge = scaled[(i + 1) % 3] - a;
            const V q = a + edge * std::clamp(-dot(edge, a) / dot(edge, edge), 0., 1.);
            const double squared = dot(q, q);
            if (squared < best) {
                best = squared;
                point = q;
            }
        }
    }
    const double distance = std::sqrt(dot(point, point));
    const V unit = distance > 1e-14 ? point * (-1. / distance) : normal;
    const V gradient = rotate(axes, quotient(unit, half));
    const double length = std::sqrt(dot(gradient, gradient));
    double gap = (distance - 1.) / length;
    if (road && side < 0.)
        gap = std::max(0., gap);
    V offset = (point - unit) * .5;
    for (int i = 0; i < 3; ++i)
        offset[i] *= half[i];
    return {center + rotate(axes, offset), gradient * (1. / length), gap};
}

using Hits = std::vector<std::tuple<V, V, double>>;
struct SurfaceWork {
    Bvh::Overflow queue;
    Hits hits;
    std::vector<double> scores;
};

using TriangleArray = py::array_t<double, py::array::c_style | py::array::forcecast>;

class Surface {
    std::vector<Tri> triangles;
    bool road;
    Bvh tree;
    V origin, size;

    static std::vector<Tri> read(const TriangleArray &data) {
        if (data.ndim() != 3 || data.shape(1) != 3 || data.shape(2) != 3 || !data.size())
            throw py::value_error("Expected a nonempty array of triangles");
        std::vector<Tri> result(data.shape(0));
        const auto *p = data.data();
        for (auto &triangle : result)
            for (auto &vertex : triangle) {
                vertex = vec(p);
                p += 3;
            }
        return result;
    }

public:
    Surface(const TriangleArray &data, bool road) : triangles(read(data)), road(road), tree(triangles) {
        V low = triangles[0][0], high = low;
        for (const auto &triangle : triangles)
            for (const auto &vertex : triangle)
                for (int i = 0; i < 3; ++i) {
                    low[i] = std::min(low[i], vertex[i]);
                    high[i] = std::max(high[i], vertex[i]);
                }
        origin = (low + high) * .5;
        size = (high - low) * .5;
    }

    // A disk meeting a solid edge may cut the two adjoining faces at
    // once. Use their deepest common support, without summing seam forces.
    Hit cylinder_contact(V center, V axis, double radius, double half, bool forces_only,
                         Bvh::Overflow *queue = nullptr) const {
        V extent;
        for (int i = 0; i < 3; ++i)
            extent[i] = half * std::abs(axis[i]) + radius * std::sqrt(std::max(0., 1. - axis[i]*axis[i]));
        Hit best{{}, {}, forces_only ? 0. : std::numeric_limits<double>::infinity()};
        // Increasing both dimensions by g expands the box by at most sqrt(2)*g.
        tree.query(center - extent, center + extent, [&](int i) {
            const auto hit = cylinder_triangle(triangles[i], center, axis, radius, half);
            if (hit.gap < best.gap)
                best = hit;
            return best.gap * std::sqrt(2.);
        }, best.gap, queue);
        return best;
    }

private:
    double ellipsoid_contacts(V center, const Rotation &axes, V half, double limit, Hits &hits,
                              Bvh::Overflow *queue = nullptr) const {
        V extent{};
        for (int i = 0; i < 3; ++i) {
            for (int j = 0; j < 3; ++j) {
                const double d = axes[j][i] * half[j];
                extent[i] += d * d;
            }
            extent[i] = std::sqrt(extent[i]);
        }
        return tree.query(center - extent, center + extent, [&](int i) {
            const auto hit = ellipsoid(triangles[i], center, axes, half, road);
            if (hit.gap < 0.)
                hits.emplace_back(hit.point, hit.normal, hit.gap);
            return hit.gap;
        }, limit, queue);
    }

public:
    std::pair<double, Hits> sphere_contacts(V center, const Rotation &axes, double radius,
                                            bool forces_only) const {
        SurfaceWork work;
        const double gap = sphere_into(center, axes, radius, forces_only, work);
        return {gap, std::move(work.hits)};
    }

    // Match mesh_contact._patch for equal radii. After the deepest support,
    // only points above its tangent plane on a distinct face may contribute.
    double sphere_into(V center, const Rotation &axes, double radius, bool forces_only,
                       SurfaceWork &work) const {
        auto &hits = work.hits;
        hits.clear();
        const double limit = forces_only ? 0. : std::numeric_limits<double>::infinity();
        const double minimum = ellipsoid_contacts(center, axes, {radius, radius, radius},
                                                  limit, hits, &work.queue);
        if (hits.size() < 2)
            return minimum;
        V mean{};
        for (const auto &hit : hits)
            mean = mean + std::get<0>(hit);
        mean = mean * (1. / hits.size());

        // Score the deepest ties by distance from the mean, then by minimum
        // distance to any retained support. Rejected seams remain ineligible.
        auto &scores = work.scores;
        scores.clear();
        scores.reserve(hits.capacity());
        for (const auto &hit : hits) {
            const V d = std::get<0>(hit) - mean;
            scores.push_back(dot(d, d));
        }
        std::array<Hits::value_type, 4> patch;
        std::size_t count = 0;
        while (true) {
            double deepest = std::numeric_limits<double>::infinity();
            for (std::size_t j = 0; j < hits.size(); ++j)
                if (scores[j] >= 0.)
                    deepest = std::min(deepest, std::get<2>(hits[j]));
            std::size_t best = hits.size();
            for (std::size_t j = 0; j < hits.size(); ++j)
                if (scores[j] >= 0. && std::get<2>(hits[j]) <= deepest + 1e-12 &&
                    (best == hits.size() || scores[j] > scores[best]))
                    best = j;
            if (best == hits.size())
                break;
            patch[count++] = hits[best];
            const auto &[point, normal, gap] = hits[best];
            if (count == patch.size())
                break;
            for (std::size_t j = 0; j < hits.size(); ++j) {
                const auto &[p, n, depth] = hits[j];
                const V d = p - point;
                // For a sphere the surface point is 2p - center + radius*n.
                const V edge = d * 2. + (n - normal) * radius;
                const double dist = dot(d, d);
                if (dist <= 1e-20 || dot(edge, normal) <= 1e-10 || dot(n, normal) >= .999999)
                    scores[j] = -1.;
                else if (scores[j] >= 0.)
                    scores[j] = count == 1 ? dist : std::min(scores[j], dist);
            }
        }
        hits.assign(patch.begin(), patch.begin() + count);
        return minimum;
    }

    // All three paths traverse the hierarchy and run the narrow phase here.
    // No per-candidate callback or indexing of Python objects is needed.
    std::pair<double, Hits> query(V center, const Rotation &axes, V half,
                                  std::vector<V> vertices, const std::vector<Face> &faces,
                                  const Surface *other, bool forces_only) const {
        constexpr double infinity = std::numeric_limits<double>::infinity();
        double limit = forces_only ? 0. : infinity;
        Hits hits;
        auto record = [&](const Hit &hit) {
            if (hit.gap < 0.)
                hits.emplace_back(hit.point, hit.normal, hit.gap);
            return hit.gap;
        };
        auto solid = [&](const std::vector<V> &points, const std::vector<Face> &facets) {
            V low = points.front(), high = low;
            for (const auto &v : points)
                for (int i = 0; i < 3; ++i) {
                    low[i] = std::min(low[i], v[i]);
                    high[i] = std::max(high[i], v[i]);
                }
            return tree.query(low, high, [&](int i) {
                double gap = infinity;
                for (const auto &hit : convex_triangle(triangles[i], points, facets, road))
                    gap = std::min(gap, record(hit));
                return gap;
            }, limit);
        };

        if (other) {
            const V local = inverse_rotate(axes, origin - center);
            V extent{};
            for (int i = 0; i < 3; ++i)
                for (int j = 0; j < 3; ++j)
                    extent[i] += std::abs(axes[i][j]) * size[j];
            const std::vector<Face> sides{{0, 1, 2}, {0, 2, 1}};
            std::vector<V> points(3);
            limit = other->tree.query(local - extent, local + extent, [&](int j) {
                for (int i = 0; i < 3; ++i)
                    points[i] = center + rotate(axes, other->triangles[j][i]);
                limit = solid(points, sides);
                return limit;
            }, limit);
        } else if (!vertices.empty()) {
            if (faces.empty())
                throw std::invalid_argument("Missing convex faces");
            for (const auto &face : faces)
                for (int index : face)
                    if (index < 0 || static_cast<std::size_t>(index) >= vertices.size())
                        throw std::invalid_argument("Invalid convex face index");
            for (auto &v : vertices)
                v = center + rotate(axes, v);
            limit = solid(vertices, faces);
        } else {
            limit = ellipsoid_contacts(center, axes, half, limit, hits);
        }
        return {limit, std::move(hits)};
    }
};

inline void bind(py::module_ &m) {
    py::class_<Surface, std::shared_ptr<Surface>>(m, "ContactSurface", py::module_local())
        .def(py::init<const TriangleArray &, bool>())
        .def("cylinder_contact", [](const Surface &surface, V center, V axis, double radius,
                                    double half, bool forces_only) {
            const auto hit = surface.cylinder_contact(center, axis, radius, half, forces_only);
            return std::make_tuple(hit.point, hit.normal, hit.gap);
        }, py::call_guard<py::gil_scoped_release>())
        .def("sphere_contacts", &Surface::sphere_contacts, py::call_guard<py::gil_scoped_release>())
        .def("query", &Surface::query, py::call_guard<py::gil_scoped_release>());
}

} // namespace pm::mesh
