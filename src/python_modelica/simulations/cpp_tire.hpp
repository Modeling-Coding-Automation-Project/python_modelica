#pragma once

#include "cpp_matrix.hpp"
#include "cpp_road.hpp"
#include "cpp_tire_laws.hpp"

#include <pybind11/stl.h>
#include <algorithm>
#include <limits>
#include <memory>
#include <tuple>
#include <vector>

namespace pm::tire {

namespace py = pybind11;
using namespace pm::spatial;
using Index = py::ssize_t;

struct Wheel {
    Parameters parameters;
    Surface surface;
    // The surface and reaction connector may be separated by fixed transforms.
    Index hub, road, ground, mesh;
    Index slip, angle;
};

// Read directly from the same frame rows as the rigid-body assembly.
struct Plan : FrameLayout {
    Index frames, split;
    std::vector<Road> meshes;
    std::vector<Wheel> wheels;
    Index speed_count = -1;

    void check(Index n, Index offset, Index frame_count) {
        if (frames != frame_count || split != offset || n <= 0 || split < n ||
            n > (std::numeric_limits<Index>::max() - Jacobians)/6 ||
            (speed_count >= 0 && n != speed_count))
            throw py::value_error("Invalid tire stepper dimensions");
        if (speed_count < 0)
            speed_count = n;
    }

    static Vec3 velocity(const double *frame, const double *u, Index n) {
        Vec3 result{};
        const auto jac = frame + Jacobians;
        for (int i = 0; i < 3; ++i)
            for (Index j = 0; j < n; ++j)
                result[i] += jac[i*n+j] * u[j];
        return result;
    }

    static void project(const double *frame, Index n, Vec3 force, Vec3 torque, double sign, double *rhs) {
        const auto v = frame + Jacobians, w = v + 3*n;
        for (Index j = 0; j < n; ++j)
            rhs[j] += sign * (dot({v[j], v[n+j], v[2*n+j]}, force) +
                              dot({w[j], w[n+j], w[2*n+j]}, torque));
    }

    Load evaluate(const Wheel &wheel, const double *data, const double *y, Index n,
                  mesh::Bvh::Overflow *queue) const {
        const auto width = Jacobians + 6*n;
        const auto hub = data + wheel.hub*width, u = y + split;
        const auto axle = rotation(quat(hub + Q))[1];
        const auto v = velocity(hub, u, n), omega = vec(hub + Omega);
        const double slip = wheel.slip < 0 ? 0. : y[wheel.slip];
        const double angle = wheel.angle < 0 ? 0. : y[wheel.angle];
        if (wheel.road < 0)
            return load(wheel.parameters, wheel.surface, vec(hub), axle, v, omega, std::nullopt, slip, angle);

        const auto road = data + wheel.road*width;
        const auto spin = vec(road + Omega), arm = vec(hub) - vec(road);
        const auto relative = v - (velocity(road, u, n) + cross(spin, arm));
        auto axes = rotation(quat(road + Q));
        auto position = inverse_rotate(axes, arm);
        std::optional<double> edge;
        if (wheel.mesh >= 0) {
            const auto [height, tangent, outside] = meshes[wheel.mesh].contact(
                position, inverse_rotate(axes, axle), wheel.parameters.radius, queue);
            position[2] = height;
            edge = outside;
            axes = {rotate(axes, tangent[0]), rotate(axes, tangent[1]), rotate(axes, tangent[2])};
        }
        auto result = load(wheel.parameters, wheel.surface, position, inverse_rotate(axes, axle),
                           inverse_rotate(axes, relative), inverse_rotate(axes, omega - spin), edge, slip, angle);
        result.force = rotate(axes, result.force);
        result.torque = rotate(axes, result.torque);
        return result;
    }

