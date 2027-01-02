#pragma once

#include "cpp_beam.hpp"
#include "cpp_contact.hpp"
#include "cpp_dynamics.hpp"
#include "cpp_fixed.hpp"
#include "cpp_kinematics.hpp"
#include "cpp_sampled.hpp"
#include "cpp_tire.hpp"

namespace pm::fixed {

using namespace pm::spatial;
using Index = std::size_t;

template<class T>
using Ptr = std::shared_ptr<T>;

// A simulator owns one plan. Only the numerical matrix layout is specialized
// by the existing LU generator. Topology, load laws and stage data are live.
using Wing = std::tuple<Index, Vec3, std::array<double, 7>>;
using Gas = std::tuple<Index, bool, Vec3>;

class Motion : private FrameLayout {
    Ptr<JointTree> tree;
    Ptr<dynamics::Assembly> assembly;
    Ptr<MotionSolver> solver;
    Index n, split, width;
    Vec3 gravity;
    std::vector<double> positions, orientations;
    std::vector<dynamics::Wrench> loads;
    std::vector<Index> ports;
    std::vector<Wing> wings;
    std::vector<Gas> gas;
    std::vector<double> incidence;
    std::vector<Ptr<beam::Plan>> beams;
    Ptr<tire::Plan> tires;
    mesh::Bvh::Overflow road_queue;
    Ptr<contact::Batch> contacts;
    contact::Workspace workspace;
    dynamics::Scratch scratch;
    Integrator integrator;
    Array frames, speeds, force;
    std::vector<double> matrix, solution;

    // Evaluate velocity-dependent forces at the trial pose. Wind is in
    // world axes, while incidence and the nozzle axis are local to the body.
    void air_loads(const double *data, const double *u, const double *flow, double *rhs) const {
        const auto frame = [&](Index row) { return data + row*(Jacobians + 6*n); };
        const auto velocity = [&](const double *row) {
            Vec3 v{};
            for (Index i = 0; i < n; ++i)
                v = v + assembly->column(row+Jacobians, i) * u[i];
            return v;
        };
        const auto apply = [&](const double *row, Vec3 f) {
            for (Index i = 0; i < n; ++i)
                rhs[i] += dot(assembly->column(row+Jacobians, i), f);
        };
        for (Index i = 0; i < wings.size(); ++i) {
            const auto &[row, wind, coefficients] = wings[i];
            const auto &[rho, area, cl0, slope, limit, cd0, k] = coefficients;
            const auto p = frame(row);
            const auto axes = rotation(quat(p+Q));
            const auto v = inverse_rotate(axes, velocity(p) - wind);
            const double x = v[0], z = v[2], speed = std::hypot(x, z);
            if (!speed) continue;
            constexpr double pi = 3.14159265358979323846;
            const double alpha = std::remainder(std::atan2(-z, x) + incidence[i], 2*pi);
            const double cl = std::clamp(cl0 + slope*alpha, -limit, limit)
                              * std::clamp(2. - std::abs(alpha)*(4./pi), 0., 1.);
            const double scale = .5*rho*area*(speed*speed);
            const double lift = scale*cl, drag = scale*(cd0 + k*(cl*cl));
            apply(p, rotate(axes, {(-z*lift - x*drag)/speed, 0., (x*lift - z*drag)/speed}));
        }
        for (Index i = 0; i < gas.size(); ++i) {
            const auto &[row, intake, direction] = gas[i];
            const auto p = frame(row);
            apply(p, intake ? (velocity(p) - direction) * -std::max(0., flow[i])
                            : rotate(rotation(quat(p+Q)), direction) * flow[i]);
        }
    }

    // With 1D transfer unknowns L, the extra equations are
    // B a + (I - response) L = effort. B selects the interface speeds.
    void couple(const double *table, double *rhs) {
        const auto count = ports.size();
        for (Index i = 0; i < count; ++i, table += count+3) {
            const Index u = ports[i], row = n+i;
            rhs[u] += table[2];
            rhs[row] = table[2];
            matrix[row*width+u] = 1.;
            for (Index j = 0; j < count; ++j) {
                matrix[u*width+n+j] = -table[3+j];
                matrix[row*width+n+j] = (i == j ? 1. : 0.) - table[3+j];
            }
        }
    }

