#pragma once

#include "cpp_matrix.hpp"

#include <pybind11/stl.h>
#include <algorithm>
#include <cmath>
#include <optional>
#include <vector>

namespace pm::sampled {

namespace py = pybind11;
using Index = std::size_t;

// A held command, exact first-order filter and integral. Trial evaluations
// can revisit any point in the interval without advancing the delay line.
struct Segment {
    double initial, target, tau;
    double start = 0., origin = 0., end = 0.;

    double value(double dt) const {
        return tau ? initial + (initial - target) * std::expm1(-dt / tau) : target;
    }

    std::array<double, 3> motion(double dt) const {
        dt -= start;
        const double speed = value(dt);
        const double distance = target * dt + tau * (initial - speed);
        return {origin + distance, speed, tau ? (target - speed) / tau : 0.};
    }
};

struct Drive {
    Index q, u;
    bool velocity;
    double origin;
    Segment live;
    Index delay, cursor = 0;
    double input = 0., integral = 0.;
    std::vector<double> history;
    std::vector<Segment> segments;

    void advance(double dt) {
        live.initial = live.value(dt);
        if (delay) {
            // 'target' already holds the oldest value of this delay line.
            if (history.size() < delay - 1) {
                history.push_back(input);
            } else if (delay == 1) {
                live.target = input;
            } else {
                live.target = history[cursor];
                history[cursor] = input;
                if (++cursor == history.size()) cursor = 0;
            }
        }
    }

    void accumulate(double dt) {
        if (velocity) {
            const double start = segments.empty() ? 0. : segments.back().end;
            segments.push_back({live.initial, live.target, live.tau, start, integral, start + dt});
        }
        integral += live.motion(dt)[0];
        advance(dt);
    }

    std::array<double, 3> motion(double dt) const {
        if (segments.empty()) return live.motion(dt);
        // At an exact tick boundary use the ending segment, as bisect_left
        // does. The final tick may end a few ulps before the solver endpoint.
        auto it = std::lower_bound(segments.begin(), segments.end(), dt,
                                    [](const Segment &s, double t) { return s.end < t; });
        return (it == segments.end() ? segments.back() : *it).motion(dt);
    }
};

using Port = std::tuple<Index, Index, bool, double, double, Index>;

// One instance per independent sampled coupling. Coefficients change only
// when the 1D network's response changes. The stage and accepted-state solves
// share the same reflected inertia and constraint assembly.
class Boundary {
    Index n_, split_, k_, rows_ = 0;
    std::vector<Drive> drives_;
    std::vector<double> projector_, constraint_, inertia_;
    mutable std::vector<double> efforts_, commands_;
    double duration_ = 0.;

    static void check(const Array &a, Index rows, Index cols = 0) {
        if (a.ndim() != (cols ? 2 : 1) || Index(a.shape(0)) != rows || (cols && Index(a.shape(1)) != cols))
            throw py::value_error("Unexpected sampled interface shape");
    }

    void add(double *matrix, double *rhs, Index stride, double dt, const double *drive) const {
        for (Index i = 0; i < k_; ++i) {
            const auto &line = drives_[i];
            if (line.velocity) {
                efforts_[i] = drive ? drive[i] : 0.;
                commands_[i] = (duration_ ? line.motion(dt) : line.live.motion(dt))[2];
            } else {
                efforts_[i] = duration_ ? line.integral / duration_ : line.live.value(dt);
            }
        }
        for (Index i = 0; i < k_; ++i) {
            const Index u = drives_[i].u;
            double force = 0.;
            for (Index j = 0; j < k_; ++j) {
                force += projector_[i*k_ + j] * efforts_[j];
                matrix[u*stride + drives_[j].u] += inertia_[i*k_ + j];
            }
            rhs[u] += force;
        }
        for (Index i = 0; i < rows_; ++i) {
            double acceleration = 0.;
            for (Index j = 0; j < k_; ++j) {
                const double entry = constraint_[i*k_ + j];
                const Index u = drives_[j].u;
                matrix[(n_+i)*stride + u] = entry;
                matrix[u*stride + n_+i] = -entry;
                acceleration += entry * commands_[j];
            }
            rhs[n_+i] = acceleration;
        }
    }

public:
    Boundary(Index n, Index split, const std::vector<Port> &ports, Index stride, Index ticks)
        : n_(n), split_(split), k_(ports.size()), projector_(k_*k_), constraint_(k_*k_),
          inertia_(k_*k_), efforts_(k_), commands_(k_) {
        if (!k_ || !stride || k_ > n_ || split_ < n_ || n_ > std::numeric_limits<Index>::max() - split_)
            throw py::value_error("Invalid sampled interface dimensions");
        drives_.reserve(k_);
        for (auto [q, u, velocity, origin, tau, delay] : ports) {
            if (q >= split || u >= n || !(tau >= 0.))
                throw py::value_error("Invalid sampled interface port");
            Drive line{q, u, velocity, origin, {0., 0., tau}, delay};
            // Limit reservations to the requested run even for very long
            // delays. Extending end_time later can grow the history as needed.
            if (delay) line.history.reserve(std::min(delay - 1, ticks));
            if (velocity && stride > 1) line.segments.reserve(std::min(stride, ticks));
            drives_.push_back(std::move(line));
        }
    }