    void compute(const double *data, const double *y, Index n, double *dy, double *rhs, double *row,
                 mesh::Bvh::Overflow *queue) const {
        for (const auto &wheel : wheels) {
            const auto f = evaluate(wheel, data, y, n, queue);
            if (dy) {
                if (wheel.slip >= 0) dy[wheel.slip] = f.slip_rate;
                if (wheel.angle >= 0) dy[wheel.angle] = f.angle_rate;
            }
            if (rhs) {
                const auto hub = data + wheel.hub*(Jacobians + 6*n);
                project(hub, n, f.force, f.torque, 1., rhs);
                if (wheel.ground >= 0) {
                    const auto ground = data + wheel.ground*(Jacobians + 6*n);
                    const auto moment = f.torque + cross(vec(hub) - vec(ground), f.force);
                    project(ground, n, f.force, moment, -1., rhs);
                }
            }
            if (row) {
                row = std::copy(f.force.begin(), f.force.end(), row);
                row = std::copy(f.torque.begin(), f.torque.end(), row);
                row = std::copy(f.signals.begin(), f.signals.end(), row);
            }
        }
    }

    void apply(const double *data, const double *y, double *dy, double *rhs,
               mesh::Bvh::Overflow *queue = nullptr) const {
        compute(data, y, speed_count, dy, rhs, nullptr, queue);
    }

    static double *output(const py::object &value, Index size) {
        if (value.is_none()) return nullptr;
        if (!Array::check_(value))
            throw py::type_error("Expected a contiguous float64 tire output vector");
        auto array = py::reinterpret_borrow<Array>(value);
        if (array.ndim() != 1 || array.size() != size)
            throw py::value_error("Invalid tire output shape");
        return array.mutable_data();
    }

    py::object operator()(const Array &poses, const Array &state, const py::object &rates,
                          const py::object &loads, bool observe) const {
        const Index n = state.size() - split;
        if (state.ndim() != 1 || n < 0 || n > (std::numeric_limits<Index>::max() - Jacobians)/6 ||
            poses.ndim() != 2 || poses.shape(0) != frames || poses.shape(1) != Jacobians + 6*n)
            throw py::value_error("Invalid tire frame or state shape");
        const auto data = poses.data(), y = state.data();
        auto dy = output(rates, state.size()), rhs = output(loads, n);
        // Only accepted samples need the world wrench and wheel-axis measurements.
        py::object result = py::none();
        double *row = nullptr;
        if (observe) {
            Array values({Index(wheels.size()), Index(18)});
            row = values.mutable_data();
            result = std::move(values);
        }
        {
            py::gil_scoped_release release;
            compute(data, y, n, dy, rhs, row, nullptr);
        }
        return result;
    }
};

using WheelInput = std::tuple<std::string, py::dict, std::array<Index, 3>, std::array<Index, 2>,
                              double, std::vector<Vec3>, std::array<double, 2>, Index>;
using MeshInput = std::pair<Array, Road::Faces>;

inline Plan prepare(Index frames, Index split, const std::vector<WheelInput> &inputs,
                    const std::vector<MeshInput> &meshes) {
    Plan batch{{}, frames, split, {}, {}};
    batch.meshes.reserve(meshes.size());
    for (const auto &[vertices, faces] : meshes)
        batch.meshes.emplace_back(vertices, faces);
    for (const auto &[kind, values, nodes, states, height, edges, radii, mesh] : inputs) {
        const auto [hub, road, ground] = nodes;
        const auto [slip, angle] = states;
        if (hub < 0 || hub >= frames || road < -1 || road >= frames || ground < -1 || ground >= frames ||
            mesh < -1 || mesh >= Index(meshes.size()) || (mesh >= 0 && road < 0))
            throw py::value_error("Invalid tire frame or mesh index");
        Parameters p(values, kind);
        if (split < 0 || slip < -1 || slip >= split || angle < -1 || angle >= split ||
            (slip >= 0) != bool(p.relaxation_x) || (angle >= 0) != bool(p.relaxation_y))
            throw py::value_error("Invalid tire relaxation state");
        batch.wheels.push_back({p, {height, edges, radii}, hub, road, ground, mesh, slip, angle});
    }
    return batch;
}

inline void bind(py::module_ &m) {
    py::class_<Plan, std::shared_ptr<Plan>>(m, "TireBatch", py::module_local())
        .def("__call__", &Plan::operator());
    m.def("prepare_tires", &prepare);
}

} // namespace pm::tire
