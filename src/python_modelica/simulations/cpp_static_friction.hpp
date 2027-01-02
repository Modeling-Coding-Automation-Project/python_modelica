#pragma once

#include "cpp_friction_svd.hpp"
#include "cpp_matrix.hpp"
#include "cpp_spatial.hpp"

#include <pybind11/stl.h>
#include <map>

namespace pm::friction {

namespace py = pybind11;
using namespace pm::spatial;
using Basis = std::array<Vec3, 2>;

inline Basis tangents(Vec3 normal) {
    int axis = 0;
    for (int i = 1; i < 3; ++i)
        if (std::abs(normal[i]) < std::abs(normal[axis]))
            axis = i;
    Vec3 u = normal * -normal[axis];
    u[axis] += 1.;
    u = u * (1. / std::sqrt(dot(u, u)));
    return {u, cross(normal, u)};
}

// One collector per dynamics evaluation. The coupled system can be solved
// several times with different drive loads, but only sampled once.
class Sticking {
    struct Point {
        std::size_t block, pair;
        double sign;
        Vec3 position;
        Basis basis;
    };

    const py::ssize_t n;
    double step;
    const bool observe;
    std::vector<double> rows, targets, limits;
    std::vector<Point> points;
    std::vector<double> loads_, response_, demand, mobility;
    ReactionBuffers work;
    std::size_t equations = 0, maximum = 0, reserved = 0, expansions = 0;

    void reserve(std::size_t count) {
        const auto available = rows.max_size();
        if (count > available / 2)
            throw std::length_error("Too many sticking points");
        const std::size_t m = 2 * count;
        if (m && (m > available / m || equations > available / (m + 1)))
            throw std::length_error("Static friction workspace too large");
        limits.reserve(count);
        rows.reserve(m * n);
        targets.reserve(m);
        demand.reserve(m);
        mobility.reserve(m * m);
        loads_.reserve(equations * (m + 1));
        response_.reserve(equations * (m + 1));
        work.reserve(m);
        reserved = count;
    }

    template <class Column>
    void append(const Point &point, double limit, Vec3 slip, Vec3 bias, Column column) {
        // Native RK stages reuse a bounded collector. Grow *before* writing
        // either tangent and keep all previously collected rows intact.
        if (equations && limits.size() == reserved) {
            if (reserved >= maximum)
                throw std::length_error("Exceeded contact support count");
            reserve(std::min(maximum, 2 * reserved));
            ++expansions;
        }
        // Cancel free tangential acceleration and remove residual slip
        // over the spatial time step, independent of the current RK stage.
        const auto target = bias - slip * (1. / step);
        for (auto tangent : point.basis) {
            targets.push_back(dot(tangent, target));
            for (py::ssize_t j = 0; j < n; ++j)
                rows.push_back(dot(tangent, column(j)));
        }
        limits.push_back(limit);
        if (observe)
            points.push_back(point);
    }

public:
    Sticking(py::ssize_t n, double step, bool observe) : n(n), step(step), observe(observe) {
        if (n <= 0 || !(step > 0.))
            throw py::value_error("Expected positive speed count and friction step");
    }

    void prepare(std::size_t size, std::size_t count) {
        if (size < static_cast<std::size_t>(n))
            throw std::invalid_argument("Too few motion equations");
        equations = size;
        maximum = count;
        // Bound the initial quadratic SVD cost for large contact networks.
        reserve(std::min<std::size_t>(maximum, 64));
    }

    void reset(double h) {
        if (!(h > 0.))
            throw std::invalid_argument("Expected positive friction step");
        step = h;
        rows.clear();
        targets.clear();
        limits.clear();
        points.clear();
    }

    std::size_t capacity() const { return reserved; }
    std::size_t growths() const { return expansions; }
    bool active() const { return !limits.empty(); }

    void add(std::size_t block, std::size_t pair, double sign, Vec3 position, Vec3 normal, double limit,
             Vec3 slip, Vec3 bias, const std::vector<Vec3> &ja, const std::vector<Vec3> &jb) {
        if (ja.size() != static_cast<std::size_t>(n) || jb.size() != ja.size())
            throw py::value_error("Unexpected contact Jacobian size");
        append({block, pair, sign, position, tangents(normal)}, limit, slip, bias,
               [&](py::ssize_t j) { return ja[j] - jb[j]; });
    }

