#pragma once

#include "cpp_matrix.hpp"
#include "cpp_spatial.hpp"

#include <pybind11/stl.h>
#include <algorithm>
#include <cmath>
#include <limits>
#include <memory>
#include <utility>
#include <vector>

namespace pm::beam {

namespace py = pybind11;
using namespace pm::spatial;
using Index = py::ssize_t;

struct Section {
    Vec3 position, velocity, omega;
    Quat orientation;
};

struct Wrenches {
    Vec3 force, torque_a, torque_b;
};

// Material and topology belong to one beam. Trial poses and forces always
// belong to the current call, including when several beams share a frame.
struct Plan : FrameLayout {
    Index frames;
    std::vector<Index> rows;
    double h;
    Vec3 linear, angular, natural;
    double damping;
    bool tension_only;
    Index speed_count = -1;

    // The standalone Python kernel infers n from each input. A stepper
    // binds the layout once and then supplies pointers to its own buffers.
    void check(Index n, Index split, Index frame_count) {
        if (frames != frame_count || n <= 0 || split < n ||
            n > (std::numeric_limits<Index>::max() - Jacobians)/6 ||
            (speed_count >= 0 && n != speed_count))
            throw py::value_error("Invalid beam stepper dimensions");
        if (speed_count < 0)
            speed_count = n;
    }

    Section section(const double *row, const double *u, Index n) const {
        auto q = quat(row + Q);
        const double norm = std::sqrt(q[0]*q[0] + q[1]*q[1] + q[2]*q[2] + q[3]*q[3]);
        if (!(norm > 0.) || !std::isfinite(norm))
            throw py::value_error("Invalid beam orientation");
        for (auto &x : q)
            x /= norm;
        Vec3 velocity{};
        if (damping) {
            const auto jac = row + Jacobians;
            for (int i = 0; i < 3; ++i)
                for (Index j = 0; j < n; ++j)
                    velocity[i] += jac[i*n+j] * u[j];
        }
        return {vec(row), velocity, vec(row + Omega), q};
    }

    Wrenches element(const Section &a, const Section &b, double &energy) const {
        // Principal log of conj(qa)*qb, with the same sign convention at
        // an exact half turn as the NumPy implementation in beam_element.py.
        const auto &qa = a.orientation, &qb = b.orientation;
        const auto va = vec(qa.data()+1), vb = vec(qb.data()+1);
        auto v = vb * qa[0] - va * qb[0] - cross(va, vb);
        const double scalar = (qa[0]*qb[0] + qa[2]*qb[2]) + (qa[1]*qb[1] + qa[3]*qb[3]);
        double sign = scalar < 0. ? -1. : 1.;
        if (scalar == 0.) {
            const auto largest = std::max_element(v.begin(), v.end(), [](double x, double y) {
                return std::abs(x) < std::abs(y);
            });
            sign = *largest < 0. ? -1. : 1.;
        }
        v = v * sign;
        const double c = std::abs(scalar), s = std::sqrt(dot(v, v));
        const double half_angle = std::atan2(s, c), stretch = s ? half_angle/s : 1.;
        const double norm = std::sqrt(2*(1+c));
        Quat midpoint;
        Vec3 axis{}, shift;
        for (int i = 0; i < 4; ++i)
            midpoint[i] = (qa[i] + sign*qb[i]) / norm;
        for (int i = 0; i < 3; ++i) {
            axis[i] = s ? v[i]/s : 0.;
            shift[i] = v[i] / (2*(1+c));
        }
        const auto frame = rotation(midpoint);
        const auto chord = inverse_rotate(frame, b.position - a.position);
        const auto dlog = [&](Vec3 x) {
            return x + (x - axis * dot(axis, x)) * (stretch-1);
        };

        Vec3 strain, curvature, force, moment;
        for (int i = 0; i < 3; ++i) {
            strain[i] = chord[i]/h;
            curvature[i] = 2*half_angle * axis[i]/h - natural[i];
        }
        strain[2] -= 1.;
        const bool slack = tension_only && strain[2] < 0.;
        if (slack)
            strain[2] = 0.;
        for (int i = 0; i < 3; ++i) {
            force[i] = linear[i] * strain[i];
            moment[i] = angular[i] * curvature[i];
        }
        energy += dot(strain, force) + dot(curvature, moment);

        // Kelvin-Voigt rates in the moving midpoint frame. The same shift
        // and log derivative enter the transpose map for the end torques.
        if (damping) {
            const auto jump = inverse_rotate(frame, b.omega - a.omega);
            const auto spin = inverse_rotate(frame, b.omega + a.omega) * .5 - cross(shift, jump);
            const auto speed = inverse_rotate(frame, b.velocity - a.velocity) - cross(spin, chord);
            const auto bend = dlog(jump);
            for (int i = 0; i < 3; ++i) {
                force[i] += linear[i] * (damping/h) * speed[i];
                moment[i] += angular[i] * (damping/h) * bend[i];
            }
            if (tension_only && (slack || force[2] < 0.))
                force[2] = 0.;
        }
        const auto couple = cross(chord, force);
        const auto transfer = rotate(frame, dlog(moment) - cross(shift, couple));
        const auto half = rotate(frame, couple) * .5;
        return {rotate(frame, force), half + transfer, half - transfer};
    }

