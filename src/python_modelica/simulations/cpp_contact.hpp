#pragma once

#include "cpp_matrix.hpp"
#include "cpp_mesh_contact.hpp"
#include "cpp_spatial.hpp"
#include "cpp_static_friction.hpp"

#include <pybind11/stl.h>
#include <cmath>
#include <limits>
#include <tuple>
#include <vector>

namespace pm::contact {

namespace py = pybind11;
using namespace pm::spatial;

// All dimensions, frame indices and coefficients belong to an individual
// simulator. No model-dependent number or matrix shape is compiled here.
enum class Kind { Box, Cylinder, Sphere, Ellipsoid, Import, Plane, Other };

using SurfacePtr = std::shared_ptr<mesh::Surface>;

struct Shape {
    std::size_t node;
    Kind kind;
    Vec3 half, center; // A beam node is centered on its frame, a solid usually starts at a corner.
    SurfacePtr surface;
    std::vector<Vec3> points;
};

struct Pair {
    Shape a, b;
    double sign, reach;
};

struct Contact {
    double k, c, mu, regularization, stick_speed, stribeck, viscous, mu_static;
    bool combined;
    std::vector<Pair> pairs;
};

struct Pose {
    Vec3 position;
    Rotation axes;
    const double *linear, *angular;
    py::ssize_t n;
    Vec3 omega{}, acceleration{}, alpha{};

    Vec3 bias(Vec3 arm) const {
        return acceleration - cross(arm, alpha) - cross(omega, cross(arm, omega));
    }

    Vec3 column(py::ssize_t i, Vec3 arm) const {
        const auto *v = linear + i, *w = angular + i;
        return Vec3{v[0], v[n], v[2 * n]} - cross(arm, {w[0], w[n], w[2 * n]});
    }
};

inline Pose pose(const py::tuple &frame, py::ssize_t n, std::vector<Array> &owners) {
    if (frame.size() != 4 && frame.size() != 7)
        throw py::value_error("Expected a contact frame");
    const auto p = frame[0].cast<Array>(), q = frame[1].cast<Array>();
    const auto v = frame[2].cast<Array>(), w = frame[3].cast<Array>();
    if (p.ndim() != 1 || p.size() != 3 || q.ndim() != 1 || q.size() != 4 || v.ndim() != 2 ||
        v.shape(0) != 3 || v.shape(1) != n || w.ndim() != 2 || w.shape(0) != 3 || w.shape(1) != n) {
        throw py::value_error("Unexpected contact frame shape");
    }
    // The forcecast may have produced temporary contiguous arrays.
    owners.push_back(v);
    owners.push_back(w);
    Pose result{vec(p.data()), rotation(quat(q.data())), v.data(), w.data(), n};
    if (frame.size() == 7) {
        auto vector = [&](int index) {
            const auto a = frame[index].cast<Array>();
            if (a.ndim() != 1 || a.size() != 3)
                throw py::value_error("Unexpected contact bias shape");
            return vec(a.data());
        };
        result.omega = vector(4);
        result.acceleration = vector(5);
        result.alpha = vector(6);
    }
    return result;
}

inline double length(Vec3 v) {
    return std::hypot(v[0], v[1], v[2]);
}

inline double bound(const Shape &shape) {
    if (shape.kind == Kind::Plane)
        return std::numeric_limits<double>::infinity();
    return shape.kind == Kind::Sphere ? shape.half[0] : length(shape.half);
}

// Match contact_points: a common midpoint and signed gap for each support.
struct Point {
    Vec3 common;
    double gap;
    Vec3 normal;
};

struct Patch {
    Vec3 surface, normal;
    std::array<Point, 8> points;
    int count;

    void add(Vec3 point) {
        const double gap = dot(point - surface, normal);
        points[count++] = {point - normal * (.5 * gap), gap, normal};
    }

