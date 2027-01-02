#pragma once

#include "cpp_matrix.hpp"
#include "cpp_spatial.hpp"
#include "cpp_triangle_bvh.hpp"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <limits>
#include <map>
#include <stdexcept>
#include <tuple>
#include <vector>

namespace pm::tire {

using namespace pm::spatial;

// A road is immutable and shared by all its tires. The XY grid handles
// stacked decks. Outside the road a BVH finds the nearest finite edge.
class Road {
    struct Vertex {
        Vec3 p, normal;
    };
    struct Face {
        int a, b, c;
        double bx, by, cx, cy;
    };
    using Edge = std::pair<int, int>;
    using Cell = std::pair<std::int64_t, std::int64_t>;

    std::vector<Vertex> vertices;
    std::vector<Face> faces;
    std::vector<Edge> edges;
    mesh::Bvh boundary{{}};
    double scale;
    std::map<Cell, std::vector<int>> cells;

    std::int64_t cell(double x) const {
        if (!std::isfinite(x))
            throw std::domain_error("Non-finite road position");
        // Far-off points may lie beyond the range of an integer grid.
        return static_cast<std::int64_t>(std::clamp(std::floor(x * scale), -0x1p62, 0x1p62));
    }

    static Vec3 unit(Vec3 v) {
        const double length = std::hypot(v[0], v[1], v[2]);
        return {v[0]/length, v[1]/length, v[2]/length};
    }

    Vertex nearest(double x, double y, mesh::Bvh::Overflow *queue) const {
        const Vec3 point{x, y, 0.};
        double best = std::numeric_limits<double>::infinity();
        Vertex result{};
        boundary.query(point, point, [&](int i) {
            const auto &[a, b] = edges[i];
            const auto &p = vertices[a], &q = vertices[b];
            const Vec3 d = q.p - p.p;
            const double t = std::clamp(((x-p.p[0])*d[0] + (y-p.p[1])*d[1]) /
                                        (d[0]*d[0] + d[1]*d[1]), 0., 1.);
            const Vec3 hit = p.p + d*t;
            const double distance = std::hypot(hit[0]-x, hit[1]-y);
            if (distance < best) {
                best = distance;
                result = {hit, p.normal + (q.normal - p.normal)*t};
            }
            return best;
        }, best, queue);
        result.normal = unit(result.normal);
        return result;
    }

    Vertex sample(double x, double y, double z, mesh::Bvh::Overflow *queue) const {
        const auto found = cells.find({cell(x), cell(y)});
        if (found == cells.end())
            return nearest(x, y, queue);
        Vertex result{};
        bool have = false;
        for (const int i : found->second) {
            const auto &f = faces[i];
            const auto &a = vertices[f.a], &b = vertices[f.b], &c = vertices[f.c];
            const double dx = x-a.p[0], dy = y-a.p[1];
            const double u = f.bx*dx + f.by*dy, v = f.cx*dx + f.cy*dy, w = 1.-u-v;
            if (std::min({u, v, w}) < -1e-9)
                continue;
            // Prefer a deck below the hub at overpasses, then the nearest one.
            const double h = w*a.p[2] + u*b.p[2] + v*c.p[2], prior = result.p[2];
            if (!have || std::make_pair(h > z, std::abs(z-h)) < std::make_pair(prior > z, std::abs(z-prior))) {
                have = true;
                result = {{x, y, h}, unit(a.normal*w + b.normal*u + c.normal*v)};
            }
        }
        return have ? result : nearest(x, y, queue);
    }

public:
    using Faces = pybind11::array_t<std::int64_t, pybind11::array::c_style | pybind11::array::forcecast>;