    void configure(const Array &projector, const Array &constraint, const Array &inertia) {
        check(projector, k_, k_);
        check(inertia, n_, n_);
        if (constraint.ndim() != 2 || Index(constraint.shape(0)) > k_ || Index(constraint.shape(1)) != k_)
            throw py::value_error("Invalid sampled constraint dimensions");
        rows_ = constraint.shape(0);
        std::copy_n(projector.data(), k_*k_, projector_.data());
        std::copy_n(constraint.data(), rows_*k_, constraint_.data());
        for (Index i = 0; i < k_; ++i)
            for (Index j = 0; j < k_; ++j)
                inertia_[i*k_ + j] = *inertia.data(drives_[i].u, drives_[j].u);
    }

    Index rows() const { return rows_; }
    bool matches(Index n, Index split) const { return n_ == n && split_ == split; }

    void sample(const Array &table, const Array &drive) {
        check(table, k_, k_+3);
        check(drive, k_);
        for (Index i = 0; i < k_; ++i) {
            auto &line = drives_[i];
            line.input = line.velocity ? *table.data(i, 1) : *drive.data(i);
            if (!std::isfinite(line.input)) {
                PyErr_SetString(PyExc_FloatingPointError, "Non-finite sampled drive");
                throw py::error_already_set();
            }
            if (!line.delay) line.live.target = line.input;
        }
    }

    void advance(double dt) {
        for (auto &line : drives_) {
            if (line.velocity) line.origin += line.live.motion(dt)[0];
            line.advance(dt);
        }
    }

    void accumulate(double dt, double duration) {
        for (auto &line : drives_) line.accumulate(dt);
        duration_ = duration;
    }

    void finish() {
        for (auto &line : drives_) {
            if (line.velocity) line.origin += line.integral;
            line.integral = 0.;
            line.segments.clear();
        }
        duration_ = 0.;
    }

    void prescribe(double *y, double dt) const {
        for (const auto &line : drives_) {
            if (!line.velocity) continue;
            const auto motion = duration_ ? line.motion(dt) : line.live.motion(dt);
            y[line.q] = line.origin + motion[0];
            y[split_ + line.u] = motion[1];
        }
    }

    void apply(double *matrix, double *rhs, Index stride, double dt) const {
        if (stride < n_ + rows_) throw py::value_error("Invalid sampled solve dimensions");
        add(matrix, rhs, stride, dt, nullptr);
    }

    // Accepted samples and fallback rates also use this assembly. Keep their
    // scratch separate from the RK stages and from held predictor equations.
    void assemble(const Array &mass, const Array &force, double dt, const std::optional<Array> &drive,
                  Array &matrix, Array &rhs) const {
        const Index size = n_ + rows_;
        check(mass, n_, n_);
        check(force, n_);
        check(matrix, size, size);
        check(rhs, size);
        if (drive) check(*drive, k_);
        auto m = matrix.mutable_data(), f = rhs.mutable_data();
        for (Index i = 0; i < n_; ++i)
            std::copy_n(mass.data(i, 0), n_, m+i*size);
        std::copy_n(force.data(), n_, f);
        // Non-interface entries in the constraint rows stay zero from
        // initialization. All interface entries are overwritten by add().
        add(m, f, size, dt, drive ? drive->data() : nullptr);
    }

    void prescribe_array(Array &state, double dt) const {
        check(state, n_ + split_);
        prescribe(state.mutable_data(), dt);
    }
};

inline void bind(py::module_ &m) {
    py::class_<Boundary>(m, "SampledBoundary", py::module_local())
        .def(py::init<Index, Index, const std::vector<Port> &, Index, Index>())
        .def("configure", &Boundary::configure)
        .def("sample", &Boundary::sample)
        .def("advance", &Boundary::advance)
        .def("accumulate", &Boundary::accumulate)
        .def("finish", &Boundary::finish)
        .def("prescribe", &Boundary::prescribe_array, py::arg("state").noconvert(), py::arg("dt"))
        .def("assemble", &Boundary::assemble, py::arg("mass"), py::arg("rhs"), py::arg("dt"), py::arg("drive"),
             py::arg("matrix").noconvert(), py::arg("out").noconvert());
}

} // namespace pm::sampled