    // Keep the rank test and cut-joint angle recovery of the loop solver.
    // It can request a reference SVD near singular configurations.
    void constrain(const py::object &loop, double dt, const double *u, double *rhs) {
        py::gil_scoped_acquire gil;
        std::copy_n(u, n, speeds.mutable_data());
        auto result = loop(frames, speeds, force, dt).cast<py::tuple>();
        auto rows = result[0].cast<Array>(), target = result[1].cast<Array>();
        const auto offset = n + ports.size(), rank = width - offset;
        if (rows.ndim() != 2 || Index(rows.shape(0)) != rank || Index(rows.shape(1)) != n ||
            target.ndim() != 1 || Index(target.size()) != rank)
            throw py::value_error("Invalid loop rank or constraint shape");
        for (Index i = 0; i < rank; ++i) {
            rhs[offset+i] = target.data()[i];
            for (Index j = 0; j < n; ++j) {
                const double a = rows.data()[i*n+j];
                matrix[(offset+i)*width+j] = a;
                matrix[j*width+offset+i] = -a;
            }
        }
    }

    bool evaluate(const double *y, double *dy, double dt, double h, sampled::Boundary *boundary,
                  const double *table, const double *flow, const py::object *loop) {
        const auto u = y + split;
        auto data = frames.mutable_data(), rhs = force.mutable_data();
        std::fill_n(dy, split, 0.);
        tree->rates(y, dy);
        tree->update_roots(y, positions.data(), orientations.data());
        tree->traverse(y, positions.data(), orientations.data(), data);
        std::fill(matrix.begin(), matrix.end(), 0.);
        std::fill_n(rhs, width, 0.);
        assembly->contribute(data, gravity, matrix.data(), rhs, width, scratch);
        assembly->apply(data, y, loads, rhs);
        for (auto &beam : beams) beam->apply(data, u, rhs);
        if (tires) tires->apply(data, y, dy, rhs, &road_queue);
        if (!wings.empty() || !gas.empty()) air_loads(data, u, flow, rhs);
        if (contacts && !workspace.apply(*contacts, data, u, rhs, h)) {
            ++fallbacks;
            return false;
        }
        if (boundary) boundary->apply(matrix.data(), rhs, width, dt);
        if (table) couple(table, rhs);
        if (loop) constrain(*loop, dt, u, rhs);
        finite(matrix.data(), matrix.size(), "Non-finite multibody mass or load");
        finite(rhs, width, "Non-finite multibody mass or load");
        if (contacts && workspace.active()) {
            workspace.solve(*solver, matrix.data(), rhs, solution.data());
        } else {
            solver->factor(matrix.data());
            solver->solve_columns(rhs, solution.data(), 1);
        }
        std::copy_n(solution.data(), n, dy + split);
        ++stages;
        return true;
    }

public:
    Index steps = 0, stages = 0, fallbacks = 0;
    Index capacity() const { return workspace.capacity(); }
    Index growths() const { return workspace.growths(); }

    Motion(Ptr<JointTree> traversal, Ptr<dynamics::Assembly> bodies, Ptr<MotionSolver> lu,
           const Array &origins, const Array &initial, Vec3 g, const std::vector<Index> &sources,
           std::vector<Index> interfaces)
        : tree(std::move(traversal)), assembly(std::move(bodies)), solver(std::move(lu)),
          n(tree->speeds()), split(tree->split()), width(solver->size()), gravity(g),
          ports(std::move(interfaces)), scratch(n), integrator(split+n),
          frames({tree->frames(), py::ssize_t(Jacobians + 6*n)}), speeds(n), force(width),
          matrix(width*width), solution(width) {
        if (tree->speeds() != assembly->n || tree->split() != assembly->split ||
            tree->frames() != assembly->frames || width < n + ports.size() ||
            origins.ndim() != 2 || origins.shape(0) != tree->roots() || origins.shape(1) != 3 ||
            initial.ndim() != 2 || initial.shape(0) != tree->roots() || initial.shape(1) != 4)
            throw py::value_error("Incompatible mechanism layout");
        positions.assign(origins.data(), origins.data()+origins.size());
        orientations.assign(initial.data(), initial.data()+initial.size());
        for (auto row : sources) {
            assembly->check_frame(row);
            loads.emplace_back(row, Vec3{}, Vec3{});
        }
        for (auto port : ports)
            if (port >= n) throw py::value_error("Invalid interface speed");
    }

    void bind(std::vector<Ptr<beam::Plan>> rods, Ptr<tire::Plan> wheels,
              Ptr<contact::Batch> batch, const std::vector<Index> &rows) {
        for (auto &beam : rods) {
            if (!beam) throw py::value_error("Missing beam plan");
            beam->check(n, split, tree->frames());
        }
        if (wheels) wheels->check(n, split, tree->frames());
        if (batch) {
            for (auto row : rows) assembly->check_frame(row);
            workspace.prepare(*batch, rows, n, width);
        }
        beams = std::move(rods);
        tires = std::move(wheels);
        contacts = std::move(batch);
    }