    void sphere(Vec3 center, double radius, double gap) {
        count = 1;
        points[0] = {center - normal * (radius + .5 * gap), gap, normal};
    }
};

inline Vec3 support(const Shape &shape, Vec3 d) {
    const auto &h = shape.half;
    Vec3 point{};
    if (shape.kind == Kind::Import) {
        double best = -std::numeric_limits<double>::infinity();
        for (auto vertex : shape.points) {
            const double projection = dot(vertex, d);
            if (projection > best) {
                point = vertex;
                best = projection;
            }
        }
    } else if (shape.kind == Kind::Sphere || shape.kind == Kind::Ellipsoid) {
        const Vec3 scaled{d[0] * h[0], d[1] * h[1], d[2] * h[2]};
        const double radius = length(scaled);
        for (int i = 0; i < 3; ++i)
            point[i] = h[i] * scaled[i] / radius;
    } else if (shape.kind == Kind::Box) {
        for (int i = 0; i < 3; ++i)
            if (std::abs(d[i]) >= 1e-13)
                point[i] = std::copysign(h[i], d[i]);
    } else {
        if (std::hypot(d[0], d[1]) > 1e-13) {
            const double radius = std::hypot(h[0] * d[0], h[1] * d[1]);
            point[0] = h[0] * (h[0] * d[0]) / radius;
            point[1] = h[1] * (h[1] * d[1]) / radius;
        }
        if (std::abs(d[2]) > 1e-13)
            point[2] = std::copysign(h[2], d[2]);
    }
    return point;
}

inline bool face(const Pair &pair, const Pose &a, const Pose &b, Vec3 center, Vec3 origin, Patch &patch) {
    const auto &box = pair.b.half;
    auto local = inverse_rotate(b.axes, center - origin);
    Vec3 extents;
    double best = -std::numeric_limits<double>::infinity();
    int axis = 0;
    for (int i = 0; i < 3; ++i) {
        const auto d = inverse_rotate(a.axes, b.axes[i]);
        extents[i] = dot(d, support(pair.a, d));
        if (pair.a.kind == Kind::Import) {
            const double low = dot(d, support(pair.a, d * -1.));
            local[i] += .5 * (extents[i] + low);
            extents[i] = .5 * (extents[i] - low);
        }
        const double gap = std::abs(local[i]) - box[i] - extents[i];
        if (gap > best) {
            best = gap;
            axis = i;
        }
    }
    for (int i = 0; i < 3; ++i)
        if (i != axis && std::abs(local[i]) + extents[i] > box[i] + 1e-12)
            return false;
    patch.normal = b.axes[axis] * (local[axis] >= 0. ? 1. : -1.);
    patch.surface = origin + patch.normal * box[axis];
    return true;
}

struct Supports {
    std::vector<Vec3> active;
    std::vector<double> nearest;
};

inline void samples(const Shape &shape, const Pose &a, Vec3 center, Patch &patch, Supports &scratch) {
    const auto &h = shape.half;
    const auto local = inverse_rotate(a.axes, patch.normal * -1.);
    patch.count = 0;
    if (shape.kind == Kind::Import) {
        // Match _mesh_patch. A densely triangulated face still has at most
        // four supports, starting with the deepest penetrating vertex.
        const double distance = dot(center - patch.surface, patch.normal);
        auto &active = scratch.active;
        active.clear();
        const Vec3 deepest = support(shape, local);
        auto add = [&](Vec3 p) { patch.add(center + rotate(a.axes, p)); };
        if (dot(deepest, local) <= distance) {
            add(deepest);
            return;
        }
        for (auto p : shape.points)
            if (dot(p, local) > distance)
                active.push_back(p);
        if (active.size() <= 4) {
            for (auto p : active)
                add(p);
            return;
        }
        auto &nearest = scratch.nearest;
        nearest.assign(active.size(), std::numeric_limits<double>::infinity());
        Vec3 last = deepest;
        add(last);
        while (patch.count < 4) {
            for (std::size_t i = 0; i < active.size(); ++i) {
                const auto delta = active[i] - last;
                const auto lateral = delta - local * dot(delta, local);
                nearest[i] = std::min(nearest[i], dot(lateral, lateral));
            }
            const auto it = std::max_element(nearest.begin(), nearest.end());
            if (*it <= 1e-24)
                break;
            last = active[it - nearest.begin()];
            add(last);
        }
    } else if (shape.kind == Kind::Sphere || shape.kind == Kind::Ellipsoid) {
        patch.add(center + rotate(a.axes, support(shape, local)));
    } else if (shape.kind == Kind::Cylinder) {
        double x = 1., y = 0.;
        if (std::hypot(local[0], local[1]) > 1e-13) {
            const double radius = std::hypot(h[0] * local[0], h[1] * local[1]);
            x = h[0] * local[0] / radius;
            y = h[1] * local[1] / radius;
        }
        // Both ends of the cylinder, starting at the lowest point of the rim.
        for (int i = 0; i < 4; ++i) {
            for (int j = 0; j < 2; ++j) {
                const Vec3 offset{h[0] * x, h[1] * y, h[2] * (2 * j - 1)};
                patch.add(center + rotate(a.axes, offset));
            }
            const double old = x;
            x = -y;
            y = old;
        }
    } else {
        for (int i = 0; i < 8; ++i) {
            const Vec3 offset{(i & 4) ? h[0] : -h[0], (i & 2) ? h[1] : -h[1], (i & 1) ? h[2] : -h[2]};
            patch.add(center + rotate(a.axes, offset));
        }
    }
}

// The closest point on a circular cylinder is determined by its radial and
// axial clearances. Match _round_cylinder on the side, cap, rim and interior.
inline void cylinder_sphere(const Pair &pair, const Rotation &axes, Vec3 center, Vec3 sphere, Patch &patch) {
    const auto delta = sphere - center;
    const auto &h = pair.a.half;
    const double radius = pair.b.half[0];
    const double height = dot(delta, axes[2]);
    const auto radial = delta - axes[2] * height;
    const double distance = length(radial);
    const double side = distance - h[0], cap = std::abs(height) - h[2];
    const double dr = std::max(side, 0.), dz = std::max(cap, 0.);
    const double outside = std::hypot(dr, dz);
    const double gap = (outside > 0. ? outside : std::max(side, cap)) - radius;
    patch.count = 1;
    patch.points[0].gap = gap;
    if (gap >= 0.)
        return;
    // The pair order is cylinder A, sphere B. The normal points from B to A.
    const auto end = axes[2] * (height >= 0. ? 1. : -1.);
    for (int i = 0; i < 3; ++i) {
        const double rim = distance > 0. ? radial[i] / distance : axes[0][i];
        patch.normal[i] = outside > 0. ? -(dr * rim + dz * end[i]) / outside
                                       : -(side >= cap ? rim : end[i]);
    }
    patch.points[0].common = sphere + patch.normal * (radius + .5 * gap);
    patch.points[0].normal = patch.normal;
}

} // namespace pm::contact