    // A Python-only surface can share the same system with native contacts.
    void add_surface(std::size_t block, std::size_t pair, double sign, Vec3 position, Vec3 normal,
                     double limit, Vec3 slip, Vec3 bias, const Array &jacobian) {
        if (jacobian.ndim() != 2 || jacobian.shape(0) != 3 || jacobian.shape(1) != n)
            throw py::value_error("Unexpected surface Jacobian shape");
        append({block, pair, sign, position, tangents(normal)}, limit, slip, bias, [&](py::ssize_t j) {
            const auto *p = jacobian.data() + j;
            return Vec3{p[0], p[n], p[2*n]};
        });
    }

    // The ordinary motion/drive LU handles all columns. Extra rows for
    // constraints and 1D interfaces have zero direct contact loads.
private:
    void fill_loads(const double *rhs, py::ssize_t count, double *dst) const {
        for (py::ssize_t i = 0; i < count; ++i) {
            *dst++ = rhs[i];
            for (std::size_t j = 0; j < targets.size(); ++j)
                *dst++ = i < n ? rows[j*n + i] : 0.;
        }
    }

    void resolve_into(const double *response, py::ssize_t count, double *result) {
        const auto m = static_cast<py::ssize_t>(targets.size());
        demand = targets;
        mobility.assign(m*m, 0.);
        for (py::ssize_t i = 0; i < m; ++i) {
            for (py::ssize_t k = 0; k < n; ++k) {
                const double weight = rows[i*n + k];
                if (weight == 0.)
                    continue;
                const auto *in = response + k * (m + 1);
                demand[i] -= weight * in[0];
                for (py::ssize_t j = 0; j < m; ++j)
                    mobility[i*m + j] += weight * in[1 + j];
            }
        }
        reactions(mobility, demand, limits, work);
        for (py::ssize_t i = 0; i < count; ++i) {
            const auto *in = response + i * (m + 1);
            double correction = 0.;
            for (py::ssize_t j = 0; j < m; ++j)
                correction += in[1 + j] * work.force[j];
            result[i] = in[0] + correction;
        }
    }

public:
    void solve(MotionSolver &solver, const double *matrix, const double *rhs, double *solution) {
        if (solver.size() != equations || !active())
            throw std::invalid_argument("Unexpected friction system size");
        const auto columns = targets.size() + 1;
        loads_.resize(equations * columns);
        response_.resize(equations * columns);
        fill_loads(rhs, equations, loads_.data());
        solver.factor(matrix);
        solver.solve_columns(loads_.data(), response_.data(), columns);
        resolve_into(response_.data(), equations, solution);
    }

    Array loads(const Array &rhs) const {
        if (rhs.ndim() != 1 || rhs.size() < n || !active())
            throw py::value_error("Unexpected friction RHS");
        const auto m = static_cast<py::ssize_t>(targets.size());
        Array result({rhs.size(), m + 1});
        fill_loads(rhs.data(), rhs.size(), result.mutable_data());
        return result;
    }

    py::tuple resolve(const Array &response, bool record, const py::object &on_pair) {
        const auto m = static_cast<py::ssize_t>(targets.size());
        if (response.ndim() != 2 || response.shape(0) < n || response.shape(1) != m + 1 || !active())
            throw py::value_error("Unexpected friction response");
        Array result(response.shape(0));
        resolve_into(response.data(), response.shape(0), result.mutable_data());
        const auto &force = work.force;
        std::map<std::size_t, Vec3> totals;
        if (record) {
            for (std::size_t i = 0; i < points.size(); ++i) {
                const auto &[block, pair, sign, position, basis] = points[i];
                const auto world = (basis[0] * force[2*i] + basis[1] * force[2*i + 1]) * sign;
                totals[block] = totals[block] + world;
                if (!on_pair.is_none())
                    on_pair(block, pair, position, world);
            }
        }
        return py::make_tuple(result, totals);
    }
};

inline void bind(py::module_ &m) {
    py::class_<Sticking>(m, "Sticking", py::module_local())
        .def(py::init<py::ssize_t, double, bool>())
        .def_property_readonly("active", &Sticking::active)
        .def("add_surface", &Sticking::add_surface)
        .def("loads", &Sticking::loads)
        .def("resolve", &Sticking::resolve);
}

} // namespace pm::friction
