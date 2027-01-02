#pragma once

// Included by cpp_contact.hpp after the common shape support functions.
#include <algorithm>
#include <array>
#include <cmath>
#include <limits>
#include <vector>

namespace pm::contact::convex {

struct Vertex {
    Vec3 p, midpoint; // A minus B, and the common point of the original witnesses
};

struct Face {
    std::array<int, 3> indices;
    Vec3 normal;
    double area2;
};

struct Closest {
    Vec3 midpoint, direction;
    double gap;
};

inline bool interpolate(const Vertex &a, const Vertex &b, const Vertex &c,
                        Vec3 target, Vec3 normal, double area2, Vec3 &point) {
    const double u = dot(cross(target - a.p, c.p - a.p), normal) / area2;
    const double v = dot(cross(b.p - a.p, target - a.p), normal) / area2;
    const double w = 1 - u - v;
    if (std::min({u, v, w}) < -1e-10)
        return false;
    point = a.midpoint * w + b.midpoint * u + c.midpoint * v;
    return true;
}

// Incrementally refine the inner support hull. Only facets visible from a
// new extremum change, so the other faces and normals survive each iteration.
class Hull {
    std::vector<Face> faces;
    std::vector<std::array<int, 2>> horizon;
    Vec3 inside{};

    bool triangle(int i, int j, int k) {
        // Take the cross product at the vertex opposite the longest side.
        // On slender triangles this avoids subtracting near-parallel long
        // edges, which can give inconsistent normals on a flat surface.
        auto squared = [](Vec3 d) { return dot(d, d); };
        const double ij = squared(vertices[i].p - vertices[j].p);
        const double jk = squared(vertices[j].p - vertices[k].p);
        const double ki = squared(vertices[k].p - vertices[i].p);
        if (ij > jk && ij >= ki)
            std::swap(i, k);
        else if (ki > jk)
            std::swap(i, j);
        const Vec3 a = vertices[i].p;
        Vec3 n = cross(vertices[j].p - a, vertices[k].p - a);
        const double area2 = length(n);
        if (!(area2 > 0))
            return false;
        n = n * (1 / area2);
        if (dot(n, inside - a) > 0) {
            std::swap(j, k);
            n = n * -1;
        }
        faces.push_back({{i, j, k}, n, area2});
        return true;
    }

    void edge(int i, int j) {
        // The two occurrences of every internal edge have opposite winding.
        auto it = std::find(horizon.begin(), horizon.end(), std::array<int, 2>{j, i});
        if (it == horizon.end()) {
            horizon.push_back({i, j});
        } else {
            *it = horizon.back();
            horizon.pop_back();
        }
    }

    double gap(const Face &face, Vec3 query) const {
        return dot(face.normal, query - vertices[face.indices[0]].p);
    }

public:
    std::vector<Vertex> vertices;

    // At most six axial supports, two extra per seed attempt, and one per
    // refinement. A triangulated convex polyhedron has at most 2V-4 faces.
    static constexpr int refinements = 64;
    static constexpr int max_vertices = 6 + 3*2 + refinements;

    void prepare() {
        vertices.reserve(max_vertices);
        faces.reserve(2 * max_vertices - 4);
        horizon.reserve(3 * max_vertices - 6);
    }

    bool insert(int index) {
        horizon.clear();
        auto end = std::remove_if(faces.begin(), faces.end(), [&](const Face &face) {
            if (gap(face, vertices[index].p) <= 1e-14)
                return false;
            const auto [i, j, k] = face.indices;
            edge(i, j);
            edge(j, k);
            edge(k, i);
            return true;
        });
        if (end == faces.end())
            return true; // Duplicate or interior support.
        faces.erase(end, faces.end());
        for (auto [i, j] : horizon)
            if (!triangle(i, j, index))
                return false;
        return horizon.size() >= 3;
    }

    template<class Support>
    bool initialize(const Rotation &axes, const Support &sample) {
        vertices.clear();
        faces.clear();
        horizon.clear();
        for (double sign : {1., -1.})
            for (Vec3 axis : axes)
                vertices.push_back(sample(axis * sign));

        // A slender imported shape can have just two distinct axial
        // extrema. Sample the missing directions to span a tetrahedron.
        const Vec3 a = vertices[0].p;
        auto farthest = [&](auto measure) {
            int best = 0;
            double maximum = 0;
            for (int i = 1; i < static_cast<int>(vertices.size()); ++i) {
                const double d = measure(vertices[i].p - a);
                if (d > maximum) {
                    best = i;
                    maximum = d;
                }
            }
            return best;
        };
        const int b = farthest([](Vec3 d) { return dot(d, d); });
        if (!b)
            return false;
        const Vec3 line = vertices[b].p - a;
        for (int attempt = 0; attempt < 3; ++attempt) {
            const int c = farthest([&](Vec3 d) { return length(cross(line, d)); });
            Vec3 n = cross(line, vertices[c].p - a);
            if (length(n) <= 1e-12 * dot(line, line)) {
                const Vec3 axis = *std::min_element(axes.begin(), axes.end(), [&](Vec3 x, Vec3 y) {
                    return std::abs(dot(x, line)) < std::abs(dot(y, line));
                });
                n = cross(line, axis);
            } else {
                const int d = farthest([&](Vec3 p) { return std::abs(dot(n, p)); });
                if (std::abs(dot(n, vertices[d].p - a)) > 1e-12 * length(n) * length(line)) {
                    inside = (a + vertices[b].p + vertices[c].p + vertices[d].p) * .25;
                    if (!triangle(0, b, c) || !triangle(0, b, d) ||
                        !triangle(0, c, d) || !triangle(b, c, d))
                        return false;
                    for (int i = 1; i < static_cast<int>(vertices.size()); ++i)
                        if (i != b && i != c && i != d && !insert(i))
                            return false;
                    return true;
                }
            }
            n = n * (1 / length(n));
            vertices.push_back(sample(n));
            vertices.push_back(sample(n * -1));
        }
        return false;
    }

