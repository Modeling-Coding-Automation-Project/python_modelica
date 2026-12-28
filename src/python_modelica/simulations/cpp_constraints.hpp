#pragma once

#include "cpp_matrix.hpp"
#include "cpp_spatial.hpp"

#include <pybind11/stl.h>
#include <cmath>
#include <tuple>
#include <vector>

namespace pm::constraints {

namespace py = pybind11;
using namespace pm::spatial;
using Index = py::ssize_t;
using Coordinates = std::array<double, 12>;
using Damper = std::tuple<Vec3, Vec3, double>;  // Linear axis, angular axis, coefficient.
using Cut = std::tuple<Index, Index, Array, Array, std::vector<Damper>>;

// All cut joints use the same twelve coordinates. The symbolic joint law
// supplies constant rows of C and targets for C [r; vec(R)] - target.
struct Row {
    std::vector<std::pair<int, double>> terms;
    double target;

    double project(const Coordinates &values) const {
        double result = 0.;
        for (const auto &[i, weight] : terms)
            result += weight * values[i];
        return result;
    }
};

struct Joint {
    Index a, b, offset;
    std::vector<Row> rows;
    std::vector<Damper> dampers;
};

inline Coordinates coordinates(Vec3 displacement, const Rotation &r) {
    // Rotation stores columns. The joint equations flatten R in row order.
    return {displacement[0], displacement[1], displacement[2],
            r[0][0], r[1][0], r[2][0], r[0][1], r[1][1], r[2][1], r[0][2], r[1][2], r[2][2]};
}

inline Rotation derivative(Vec3 omega, const Rotation &r) {
    return {cross(omega, r[0]), cross(omega, r[1]), cross(omega, r[2])};
}

struct Batch : FrameLayout {
    Index n, frames, count;
    std::vector<Joint> joints;

    Vec3 column(const double *data, Index i) const {
        return {data[i], data[n+i], data[2*n+i]};
    }

    // Differentiate in frame A. The velocity-dependent accelerations below
    // hold the generalized speeds constant, as in spatial.Relative.
    void evaluate(const double *data, const double *u, double *gap, double *jac,
                  double *bias, double *rhs) const {
        const Index width = Jacobians + 6*n;
        std::vector<double> mapping;
        for (const auto &joint : joints) {
            const auto a = data + width*joint.a, b = data + width*joint.b;
            auto qa = quat(a + Q);
            const auto local = rotation(qa);
            for (int i = 1; i < 4; ++i)
                qa[i] = -qa[i];
            const auto r = vec(b) - vec(a);
            const auto rot = rotation(product(qa, quat(b + Q)));
            const auto pose = coordinates(inverse_rotate(local, r), rot);
            const auto va = a + Jacobians, vb = b + Jacobians;
            const auto wa = va + 3*n, wb = vb + 3*n;
            const auto dampers = rhs ? joint.dampers.size() : 0;
            mapping.resize(dampers * n);
            Vec3 velocity{}, spin{};
            for (Index j = 0; j < n; ++j) {
                const auto v = column(vb, j) - column(va, j);
                const auto w = column(wa, j);
                const auto linear = inverse_rotate(local, v + cross(r, w));
                const auto angular = inverse_rotate(local, column(wb, j) - w);
                velocity = velocity + v * u[j];
                spin = spin + angular * u[j];
                const auto diff = coordinates(linear, derivative(angular, rot));
                Index i = joint.offset;
                for (const auto &row : joint.rows)
                    jac[i++ * n + j] = row.project(diff);
                for (std::size_t k = 0; k < dampers; ++k) {
                    const auto &[axis, direction, damping] = joint.dampers[k];
                    mapping[k*n+j] = dot(axis, linear) + dot(direction, angular);
                }
            }
            const auto omega = vec(a + Omega);
            const auto acceleration = inverse_rotate(local,
                vec(b + Bias) - vec(a + Bias) - cross(omega, velocity) * 2.
                + (cross(omega, cross(omega, r)) - cross(vec(a + Alpha), r)));
            const auto alpha = inverse_rotate(local,
                vec(b + Alpha) - vec(a + Alpha) - cross(omega, vec(b + Omega) - omega));
            auto second = derivative(alpha, rot);
            const auto centrifugal = derivative(spin, derivative(spin, rot));
            for (int i = 0; i < 3; ++i)
                second[i] = second[i] + centrifugal[i];
            const auto drift = coordinates(acceleration, second);
            Index i = joint.offset;
            for (const auto &row : joint.rows) {
                gap[i] = row.project(pose) - row.target;
                bias[i] = row.project(drift);
                ++i;
            }
            // Virtual work of constant-axis viscous dampers: -J^T d (J u).
            for (std::size_t k = 0; k < dampers; ++k) {
                const auto axis = mapping.data() + k*n;
                double speed = 0.;
                for (Index j = 0; j < n; ++j)
                    speed += axis[j] * u[j];
                const double effort = -std::get<2>(joint.dampers[k]) * speed;
                for (Index j = 0; j < n; ++j)
                    rhs[j] += axis[j] * effort;
            }
        }
    }

