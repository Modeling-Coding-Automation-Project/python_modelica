#pragma once

#include "cpp_rk45.hpp"
#include "cpp_radau.hpp"
#include <pybind11/numpy.h>
#include <pybind11/stl.h>

namespace pm::adaptive {

namespace py = pybind11;
using Array = py::array_t<double, py::array::c_style | py::array::forcecast>;

// The model supplies just dy/dt. Each stage argument owns its memory so
// callbacks retaining state views cannot alias a subsequent trial.
struct Derivative {
    const py::function& function;

    void operator()(double t, const Vector& y, Vector& result) const {
        const auto n = static_cast<py::ssize_t>(y.size());
        const auto values = Array::ensure(function(t, Array(n, y.data())));
        if (!values || values.ndim() != 1 || values.size() != n)
            throw py::value_error("Expected one derivative per state");
        const double* f = values.data();
        for (std::size_t i = 0; i < y.size(); ++i) {
            if (!std::isfinite(f[i])) throw Failure("Non-finite derivative");
            result[i] = f[i];
        }
    }
};

// Consume only requested times in accepted steps. No trajectory of internal
// states is kept, and requesting samples never shortens an integration step.
struct Samples {
    bool enabled;
    const double* times;
    py::ssize_t count;
    double* row;
    py::ssize_t index = 0;

    void operator()(double t, double next, const Vector& y, const Vector& coefficients) {
        const auto order = coefficients.size() / y.size();
        while (index < count && times[index] <= next) {
            const double x = (times[index++] - t) / (next - t);
            const double* q = coefficients.data();
            for (double v : y) {
                double sum = 0., power = x;
                for (std::size_t j = 0; j < order; ++j) {
                    sum += *q++ * power;
                    power *= x;
                }
                *row++ = v + sum;
            }
        }
        enabled = index < count;
    }
};

inline py::tuple integrate(const std::string& method, const py::function& callback,
                           double t, const Array& state, double end, double max_step,
                           double rtol, double atol, const py::object& times,
                           const radau_detail::JacobianPlan* plan) {
    if (state.ndim() != 1 || !state.size() || !std::isfinite(t) || !std::isfinite(end) ||
        !(t < end && max_step > 0 && rtol > 0 && atol > 0))
        throw py::value_error("Invalid integration interval, state or tolerance");
    Vector y(state.data(), state.data() + state.size());
    for (double v : y)
        if (!std::isfinite(v)) throw Failure("Non-finite initial state");
    rtol = std::max(rtol, 100. * std::numeric_limits<double>::epsilon());
    Derivative rate{callback};
    Samples output{};
    Array grid, observations;
    if (!times.is_none()) {
        grid = Array::ensure(times);
        if (!grid || grid.ndim() != 1)
            throw py::value_error("Expected a vector of sample times");
        double previous = t;
        for (py::ssize_t i = 0; i < grid.size(); ++i) {
            const double value = grid.data()[i];
            if (!(previous <= value && value <= end))
                throw py::value_error("Invalid sample time");
            previous = value;
        }
        observations = Array({grid.size(), state.size()});
        output = {grid.size() > 0, grid.data(), grid.size(), observations.mutable_data()};
    }
    if (method == "RK45")
        rk45(rate, t, y, end, max_step, rtol, atol, output);
    else if (method == "Radau")
        radau(rate, t, y, end, max_step, rtol, atol, output, plan);
    else
        throw py::value_error("Unknown adaptive integrator");
    if (output.index != output.count) throw Failure("Incomplete integration interval");
    return py::make_tuple(Array(state.size(), y.data()), observations);
}

inline void bind(py::module_& m) {
    py::register_local_exception<Failure>(m, "IntegrationError", PyExc_ValueError);
    using Plan = radau_detail::JacobianPlan;
    py::class_<Plan>(m, "RadauPlan", py::module_local())
        .def(py::init<const Plan::Rows&, const std::vector<Plan::Gate>&>(),
             py::arg("dependencies"), py::arg("gates") = py::tuple())
        .def_readonly("size", &Plan::n)
        .def_property_readonly("nnz", [](const Plan& p) { return p.pattern.rows.size(); })
        .def_property_readonly("sparse", &Plan::sparse)
        .def_property_readonly("colors", &Plan::colors);
    m.def("integrate", &integrate, py::arg("method"), py::arg("callback"), py::arg("t"),
          py::arg("state"), py::arg("end"), py::arg("max_step"), py::arg("rtol"),
          py::arg("atol"), py::arg("times"), py::arg("plan") = nullptr);
}

} // namespace pm::adaptive
