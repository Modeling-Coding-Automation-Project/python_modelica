#pragma once

#include "cpp_matrix.hpp"
#include "cpp_spatial.hpp"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>

namespace pm::spatial {

// One immutable traversal plan per mechanism. Only the trial state, root
// poses and result buffer vary between evaluations, including parallel ones.
class JointTree : private FrameLayout {
    using Index = pybind11::ssize_t;
    enum Kind { Translation, FixedRotation, Revolute, Prismatic, Universal, Spherical };
    struct Link {
        Index parent, kind, coordinate, speed, shift;
        bool reverse;
        Vec3 offset, axis, second;
        Quat fixed;
    };
    std::vector<Index> roots_;
    std::vector<Link> links_;
    Index n_ = 0, coordinates_ = 0;

    static void add(double *dst, Vec3 value, Index stride = 1) {
        for (int i = 0; i < 3; ++i)
            dst[i * stride] += value[i];
    }

    void translate(double *row, Vec3 displacement) const {
        const auto omega = vec(row + Omega);
        add(row, displacement);
        add(row + Bias, cross(vec(row + Alpha), displacement));
        add(row + Bias, cross(omega, cross(omega, displacement)));
        auto linear = row + Jacobians;
        const auto angular = linear + 3 * n_;
        for (Index j = 0; j < n_; ++j) {
            const Vec3 column{angular[j], angular[n_ + j], angular[2 * n_ + j]};
            add(linear + j, cross(column, displacement), n_);
        }
    }

    static void spin(double *row, Vec3 relative) {
        add(row + Alpha, cross(vec(row + Omega), relative));
        add(row + Omega, relative);
    }

    void revolve(double *row, Vec3 local, Index index, double angle, const double *u) const {
        const auto q = quat(row + Q);
        const auto axis = rotate(rotation(q), local);
        add(row + Jacobians + 3 * n_ + index, axis, n_);
        spin(row, axis * u[index]);
        const auto [x, y, z] = local * std::sin(angle / 2);
        const auto next = product(q, {std::cos(angle / 2), x, y, z});
        std::copy(next.begin(), next.end(), row + Q);
    }

    void spherical(double *row, const Link &link, const double *y, const double *u) const {
        // Trial states between accepted steps need their own normalized quaternion.
        const auto [w, x, iy, z] = quat(y + link.coordinate);
        const double length = std::hypot(std::hypot(w, x), std::hypot(iy, z));
        if (!length || !std::isfinite(length))
            throw pybind11::value_error("Invalid spherical joint quaternion");
        const double scale = link.reverse ? -length : length;
        const Quat delta{w / length, x / scale, iy / scale, z / scale};
        const auto q = quat(row + Q);
        const auto next = product(q, delta);
        std::copy(next.begin(), next.end(), row + Q);
        // All three speeds are resolved in frame A, including when B is the parent.
        const auto axes = rotation(link.reverse ? next : q);
        Vec3 relative{};
        for (int i = 0; i < 3; ++i) {
            const auto axis = link.reverse ? axes[i] * -1 : axes[i];
            add(row + Jacobians + 3 * n_ + link.speed + i, axis, n_);
            relative = relative + axis * u[link.speed + i];
        }
        spin(row, relative);
    }

    void follow(double *row, const Link &link, const double *y, const double *u) const {
        const auto q = quat(row + Q);
        if (link.shift > 0)
            translate(row, rotate(rotation(q), link.offset));
        if (link.kind == Prismatic) {
            const auto r = rotation(q);
            translate(row, rotate(r, link.offset + link.axis * y[link.coordinate]));
            const auto axis = rotate(r, link.axis);
            add(row + Jacobians + link.speed, axis, n_);
            add(row + Bias, cross(vec(row + Omega), axis * u[link.speed]) * 2);
        } else if (link.kind == Revolute) {
            revolve(row, link.axis, link.speed, y[link.coordinate], u);
        } else if (link.kind == Universal) {
            // Each rotation uses the orientation and angular velocity left by the previous one.
            for (int i : {int(link.reverse), int(!link.reverse)})
                revolve(row, i ? link.second : link.axis, link.speed + i, y[link.coordinate + i], u);
        } else if (link.kind == Spherical) {
            spherical(row, link, y, u);
        } else if (link.kind == FixedRotation) {
            const auto next = product(q, link.fixed);
            std::copy(next.begin(), next.end(), row + Q);
        }
        // Reversing a link undoes its rotation before its translation.
        if (link.shift < 0)
            translate(row, rotate(rotation(quat(row + Q)), link.offset));
    }

public:
    using Indices = pybind11::array_t<std::int64_t, pybind11::array::c_style>;