    Closest nearest(Vec3 query) const {
        double best = -std::numeric_limits<double>::infinity();
        Vec3 normal{};
        for (const Face &face : faces) {
            const double g = gap(face, query);
            if (g > best) {
                best = g;
                normal = face.normal;
            }
        }
        // For an interior query find the nearest *projectable* face.
        // With two thin nearly coplanar facets, roundoff can put the
        // highest plane just outside its triangle. That must not turn
        // penetration into a positive distance to one of its edges.
        Closest interior{{}, normal, -std::numeric_limits<double>::infinity()};
        for (const Face &face : faces) {
            const double g = gap(face, query);
            if (best < 0 ? g <= interior.gap : g < best - 1e-13)
                continue;
            const auto [i, j, k] = face.indices;
            Vec3 point;
            if (interpolate(vertices[i], vertices[j], vertices[k], query - face.normal * g,
                            face.normal, face.area2, point)) {
                interior = {point, face.normal, g};
                if (g >= best - 1e-13)
                    return interior;
            }
        }
        if (best < 0)
            return interior;

        // Outside the hull the closest feature can be an edge or vertex.
        // Interpolate its two witnesses with the same segment coordinate.
        Closest result{{}, normal, std::numeric_limits<double>::infinity()};
        for (const Face &face : faces) {
            if (gap(face, query) < 0)
                continue;
            for (int i = 0; i < 3; ++i) {
                const auto &a = vertices[face.indices[i]];
                const auto &b = vertices[face.indices[(i + 1) % 3]];
                const Vec3 d = b.p - a.p;
                const double t = std::clamp(dot(query - a.p, d) / dot(d, d), 0., 1.);
                const Vec3 delta = query - (a.p + d * t);
                const double distance = length(delta);
                if (distance < result.gap) {
                    const Vec3 midpoint = a.midpoint * (1 - t) + b.midpoint * t;
                    if (distance <= 1e-14)
                        return {midpoint, normal, 0};
                    result = {midpoint, delta * (1 / distance), distance};
                }
            }
        }
        return result;
    }

    // A flat contact can retain a non-extreme axial support inside its
    // polygon. Using that vertex would place the reaction at a corner of
    // two centered cubes. Prefer the widest triangle spanning the target.
    Vec3 face_point(Vec3 point, Vec3 normal, Vec3 target) const {
        std::array<const Vertex *, max_vertices> flat;
        std::size_t count = 0;
        for (const Vertex &v : vertices)
            if (std::abs(dot(v.p - target, normal)) <= 1e-13)
                flat[count++] = &v;
        if (count < 4)
            return point;
        double best = 0;
        for (std::size_t i = 0; i < count; ++i)
            for (std::size_t j = 0; j < i; ++j)
                for (std::size_t k = 0; k < j; ++k) {
                    const auto &a = *flat[i], &b = *flat[j], &c = *flat[k];
                    const double area = dot(cross(b.p - a.p, c.p - a.p), normal);
                    if (std::abs(area) > best && interpolate(a, b, c, target, normal, area, point))
                        best = std::abs(area);
                }
        return point;
    }
};

} // namespace pm::contact::convex

namespace pm::contact {

inline bool convex_contact(const Pair &pair, const Pose &a, const Pose &b, Vec3 ca, Vec3 cb,
                           Patch &patch, convex::Hull &hull) {
    const double scale = std::max({pair.a.half[0], pair.a.half[1], pair.a.half[2],
                                   pair.b.half[0], pair.b.half[1], pair.b.half[2]});
    if (!(scale > 0))
        return false;
    // Keep center separation out of the hull so even distant bodies retain
    // their distinct vertices. Only the query depends on their translation.
    const Vec3 query = (cb - ca) * (1 / scale);
    auto sample = [&](Vec3 direction) -> convex::Vertex {
        const Vec3 x = rotate(a.axes, support(pair.a, inverse_rotate(a.axes, direction)));
        const Vec3 y = rotate(b.axes, support(pair.b, inverse_rotate(b.axes, direction * -1)));
        return {(x - y) * (1 / scale), (ca + cb + x + y) * .5};
    };
    if (!hull.initialize(a.axes, sample))
        return false;
    for (int i = 0; i < convex::Hull::refinements; ++i) {
        const auto [midpoint, direction, gap] = hull.nearest(query);
        if (!std::isfinite(gap))
            return false;
        const auto vertex = sample(direction);
        // Inner and supporting planes bracket the signed gap. Match the
        // tolerance and refinement budget of contact_geometry._convex_contact.
        const double roundoff = 8 * std::numeric_limits<double>::epsilon() * std::abs(gap);
        if (gap - dot(query - vertex.p, direction) <= 1e-9 + roundoff) {
            patch.count = 1;
            const auto point = gap < 0 ? hull.face_point(midpoint, direction, query - direction * gap) : midpoint;
            patch.points[0] = {point, std::abs(gap) < 1e-9 ? 0. : gap * scale, direction * -1};
            return true;
        }
        hull.vertices.push_back(vertex);
        if (!hull.insert(static_cast<int>(hull.vertices.size()) - 1))
            return false;
    }
    // Unresolved normals depend on the triangulation. Let the reference
    // implementation choose its last approximation in that case.
    return false;
}

} // namespace pm::contact
