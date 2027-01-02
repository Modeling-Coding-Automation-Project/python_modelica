#pragma once

#include "cpp_matrix.hpp"
#include <cmath>
#include <vector>

namespace pm::fixed {

namespace py = pybind11;

inline void finite(const double *data, std::size_t count, const char *message) {
    for (std::size_t i = 0; i < count; ++i)
        if (!std::isfinite(data[i])) {
            py::gil_scoped_acquire gil;
            PyErr_SetString(PyExc_FloatingPointError, message);
            throw py::error_already_set();
        }
}

// Same stage times and operation order as simulator.euler and simulator.rk4.
// A rejected native stage may request the general path. The input remains
// untouched until all stages (including boundary conditions) have succeeded.
class Integrator {
    Array trial_;
    std::vector<double> k_, sum_;
public:
    explicit Integrator(std::size_t size) : trial_(size), k_(size), sum_(size) {}

    template<class Rate>
    double *advance(bool rk4, Rate rate, double start, const double *y, double end) {
        const auto n = k_.size();
        const double h = end - start, mid = start + h / 2;
        double *trial = trial_.mutable_data();
        std::copy_n(y, n, trial);
        if (!rate(start, trial, k_.data())) return nullptr;
        if (rk4) {
            for (std::size_t i = 0; i < n; ++i) {
                sum_[i] = k_[i];
                trial[i] = y[i] + h * k_[i] / 2;
            }
            for (int stage = 2; stage <= 3; ++stage) {
                if (!rate(mid, trial, k_.data())) return nullptr;
                for (std::size_t i = 0; i < n; ++i) {
                    sum_[i] += 2 * k_[i];
                    trial[i] = y[i] + h * k_[i] / (stage == 2 ? 2 : 1);
                }
            }
            if (!rate(end, trial, k_.data())) return nullptr;
            for (std::size_t i = 0; i < n; ++i)
                trial[i] = y[i] + h * (sum_[i] + k_[i]) / 6;
        } else {
            for (std::size_t i = 0; i < n; ++i)
                trial[i] = y[i] + h * k_[i];
        }
        finite(trial, n, "Non-finite multibody state");
        return trial;
    }

    // Mixed 1D equations and loop projection can require a Python rate
    // function. Reuse the same integrator and stage array across calls.
    Array integrate(bool rk4, const py::function &rate, double start, const Array &state, double end) {
        if (state.ndim() != 1 || std::size_t(state.size()) != k_.size())
            throw py::value_error("Invalid fixed-step state shape");
        auto evaluate = [&](double t, double *, double *k) {
            auto dy = rate(t, trial_).cast<Array>();
            if (dy.ndim() != 1 || dy.size() != state.size())
                throw py::value_error("Invalid fixed-step rate shape");
            std::copy_n(dy.data(), dy.size(), k);
            return true;
        };
        auto values = advance(rk4, evaluate, start, state.data(), end);
        // A pulse or brake event may retain several candidate end states.
        return Array(state.size(), values);
    }
};

} // namespace pm::fixed