#include "cpp_contact_geometry.hpp"
#include "cpp_convex_contact.hpp"

namespace pm::contact {

struct Geometry {
    Supports supports;
    convex::Hull hull;
    mesh::SurfaceWork mesh;
};

inline bool geometry(const Pair &pair, const Pose &a, const Pose &b, double limit, Patch &patch,
                     Geometry &scratch) {
    if (pair.a.surface) {
        // The imported surface uses its file origin. The other body's frame
        // can be offset from its centre and the surface may itself move.
        Rotation axes;
        for (int i = 0; i < 3; ++i)
            axes[i] = inverse_rotate(a.axes, b.axes[i]);
        const auto center = inverse_rotate(a.axes, b.position - a.position) + rotate(axes, pair.b.center);
        if (pair.b.kind == Kind::Cylinder) {
            const auto hit = pair.a.surface->cylinder_contact(
                center, axes[2], pair.b.half[0], pair.b.half[2], limit <= 0., &scratch.mesh.queue);
            patch.count = hit.gap < 0. || limit > 0.;
            patch.points[0] = {a.position + rotate(a.axes, hit.point), hit.gap, rotate(a.axes, hit.normal) * -1.};
            return true;
        }
        const double gap = pair.a.surface->sphere_into(center, axes, pair.b.half[0], limit <= 0., scratch.mesh);
        const auto &hits = scratch.mesh.hits;
        patch.count = 0;
        for (const auto &[p, n, depth] : hits)
            patch.points[patch.count++] = {a.position + rotate(a.axes, p), depth, rotate(a.axes, n) * -1.};
        if (hits.empty() && limit > 0.)
            patch.points[patch.count++] = {{}, gap, {}};
        return true;
    }
    const auto center = a.position + rotate(a.axes, pair.a.center);
    const auto origin = b.position + rotate(b.axes, pair.b.center);
    // A bounding sphere test skips distant nodes. For observations retain
    // every pair that could improve the minimum gap, even if all are clear.
    const auto delta = center - origin;
    const double reach = pair.reach + limit;
    if (dot(delta, delta) > reach * reach) {
        patch.count = 0;
        return true;
    }
    const auto first = pair.a.kind, second = pair.b.kind;
    if (second == Kind::Plane) {
        patch.surface = origin;
        patch.normal = b.axes[2];
        samples(pair.a, a, center, patch, scratch.supports);
        return true;
    }
    if (second == Kind::Box) {
        if (face(pair, a, b, center, origin, patch)) {
            samples(pair.a, a, center, patch, scratch.supports);
            return true;
        }
        if (first == Kind::Box && partial_box_face(pair, a, b, center, origin, limit <= 0., patch))
            return true;
        if (first == Kind::Sphere) {
            const auto local = inverse_rotate(b.axes, delta);
            const auto &h = pair.b.half;
            Vec3 offset, margins;
            for (int i = 0; i < 3; ++i) {
                offset[i] = local[i] - std::clamp(local[i], -h[i], h[i]);
                margins[i] = h[i] - std::abs(local[i]);
            }
            double distance = length(offset);
            if (distance > 0.) {
                const auto world = rotate(b.axes, offset);
                for (int i = 0; i < 3; ++i)
                    patch.normal[i] = world[i] / distance;
            } else {
                const auto axis = std::min_element(margins.begin(), margins.end()) - margins.begin();
                patch.normal = b.axes[axis] * std::copysign(1., local[axis]);
                distance = -margins[axis];
            }
            patch.sphere(center, pair.a.half[0], distance - pair.a.half[0]);
            return true;
        }
    }
    if (first == Kind::Sphere && second == Kind::Sphere) {
        const double distance = length(delta);
        if (distance == 0.)
            return false; // Python supplies the localized error.
        for (int i = 0; i < 3; ++i)
            patch.normal[i] = delta[i] / distance;
        patch.sphere(center, pair.a.half[0], distance - pair.a.half[0] - pair.b.half[0]);
        return true;
    }
    if ((first == Kind::Sphere || first == Kind::Ellipsoid) &&
        (second == Kind::Sphere || second == Kind::Ellipsoid) &&
        ellipsoids(pair, a, b, center, origin, patch))
        return true;
    if (first == Kind::Cylinder && pair.a.half[0] == pair.a.half[1]) {
        if (second == Kind::Sphere) {
            cylinder_sphere(pair, a.axes, center, origin, patch);
            return true;
        }
        if (second == Kind::Cylinder && pair.b.half[0] == pair.b.half[1] &&
            std::hypot(dot(a.axes[0], b.axes[2]), dot(a.axes[1], b.axes[2])) < 1e-12) {
            parallel_cylinders(pair, a, b, center, origin, patch);
            return true;
        }
    }
    // A single separating plane suffices during integration. Observations
    // still need the actual minimum gap when the bodies are apart.
    if (limit <= 0.) {
        const double distance = length(delta);
        if (distance > 0.) {
            const auto u = inverse_rotate(a.axes, delta * (-1. / distance));
            const auto v = inverse_rotate(b.axes, delta * (1. / distance));
            if (distance > dot(u, support(pair.a, u)) + dot(v, support(pair.b, v))) {
                patch.count = 0;
                return true;
            }
        }
    }
    return convex_contact(pair, a, b, center, origin, patch, scratch.hull);
}

struct Result {
    std::size_t block;
    const py::object *on_pair;
    friction::Sticking *sticking;
    double gap = std::numeric_limits<double>::infinity();
    double load = 0.;
    Vec3 friction{}, resultant{};
};

inline void apply(const Contact &contact, std::size_t index, const Patch &patch, const Pose &a, const Pose &b,
                  const double *u, double *rhs, std::vector<Vec3> &ja, std::vector<Vec3> &jb, Result &result) {
    const auto &pair = contact.pairs[index];
    for (int i = 0; i < patch.count; ++i) {
        const auto &[common, gap, normal] = patch.points[i];
        result.gap = std::min(result.gap, gap);
        if (gap >= 0.)
            continue;
        const auto ra = common - a.position, rb = common - b.position;
        Vec3 relative{};
        for (py::ssize_t k = 0; k < a.n; ++k) {
            ja[k] = a.column(k, ra);
            jb[k] = b.column(k, rb);
            relative = relative + (ja[k] - jb[k]) * u[k];
        }
        const double speed = dot(relative, normal);
        const double fn = -contact.k * gap + contact.c * std::max(-speed, 0.);
        const auto slip = relative - normal * speed;
        const auto speed_t = length(slip);
        Vec3 tangent{};
        if (!contact.combined) {
            tangent = slip * (-contact.mu * fn / std::hypot(speed_t, contact.regularization));
        } else if (speed_t > contact.stick_speed) {
            const double u = speed_t / contact.regularization;
            const double x = u / (10. * std::sqrt(2.));
            const double mu = std::sqrt(2. * std::exp(1.)) * contact.stribeck * x * std::exp(-x * x)
                              + contact.mu * std::tanh(u);
            tangent = slip * (-(mu * fn / speed_t + contact.viscous));
        } else if (contact.stick_speed > 0. && fn > 0. && result.sticking) {
            // Tangential reactions require the assembled system, including 1D drives.
            result.sticking->add(result.block, index, pair.sign, common, normal, contact.mu_static * fn,
                                 slip, b.bias(rb) - a.bias(ra), ja, jb);
        }
        const auto force = normal * fn + tangent;
        if (!std::isfinite(force[0]) || !std::isfinite(force[1]) || !std::isfinite(force[2])) {
            py::gil_scoped_acquire acquire;
            PyErr_SetString(PyExc_FloatingPointError, "Non-finite contact force");
            throw py::error_already_set();
        }
        if (rhs) {
            // Project each force at its common point before adding the next
            // corner. Opposing friction forces can still produce a moment.
            for (py::ssize_t k = 0; k < a.n; ++k)
                rhs[k] += dot(ja[k], force) - dot(jb[k], force);
        }
        result.load += fn;
        result.friction = result.friction + tangent * pair.sign;
        result.resultant = result.resultant + force * pair.sign;
        if (result.on_pair)
            (*result.on_pair)(result.block, index, common, force * pair.sign);
    }
}

inline py::list evaluate(const std::vector<Contact> &contacts, const py::list &frames, const Array &u,
                         const py::object &rhs, bool observe, const py::function &fallback, const py::object &on_pair,
                         friction::Sticking *sticking) {
    if (u.ndim() != 1)
        throw py::value_error("Unexpected contact speed shape");
    double *target = nullptr;
    if (!rhs.is_none()) {
        // Do not let forcecast turn an in-place update into a write to a copy.
        if (!Array::check_(rhs))
            throw py::value_error("Expected a contiguous double contact RHS");
        auto array = py::reinterpret_borrow<Array>(rhs);
        if (array.ndim() != 1 || array.size() != u.size())
            throw py::value_error("Unexpected contact RHS shape");
        target = array.mutable_data();
    }
    Geometry scratch;
    std::vector<Array> owners;
    owners.reserve(2*frames.size());
    std::vector<Pose> poses;
    poses.reserve(frames.size());
    for (auto item : frames)
        poses.push_back(pose(item.cast<py::tuple>(), u.size(), owners));
    std::vector<Vec3> ja(u.size()), jb(u.size());
    std::vector<Patch> patches;
    py::list values;
    for (std::size_t i = 0; i < contacts.size(); ++i) {
        const auto &c = contacts[i];
        // Resolve the whole block before applying any forces. If a fallback
        // is necessary, every point must be applied once in its original order.
        patches.resize(c.pairs.size());
        std::size_t j = 0;
        double limit = observe ? std::numeric_limits<double>::infinity() : 0.;
        for (const auto &pair : c.pairs) {
            if (!geometry(pair, poses.at(pair.a.node), poses.at(pair.b.node), limit, patches[j], scratch))
                break;
            if (patches[j].count == 1)
                limit = std::min(limit, std::max(patches[j].points[0].gap, 0.));
            ++j;
        }
        if (j == 0 || j != c.pairs.size()) {
            auto row = fallback(i);
            if (observe)
                values.append(row);
            continue;
        }
        Result result{i, on_pair.is_none() ? nullptr : &on_pair, sticking};
        for (std::size_t k = 0; k < j; ++k) {
            const auto &pair = c.pairs[k];
            apply(c, k, patches[k], poses[pair.a.node], poses[pair.b.node], u.data(), target, ja, jb, result);
        }
        if (observe) {
            const auto &f = result.resultant;
            if (c.stick_speed > 0. && sticking)
                values.append(py::make_tuple(result.gap, result.load, length(result.friction), f[0], f[1], f[2],
                                             result.friction));
            else
                values.append(py::make_tuple(result.gap, result.load, length(result.friction), f[0], f[1], f[2]));
        }
    }
    return values;
}

using ShapeInput = std::tuple<std::size_t, std::string, Vec3, Vec3, SurfacePtr, std::vector<Vec3>>;
using PairInput = std::tuple<ShapeInput, ShapeInput, double>;
using ContactInput = std::tuple<std::array<double, 8>, std::vector<PairInput>>;

inline Shape shape(const ShapeInput &input) {
    const auto &[index, name, half, center, surface, points] = input;
    Kind kind = Kind::Other;
    if (name == "box")
        kind = Kind::Box;
    if (name == "cylinder")
        kind = Kind::Cylinder;
    if (name == "plane")
        kind = Kind::Plane;
    if (name == "sphere")
        kind = half[0] == half[1] && half[1] == half[2] ? Kind::Sphere : Kind::Ellipsoid;
    if (name == "import" && !points.empty())
        kind = Kind::Import;
    return {index, kind, half, center, surface, points};
}

struct Batch {
    std::vector<Contact> contacts;