    Road(const Array &points, const Faces &indices) {
        if (points.ndim() != 2 || points.shape(1) != 6 || !points.size() ||
            indices.ndim() != 2 || indices.shape(1) != 3 || !indices.size() ||
            indices.size() > std::numeric_limits<int>::max()/2 || points.shape(0) > std::numeric_limits<int>::max())
            throw pybind11::value_error("Invalid road vertex or triangle array");
        vertices.reserve(points.shape(0));
        for (pybind11::ssize_t i = 0; i < points.shape(0); ++i) {
            const auto p = points.data(i, 0);
            if (!std::all_of(p, p+6, [](double x) { return std::isfinite(x); }) || p[5] <= 0.)
                throw pybind11::value_error("Invalid road vertex or normal");
            vertices.push_back({vec(p), vec(p+3)});
        }

        std::map<Edge, int> counts;
        std::vector<std::array<double, 4>> bounds;
        double sum = 0.;
        for (int i = 0; i < indices.shape(0); ++i) {
            const auto p = indices.data(i, 0);
            for (int j = 0; j < 3; ++j) {
                if (p[j] < 0 || p[j] >= points.shape(0))
                    throw pybind11::value_error("Invalid road triangle index");
            }
            const int a = int(p[0]), b = int(p[1]), c = int(p[2]);
            const Vec3 A = vertices[a].p, B = vertices[b].p, C = vertices[c].p;
            const Vec3 ab = B-A, ac = C-A;
            const double det = ab[0]*ac[1] - ab[1]*ac[0];
            if (det == 0. || !std::isfinite(det))
                throw pybind11::value_error("Invalid projected road triangle");
            faces.push_back({a, b, c, ac[1]/det, -ac[0]/det, -ab[1]/det, ab[0]/det});
            const auto [x0, x1] = std::minmax({A[0], B[0], C[0]});
            const auto [y0, y1] = std::minmax({A[1], B[1], C[1]});
            bounds.push_back({x0, y0, x1, y1});
            sum += (x1-x0)*(x1-x0) + (y1-y0)*(y1-y0);
            ++counts[std::minmax(a, b)];
            ++counts[std::minmax(b, c)];
            ++counts[std::minmax(c, a)];
        }
        scale = 4. / std::sqrt(sum / faces.size());
        if (!(scale > 0.) || !std::isfinite(scale))
            throw pybind11::value_error("Invalid road grid scale");
        for (int i = 0; i < int(bounds.size()); ++i) {
            const auto [x0, y0, x1, y1] = bounds[i];
            const auto last_x = cell(x1), last_y = cell(y1);
            for (auto x = cell(x0); x <= last_x; ++x)
                for (auto y = cell(y0); y <= last_y; ++y)
                    cells[{x, y}].push_back(i);
        }

        // Match RoadMesh._boundary. Ignore seams unless the mesh has no
        // boundary, then use every edge. Flatten to XY for distance queries.
        const bool open = std::any_of(counts.begin(), counts.end(), [](const auto &item) { return item.second == 1; });
        std::vector<mesh::Tri> segments;
        for (const auto &[edge, count] : counts) {
            if (open && count != 1)
                continue;
            auto a = vertices[edge.first].p, b = vertices[edge.second].p;
            a[2] = b[2] = 0.;
            segments.push_back({a, b, b});
            edges.push_back(edge);
        }
        boundary = mesh::Bvh(segments);
    }

    std::tuple<double, Rotation, double> contact(Vec3 position, Vec3 axle, double radius,
                                                 mesh::Bvh::Overflow *queue) const {
        const auto [x, y, z] = position;
        auto patch = sample(x, y, z, queue);
        double distance = dot(position - patch.p, patch.normal);
        double qx = x, qy = y;
        // Project the road normal into the wheel plane, then sample at the
        // loaded radius so camber or bank can carry the patch past the edge.
        const double tilt = dot(axle, patch.normal);
        const double horizontal = 1. - tilt*tilt;
        if (horizontal > 1e-12) {
            const double length = std::min(radius/std::sqrt(horizontal), std::max(distance, 0.)/horizontal);
            qx -= length*(patch.normal[0] - tilt*axle[0]);
            qy -= length*(patch.normal[1] - tilt*axle[1]);
            patch = sample(qx, qy, z, queue);
            distance = dot(position - patch.p, patch.normal);
        }
        const double edge = std::hypot(patch.p[0]-qx, patch.p[1]-qy);
        const auto [nx, ny, nz] = patch.normal;
        const double length = std::hypot(nx, nz), c = nz/length, s = nx/length;
        const Rotation tangent{{{c, 0., -s}, {-s*ny, length, -c*ny}, patch.normal}};
        return {distance, tangent, edge};
    }
};

} // namespace pm::tire