    JointTree(const Indices &root_rates, const Indices &links, const Array &offsets,
              const Array &rotations, const Array &axes, int split = 0) {
        if (root_rates.ndim() != 1 || root_rates.size() == 0 || links.ndim() != 2 || links.shape(1) != 5)
            throw pybind11::value_error("Invalid joint tree shape");
        const auto count = links.shape(0);
        auto matches = [count](const Array &a, int width) {
            return a.ndim() == 2 && a.shape(0) == count && a.shape(1) == width;
        };
        if (!matches(offsets, 3) || !matches(rotations, 4) || !(matches(axes, 3) || matches(axes, 6)))
            throw pybind11::value_error("Invalid joint geometry shape");

        // Match _State's packing. Each floating root has seven coordinates
        // but only six speeds. Each spherical joint has four and three.
        for (Index i = 0; i < root_rates.size(); ++i) {
            const auto start = root_rates.data()[i];
            if (start != -1) {
                if (start != n_)
                    throw pybind11::value_error("Invalid root speed index");
                coordinates_ += 7;
                n_ += 6;
            }
            roots_.push_back(start);
        }
        for (Index i = 0; i < count; ++i) {
            const auto p = links.data(i, 0);
            if (p[0] < 0 || p[0] >= root_rates.size() + i || p[1] < Translation || p[1] > Spherical
                || p[2] != coordinates_ || p[3] != n_ || p[4] < -1 || p[4] > 1
                || (p[1] == Prismatic && p[4] != 0) || (p[1] == Universal && axes.shape(1) != 6))
                throw pybind11::value_error("Invalid joint tree link");
            const auto offset = vec(offsets.data(i, 0));
            const auto second = p[1] == Universal ? vec(axes.data(i, 3)) : Vec3{};
            links_.push_back({p[0], p[1], p[2], p[3], offset == Vec3{} ? 0 : p[4], p[4] < 0,
                              offset, vec(axes.data(i, 0)), second, quat(rotations.data(i, 0))});
            const auto speeds = p[1] == Spherical ? 3 : p[1] == Universal ? 2 : p[1] >= Revolute ? 1 : 0;
            coordinates_ += p[1] == Spherical ? 4 : speeds;
            n_ += speeds;
        }
        // First-order internal states (e.g. tread slip) follow the joint
        // coordinates. Only the velocity offset changes, never the Jacobians.
        if (split) {
            if (split < coordinates_)
                throw pybind11::value_error("Invalid speed offset");
            coordinates_ = split;
        }
    }

    Array compute(const Array &state, const Array &positions, const Array &orientations) const {
        const Index roots = roots_.size();
        if (state.ndim() != 1 || state.size() != coordinates_ + n_
            || positions.ndim() != 2 || positions.shape(0) != roots || positions.shape(1) != 3
            || orientations.ndim() != 2 || orientations.shape(0) != roots || orientations.shape(1) != 4)
            throw pybind11::value_error("Invalid state or root pose shape");
        const Index width = Jacobians + 6 * n_;
        Array result({roots + Index(links_.size()), width});
        auto out = result.mutable_data();
        const auto y = state.data(), u = y + coordinates_;
        const auto pos = positions.data(), orientation = orientations.data();
        {
            pybind11::gil_scoped_release release;
            auto row = out;
            for (Index i = 0; i < roots; ++i, row += width) {
                std::copy_n(pos + 3 * i, 3, row);
                std::copy_n(orientation + 4 * i, 4, row + Q);
                std::fill(row + Omega, row + width, 0.);
                const auto start = roots_[i];
                if (start >= 0) {
                    // Identity columns for free translation and rotation.
                    for (int k = 0; k < 6; ++k)
                        row[Jacobians + k * n_ + start + k] = 1.;
                    std::copy_n(u + start + 3, 3, row + Omega);
                }
            }
            for (const auto &link : links_) {
                std::copy_n(out + width * link.parent, width, row);
                follow(row, link, y, u);
                row += width;
            }
        }
        return result;
    }
};

} // namespace pm::spatial

namespace pm {

inline void bind_kinematics(pybind11::module_ &m) {
    using Tree = spatial::JointTree;
    using Indices = Tree::Indices;
    pybind11::class_<Tree>(m, "JointTree", pybind11::module_local())
        .def(pybind11::init<const Indices &, const Indices &, const Array &, const Array &, const Array &>())
        .def(pybind11::init<const Indices &, const Indices &, const Array &, const Array &, const Array &, int>())
        .def("__call__", &Tree::compute);
}

} // namespace pm