    void air(std::vector<Wing> surfaces, std::vector<Gas> mounts) {
        for (const auto &wing : surfaces) assembly->check_frame(std::get<0>(wing));
        for (const auto &mount : mounts) assembly->check_frame(std::get<0>(mount));
        wings = std::move(surfaces);
        gas = std::move(mounts);
        incidence.resize(wings.size());
    }

    void set_loads(const Array &values, const Array &angles) {
        if (angles.ndim() != 1 || Index(angles.size()) != wings.size())
            throw py::value_error("Invalid wing incidence");
        std::copy_n(angles.data(), angles.size(), incidence.begin());
        if (values.ndim() != 2 || Index(values.shape(0)) != loads.size() || values.shape(1) != 6)
            throw py::value_error("Invalid applied loads");
        const auto data = values.data();
        for (Index i = 0; i < loads.size(); ++i) {
            std::get<1>(loads[i]) = vec(data + 6*i);
            std::get<2>(loads[i]) = vec(data + 6*i + 3);
        }
    }

    bool step(bool rk4, double h, Array &state, sampled::Boundary *boundary) {
        if (state.ndim() != 1 || Index(state.size()) != split+n || !ports.empty() || !gas.empty())
            throw py::value_error("Invalid spatial state");
        if (boundary && !boundary->matches(n, split))
            throw py::value_error("Invalid sampled boundary");
        if (width != n + (boundary ? boundary->rows() : 0)) return false;
        auto y = state.mutable_data();
        py::gil_scoped_release release;
        auto rate = [&](double dt, double *trial, double *dy) {
            if (boundary) boundary->prescribe(trial, dt);
            return evaluate(trial, dy, dt, h, boundary, nullptr, nullptr, nullptr);
        };
        auto result = integrator.advance(rk4, rate, 0., y, h);
        if (!result) return false;
        if (boundary) boundary->prescribe(result, h);
        tree->normalize(result);
        std::copy_n(result, split+n, y);
        ++steps;
        return true;
    }

    // The scalar rate evaluator can depend on the instantaneous reaction.
    // Exchange only the boundary table and solution, never intermediate poses.
    bool rates(const Array &state, double dt, double h, const Array &table, const Array &flow, Array &dy,
               Array &transfer, const py::object &loop) {
        const auto k = ports.size();
        if (state.ndim() != 1 || Index(state.size()) != split+n || dy.ndim() != 1 ||
            flow.ndim() != 1 || Index(flow.size()) != gas.size() ||
            dy.size() != state.size() || table.ndim() != 2 || Index(table.shape(0)) != k ||
            Index(table.shape(1)) != k+3 || transfer.ndim() != 1 || Index(transfer.size()) != k ||
            (loop.is_none() && width != n+k))
            throw py::value_error("Invalid coupled stage dimensions");
        auto condition = loop.is_none() ? nullptr : &loop;
        auto out = dy.mutable_data(), effort = transfer.mutable_data();
        py::gil_scoped_release release;
        if (!evaluate(state.data(), out, dt, h, nullptr, table.data(), flow.data(), condition)) return false;
        std::copy_n(solution.data()+n, k, effort);
        return true;
    }
};

inline void bind(py::module_ &m) {
    py::class_<MotionSolver, Ptr<MotionSolver>>(m, "MotionSolver", py::module_local());
    py::class_<Integrator>(m, "FixedIntegrator", py::module_local())
        .def(py::init<Index>())
        .def("integrate", &Integrator::integrate);
    py::class_<Motion>(m, "MotionStep", py::module_local())
        .def(py::init<Ptr<JointTree>, Ptr<dynamics::Assembly>, Ptr<MotionSolver>,
                      const Array &, const Array &, Vec3, const std::vector<Index> &, std::vector<Index>>(),
             py::arg("tree").none(false), py::arg("assembly").none(false), py::arg("solver").none(false),
             py::arg("positions"), py::arg("orientations"), py::arg("gravity"), py::arg("sources"), py::arg("ports"))
        .def("bind", &Motion::bind)
        .def("air", &Motion::air)
        .def("set_loads", &Motion::set_loads)
        .def("step", &Motion::step, py::arg("rk4"), py::arg("h"), py::arg("state").noconvert(), py::arg("boundary"))
        .def("rates", &Motion::rates, py::arg("state"), py::arg("dt"), py::arg("h"), py::arg("table"), py::arg("flow"),
             py::arg("dy").noconvert(), py::arg("transfer").noconvert(), py::arg("loop"))
        .def_readonly("steps", &Motion::steps)
        .def_readonly("stages", &Motion::stages)
        .def_readonly("fallbacks", &Motion::fallbacks)
        .def_property_readonly("capacity", &Motion::capacity)
        .def_property_readonly("growths", &Motion::growths);
}

} // namespace pm::fixed