    py::tuple operator()(const Array &poses, const Array &speeds, const py::object &loads) const {
        if (poses.ndim() != 2 || poses.shape(0) != frames || poses.shape(1) != Jacobians + 6*n)
            throw py::value_error("Invalid constraint frame shape");
        if (speeds.ndim() != 1 || speeds.size() != n)
            throw py::value_error("Invalid constraint speed shape");
        double *rhs = nullptr;
        if (!loads.is_none()) {
            // Reject implicit copies: the force update must reach the caller.
            if (!Array::check_(loads))
                throw py::type_error("Expected a contiguous float64 constraint load vector");
            auto array = py::reinterpret_borrow<Array>(loads);
            if (array.ndim() != 1 || array.size() != n)
                throw py::value_error("Invalid constraint load shape");
            rhs = array.mutable_data();
        }
        Array gap(count), jac({count, n}), bias(count);
        const auto data = poses.data(), u = speeds.data();
        auto g = gap.mutable_data(), j = jac.mutable_data(), b = bias.mutable_data();
        {
            py::gil_scoped_release release;
            evaluate(data, u, g, j, b, rhs);
        }
        const auto finite = [](double v) { return std::isfinite(v); };
        if (!std::all_of(g, g+count, finite) || !std::all_of(j, j+count*n, finite)
            || !std::all_of(b, b+count, finite) || (rhs && !std::all_of(rhs, rhs+n, finite))) {
            PyErr_SetString(PyExc_FloatingPointError, "Non-finite loop constraints");
            throw py::error_already_set();
        }
        return py::make_tuple(gap, jac, bias);
    }
};

inline py::cpp_function prepare(Index n, Index frames, std::vector<Cut> cuts) {
    if (n <= 0 || frames <= 0 || cuts.empty() || n > (std::numeric_limits<Index>::max() - 16) / 6)
        throw py::value_error("Invalid constraint dimensions");
    Batch plan{{}, n, frames, 0, {}};
    for (auto &[a, b, matrix, target, dampers] : cuts) {
        if (a < 0 || a >= frames || b < 0 || b >= frames)
            throw py::value_error("Invalid constraint frame index");
        if (matrix.ndim() != 2 || matrix.shape(0) < 1 || matrix.shape(1) != 12
            || target.ndim() != 1 || target.size() != matrix.shape(0))
            throw py::value_error("Invalid joint constraint shape");
        Joint joint{a, b, plan.count, {}, std::move(dampers)};
        for (Index i = 0; i < target.size(); ++i) {
            Row row{{}, target.data()[i]};
            for (int k = 0; k < 12; ++k)
                if (const double value = *matrix.data(i, k); value != 0.)
                    row.terms.emplace_back(k, value);
            joint.rows.push_back(std::move(row));
        }
        plan.count += target.size();
        plan.joints.push_back(std::move(joint));
    }
    return py::cpp_function(std::move(plan));
}

} // namespace pm::constraints
