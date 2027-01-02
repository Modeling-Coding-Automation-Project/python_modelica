#pragma once

#include "cpp_matrix.hpp"
#include "cpp_spatial.hpp"

#include <pybind11/stl.h>
#include <cmath>
#include <tuple>
#include <vector>

namespace pm::dynamics {

namespace py = pybind11;
using namespace pm::spatial;
using Index = py::ssize_t;
using Six = std::array<double, 6>;
using Matrix = std::array<Six, 6>;

inline Six spatial_vector(Vec3 v, Vec3 w) {
    return {v[0], v[1], v[2], w[0], w[1], w[2]};
}

inline double inner(const Six &a, const Six &b) {
    double value = 0.;
    for (int i = 0; i < 6; ++i)
        value += a[i] * b[i];
    return value;
}

struct Body {
    Index frame;
    Matrix inertia; // Complete Newton-Euler matrix about the frame origin.
    Vec3 center;
    Six tensor;     // Inertia at the center of mass: xx, yy, zz, xy, xz, yz.

    Six load(Vec3 omega, Vec3 gravity) const {
        const auto [x, y, z] = omega;
        const auto [xx, yy, zz, xy, xz, yz] = tensor;
        // Subtract principal moments before multiplying by the rates.
        // Equal moments then cancel exactly, even for a very slender body.
        const Vec3 diagonal{(zz-yy)*y*z, (xx-zz)*z*x, (yy-xx)*x*y};
        const Vec3 off_diagonal{xy*y + xz*z, xy*x + yz*z, xz*x + yz*y};
        const auto gyroscopic = diagonal + cross(omega, off_diagonal);
        const auto force = (gravity - cross(omega, cross(omega, center))) * inertia[0][0];
        return spatial_vector(force, cross(center, force) - gyroscopic);
    }
};

using Wrench = std::tuple<Index, Vec3, Vec3>;
using Spring = std::tuple<Index, Index, bool, std::vector<double>, std::vector<double>>;
using Propeller = std::tuple<Index, Index, Index, Vec3, double, double>;

// Match Joint.effort's shortest rotation, including the sign tie at pi.
inline Vec3 rotation_vector(const double *q) {
    auto v = vec(q + 1);
    const double length = std::hypot(v[0], v[1], v[2]);
    if (!length)
        return {};
    auto biggest = std::max_element(v.begin(), v.end(), [](double a, double b) {
        return std::abs(a) < std::abs(b);
    });
    if (q[0] < 0. || (q[0] == 0. && *biggest < 0.))
        v = v * -1.;
    return v * (2. * std::atan2(length, std::abs(q[0])) / length);
}

struct Scratch {
    std::vector<Six> jac;
    std::vector<Index> active;
    explicit Scratch(Index n) : jac(n) { active.reserve(n); }
};

// The fixed stepper owns its scratch. Independent Python calls use private
// scratch so their results can outlive a step or be computed concurrently.
struct Assembly : FrameLayout {
    Index n, split, frames;
    std::vector<Body> bodies;
    std::vector<Spring> springs;
    std::vector<Propeller> propellers;

    void check_frame(Index i) const {
        if (i < 0 || i >= frames)
            throw py::value_error("Invalid dynamics frame index");
    }

    Vec3 column(const double *j, Index i) const {
        return {j[i], j[n+i], j[2*n+i]};
    }

    void contribute(const double *data, Vec3 gravity, double *mass, double *rhs,
                    Index stride, Scratch &scratch) const {
        // Keep only the columns that contribute to this frame at this stage.
        // No sampled sparsity decision is reused at a different pose.
        auto &jac = scratch.jac;
        auto &active = scratch.active;
        Index previous = -1;
        Vec3 omega{}, g{};
        Six bias{};
        for (const auto &body : bodies) {
            if (previous != body.frame) {
                previous = body.frame;
                const auto row = data + body.frame * (Jacobians + 6*n);
                const auto r = rotation(quat(row + Q));
                const auto v = row + Jacobians, w = v + 3*n;
                active.clear();
                for (Index i = 0; i < n; ++i) {
                    const auto linear = column(v, i), angular = column(w, i);
                    if (linear == Vec3{} && angular == Vec3{})
                        continue;
                    active.push_back(i);
                    jac[i] = spatial_vector(inverse_rotate(r, linear), inverse_rotate(r, angular));
                }
                omega = inverse_rotate(r, vec(row + Omega));
                g = inverse_rotate(r, gravity);
                bias = spatial_vector(inverse_rotate(r, vec(row + Bias)), inverse_rotate(r, vec(row + Alpha)));
            }
            auto load = body.load(omega, g);
            for (int k = 0; k < 6; ++k)
                load[k] -= inner(body.inertia[k], bias);
            // J^T I J and J^T (load - I bias). I is symmetric. Accumulate
            // each body separately, including bodies sharing one frame.
            for (auto i : active) {
                Six left;
                for (int k = 0; k < 6; ++k)
                    left[k] = inner(jac[i], body.inertia[k]);
                for (auto j : active)
                    mass[i*stride+j] += inner(left, jac[j]);
                rhs[i] += inner(jac[i], load);
            }
        }
    }