    // Adjacent sections share their end wrench. A stage only projects it
    // into the RHS. Accepted samples can also record each section's outputs.
    double compute(const double *data, const double *u, Index n, double *rhs,
                   double *f = nullptr, double *t = nullptr, double *p = nullptr) const {
        const Index width = Jacobians + 6*n, count = rows.size();
        double energy = 0.;
        const auto finite = [](double x) { return std::isfinite(x); };
        const auto fail = [] {
            py::gil_scoped_acquire gil;
            PyErr_SetString(PyExc_FloatingPointError, "Non-finite beam energy or load");
            throw py::error_already_set();
        };
        const auto store = [&](Index i, Vec3 position, Vec3 force, Vec3 torque) {
            if (!std::all_of(force.begin(), force.end(), finite) || !std::all_of(torque.begin(), torque.end(), finite))
                fail();
            if (p) {
                std::copy_n(position.data(), 3, p + 3*i);
                std::copy_n(force.data(), 3, f + 3*i);
                std::copy_n(torque.data(), 3, t + 3*i);
            }
            if (rhs) {
                const auto v = data + rows[i]*width + Jacobians, w = v + 3*n;
                for (Index j = 0; j < n; ++j)
                    rhs[j] += dot({v[j], v[n+j], v[2*n+j]}, force)
                            + dot({w[j], w[n+j], w[2*n+j]}, torque);
            }
        };
        auto a = section(data + rows.front()*width, u, n);
        Vec3 force{}, torque{};
        for (Index i = 0; i+1 < count; ++i) {
            const auto b = section(data + rows[i+1]*width, u, n);
            const auto pair = element(a, b, energy);
            store(i, a.position, force + pair.force, torque + pair.torque_a);
            force = pair.force * -1.;
            torque = pair.torque_b;
            a = b;
        }
        store(count-1, a.position, force, torque);
        energy *= .5*h;
        if (!finite(energy) || (rhs && !std::all_of(rhs, rhs+n, finite)))
            fail();
        return energy;
    }

    void apply(const double *data, const double *u, double *rhs) const {
        compute(data, u, speed_count, rhs);
    }

    py::tuple operator()(const Array &poses, const Array &speeds, const py::object &loads) const {
        const Index n = speeds.size(), count = rows.size();
        if (speeds.ndim() != 1 || n > (std::numeric_limits<Index>::max() - Jacobians)/6
            || poses.ndim() != 2 || poses.shape(0) != frames || poses.shape(1) != Jacobians + 6*n)
            throw py::value_error("Invalid beam frame or speed shape");
        double *rhs = nullptr;
        if (!loads.is_none()) {
            if (!Array::check_(loads))
                throw py::type_error("Expected a contiguous float64 beam load vector");
            auto array = py::reinterpret_borrow<Array>(loads);
            if (array.ndim() != 1 || array.size() != n)
                throw py::value_error("Invalid beam load shape");
            rhs = array.mutable_data();
        }
        Array forces({count, Index(3)}), torques({count, Index(3)}), positions({count, Index(3)});
        auto f = forces.mutable_data(), t = torques.mutable_data(), p = positions.mutable_data();
        const auto data = poses.data(), u = speeds.data();
        double energy;
        {
            py::gil_scoped_release release;
            energy = compute(data, u, n, rhs, f, t, p);
        }
        return py::make_tuple(forces, torques, energy, positions);
    }
};

inline Plan prepare(Index frames, std::vector<Index> rows, double h, Vec3 linear, Vec3 angular,
                    Vec3 natural, double damping, bool tension_only) {
    if (rows.size() < 2 || !(h > 0.) || !std::isfinite(h))
        throw py::value_error("Invalid beam dimensions");
    for (const auto row : rows)
        if (row < 0 || row >= frames)
            throw py::value_error("Invalid beam frame index");
    return {{}, frames, std::move(rows), h, linear, angular, natural, damping, tension_only};
}

inline void bind(py::module_ &m) {
    py::class_<Plan, std::shared_ptr<Plan>>(m, "Beam", py::module_local())
        .def("__call__", &Plan::operator());
    m.def("prepare_beam", &prepare);
}

} // namespace pm::beam