    py::list operator()(const py::list &frames, const Array &u, const py::object &rhs, bool observe,
                        const py::function &fallback, const py::object &on_pair,
                        friction::Sticking *sticking) const {
        return evaluate(contacts, frames, u, rhs, observe, fallback, on_pair, sticking);
    }
};

inline std::shared_ptr<Batch> prepare(const std::vector<ContactInput> &inputs) {
    std::vector<Contact> contacts;
    for (const auto &[params, pairs] : inputs) {
        auto [k, c, mu, regularization, stick_speed, stribeck, viscous, mu_static] = params;
        Contact block{k, c, mu, regularization, stick_speed, stribeck, viscous, mu_static,
                      stick_speed > 0. || stribeck > 0. || viscous > 0., {}};
        for (const auto &[first, second, sign] : pairs) {
            const auto a = shape(first), b = shape(second);
            if (a.surface && (b.kind == Kind::Sphere || b.kind == Kind::Cylinder)) {
                block.pairs.push_back({a, b, sign, 0.});
                continue;
            }
            if (a.kind == Kind::Other || a.kind == Kind::Plane || b.kind == Kind::Other) {
                block.pairs.clear();
                break;
            }
            block.pairs.push_back({a, b, sign, bound(a) + bound(b)});
        }
        contacts.push_back(std::move(block));
    }
    // Avoid a round trip when every pair requires the general solver.
    if (std::none_of(contacts.begin(), contacts.end(), [](const Contact &c) { return !c.pairs.empty(); }))
        return nullptr;
    return std::make_shared<Batch>(Batch{std::move(contacts)});
}

// The batch is read-only and may also serve Python observations. Only the
// interval integrator owns this scratch space. No Python objects are touched
// on the native path unless an exception must be raised.
class Workspace : private FrameLayout {
    std::vector<std::size_t> rows;
    std::vector<Pose> poses;
    std::vector<Vec3> ja, jb;
    Geometry scratch;
    std::unique_ptr<friction::Sticking> sticking;

public:
    void prepare(const Batch &batch, const std::vector<std::size_t> &frame_rows, std::size_t n,
                 std::size_t equations = 0) {
        rows = frame_rows;
        poses.resize(rows.size());
        ja.resize(n);
        jb.resize(n);
        std::size_t maximum = 0, vertices = 0;
        for (const auto &block : batch.contacts) {
            for (const auto &pair : block.pairs) {
                if (pair.a.node >= rows.size() || pair.b.node >= rows.size())
                    throw std::invalid_argument("Invalid contact frame index");
                vertices = std::max(vertices, pair.a.points.size());
                if (pair.a.surface && pair.b.kind == Kind::Sphere) {
                    scratch.mesh.hits.reserve(64);
                    scratch.mesh.scores.reserve(64);
                }
                if (block.stick_speed > 0.)
                    maximum += Patch{}.points.size();
            }
        }
        scratch.supports.active.reserve(vertices);
        scratch.supports.nearest.reserve(vertices);
        scratch.hull.prepare();
        sticking.reset();
        if (maximum) {
            sticking = std::make_unique<friction::Sticking>(n, 1., false);
            sticking->prepare(equations ? equations : n, maximum);
        }
    }