    void apply(const double *data, const double *y, const std::vector<Wrench> &loads, double *rhs) const {
        const auto width = Jacobians + 6*n;
        for (const auto &[frame, force, torque] : loads) {
            const auto v = data + width*frame + Jacobians, w = v + 3*n;
            for (Index i = 0; i < n; ++i)
                rhs[i] += dot(column(v, i), force) + dot(column(w, i), torque);
        }
        if (!y)
            return;
        const auto u = y + split;
        for (const auto &[q, start, spherical, k, d] : springs) {
            Vec3 angle{};
            if (spherical)
                angle = rotation_vector(y + q);
            for (std::size_t i = 0; i < k.size(); ++i)
                rhs[start+i] += -k[i] * (spherical ? angle[i] : y[q+i]) - d[i] * u[start+i];
        }
        for (const auto &[a, b, speed, axis, thrust, drag] : propellers) {
            const auto direction = rotate(rotation(quat(data + width*a + Q)), axis);
            const auto v = data + width*b + Jacobians, w = v + 3*n;
            const double squared = u[speed] * u[speed];
            const double force = thrust * squared, torque = std::copysign(drag * squared, u[speed]);
            for (Index i = 0; i < n; ++i)
                rhs[i] += dot(column(v, i), direction) * force - dot(column(w, i), direction) * torque;
        }
    }

    py::tuple operator()(const Array &poses, const Array &gravity, const std::vector<Wrench> &loads,
                         const py::object &state) const {
        if (poses.ndim() != 2 || poses.shape(0) != frames || poses.shape(1) != Jacobians + 6*n)
            throw py::value_error("Invalid dynamics frame shape");
        if (gravity.ndim() != 1 || gravity.size() != 3)
            throw py::value_error("Invalid gravity shape");
        for (const auto &load : loads)
            check_frame(std::get<0>(load));
        Array y;
        if (!state.is_none()) {
            y = state.cast<Array>();
            if (y.ndim() != 1 || y.size() != split+n)
                throw py::value_error("Invalid dynamics state shape");
        }
        Array mass({n, n}), rhs(n);
        const auto data = poses.data(), values = state.is_none() ? nullptr : y.data();
        const auto g = vec(gravity.data());
        auto m = mass.mutable_data(), f = rhs.mutable_data();
        {
            py::gil_scoped_release release;
            std::fill_n(m, n*n, 0.);
            std::fill_n(f, n, 0.);
            Scratch scratch(n);
            contribute(data, g, m, f, n, scratch);
            apply(data, values, loads, f);
        }
        const auto finite = [](double x) { return std::isfinite(x); };
        if (!std::all_of(m, m+n*n, finite) || !std::all_of(f, f+n, finite)) {
            PyErr_SetString(PyExc_FloatingPointError, "Non-finite multibody mass or load");
            throw py::error_already_set();
        }
        return py::make_tuple(mass, rhs);
    }
};

using BodyInput = std::tuple<Index, Array, Vec3, Six>;

inline Assembly prepare(Index n, Index split, Index frames, const std::vector<BodyInput> &bodies,
                                std::vector<Spring> springs, std::vector<Propeller> propellers) {
    if (n <= 0 || split < n || frames <= 0 || n > std::numeric_limits<Index>::max() / n / sizeof(double)
        || split > std::numeric_limits<Index>::max() - n)
        throw py::value_error("Invalid dynamics dimensions");
    Assembly plan{{}, n, split, frames, {}, std::move(springs), std::move(propellers)};
    for (const auto &[node, matrix, center, tensor] : bodies) {
        plan.check_frame(node);
        if (matrix.ndim() != 2 || matrix.shape(0) != 6 || matrix.shape(1) != 6)
            throw py::value_error("Invalid body inertia shape");
        Body body{node, {}, center, tensor};
        for (int i = 0; i < 6; ++i)
            std::copy_n(matrix.data(i, 0), 6, body.inertia[i].begin());
        plan.bodies.push_back(body);
    }
    for (const auto &[q, start, spherical, k, d] : plan.springs) {
        const Index count = k.size();
        if (count < 1 || count > 3 || k.size() != d.size() || (spherical && count != 3)
            || q < 0 || q > split - (spherical ? 4 : count) || start < 0 || start > n - count)
            throw py::value_error("Invalid spring coordinates");
    }
    for (const auto &propeller : plan.propellers) {
        plan.check_frame(std::get<0>(propeller));
        plan.check_frame(std::get<1>(propeller));
        if (std::get<2>(propeller) < 0 || std::get<2>(propeller) >= n)
            throw py::value_error("Invalid propeller speed");
    }
    return plan;
}

} // namespace pm::dynamics

namespace pm {
inline void bind_dynamics(pybind11::module_ &m) {
    using Plan = dynamics::Assembly;
    pybind11::class_<Plan, std::shared_ptr<Plan>>(m, "Assembly", pybind11::module_local())
        .def("__call__", &Plan::operator());
    m.def("prepare_assembly", &dynamics::prepare);
}
} // namespace pm