    bool apply(const Batch &batch, const double *frames, const double *u, double *rhs, double h) {
        const auto n = static_cast<py::ssize_t>(ja.size());
        if (sticking)
            sticking->reset(h);
        for (std::size_t i = 0; i < rows.size(); ++i) {
            const auto row = frames + rows[i] * (Jacobians + 6*n);
            poses[i] = {vec(row), rotation(quat(row + Q)), row + Jacobians, row + Jacobians + 3*n,
                        n, vec(row + Omega), vec(row + Bias), vec(row + Alpha)};
        }
        // A failed stage is discarded in full, so one fixed patch suffices
        // even for beams with many node pairs. No force has been committed.
        Patch patch;
        for (std::size_t i = 0; i < batch.contacts.size(); ++i) {
            const auto &c = batch.contacts[i];
            if (c.pairs.empty())
                return false;
            Result result{i, nullptr, sticking.get()};
            for (std::size_t j = 0; j < c.pairs.size(); ++j) {
                const auto &pair = c.pairs[j];
                const auto &a = poses[pair.a.node], &b = poses[pair.b.node];
                if (!geometry(pair, a, b, 0., patch, scratch))
                    return false;
                contact::apply(c, j, patch, a, b, u, rhs, ja, jb, result);
            }
        }
        return true;
    }

    bool active() const { return sticking && sticking->active(); }
    std::size_t capacity() const { return sticking ? sticking->capacity() : 0; }
    std::size_t growths() const { return sticking ? sticking->growths() : 0; }

    void solve(MotionSolver &solver, const double *matrix, const double *rhs, double *solution) {
        sticking->solve(solver, matrix, rhs, solution);
    }
};

} // namespace pm::contact

namespace pm {
inline void bind_contact(pybind11::module_ &m) {
    friction::bind(m);
    pybind11::class_<contact::Batch, std::shared_ptr<contact::Batch>>(m, "ContactBatch", pybind11::module_local())
        .def("__call__", &contact::Batch::operator());
    m.def("prepare_contacts", &contact::prepare);
}
} // namespace pm
