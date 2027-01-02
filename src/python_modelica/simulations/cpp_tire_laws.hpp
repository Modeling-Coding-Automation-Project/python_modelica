#pragma once

#include "cpp_spatial.hpp"

#include <pybind11/pybind11.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <limits>
#include <optional>
#include <string>
#include <vector>

namespace pm::tire {

using spatial::Vec3;

struct MagicCurve {
    double b, c, d, e;

    double operator()(double slip) const {
        const double x = b * slip;
        return d * std::sin(c * std::atan(x - e * (x - std::atan(x))));
    }
};

enum class Law { MagicFormula, Fiala, Brush };

// Copy coefficients once when binding the wheel. Stage evaluations use only
// numerical data and the relaxation states belonging to the current trial.
struct Parameters {
    Law law;
    double radius, k, c, low, slip_min, slip_max, rolling_resistance, trail;
    MagicCurve longitudinal{}, lateral{};
    double cx{}, cy{}, mu_static{}, mu_sliding{}, relaxation_x{}, relaxation_y{};
    double camber_stiffness{}, nominal_load{};

    Parameters(const pybind11::dict &p, const std::string &kind) {
        const auto read = [&](const char *key) { return p[key].cast<double>(); };
        radius = read("radius");
        k = read("k");
        c = read("c");
        low = read("vLow");
        slip_min = read("slipMin");
        slip_max = read("slipMax");
        rolling_resistance = read("rollingResistance");
        trail = read("trail");
        if (kind == "MagicFormulaTire3D") {
            law = Law::MagicFormula;
            longitudinal = {read("B"), read("C"), read("D"), read("E")};
            lateral = {read("By"), read("Cy"), read("Dy"), read("Ey")};
            return;
        }
        if (kind == "FialaTire3D") {
            law = Law::Fiala;
            camber_stiffness = read("camberStiffness");
        } else if (kind == "BrushTire3D") {
            law = Law::Brush;
            nominal_load = read("nominalLoad");
        } else {
            throw pybind11::value_error("Unknown spatial tire model: " + kind);
        }
        cx = read("Cx");
        cy = read("Cy");
        mu_static = read("muStatic");
        mu_sliding = read("muSliding");
        if (p.contains("relaxationX")) relaxation_x = read("relaxationX");
        if (p.contains("relaxationY")) relaxation_y = read("relaxationY");
    }
};

struct Surface {
    double height{};
    std::vector<Vec3> edges;
    std::array<double, 2> radii{};

    double edge_gap(double x, double y) const {
        if (radii[0]) {
            // A cylinder's origin is the minimum corner of its bounding box.
            const auto [a, b] = radii;
            return (std::hypot(x / a - 1., y / b - 1.) - 1.) * std::min(a, b);
        }
        double gap = -std::numeric_limits<double>::infinity();
        for (const auto &[nx, ny, d] : edges)
            gap = std::max(gap, nx * x + ny * y + d);
        return gap;
    }
};

inline double smooth_floor(double value, double lower, double width) {
    if (value <= lower - width) return lower;
    if (value >= lower + width) return value;
    const double z = value - lower + width;
    return lower + z * z / (4. * width);
}

inline double longitudinal_slip(const Parameters &p, double v, double speed) {
    const double denominator = smooth_floor(std::abs(v), p.low, std::min(.05, .5 * p.low));
    const double slip = (speed - v) / denominator;
    if (slip < 0.)
        return smooth_floor(slip, p.slip_min, std::min(.05, -.5 * p.slip_min));
    return -smooth_floor(-slip, -p.slip_max, std::min(.05, .5 * p.slip_max));
}

struct Tread {
    double fx, fy, sticking;
};

inline Tread fiala(const Parameters &p, double slip, double tangent, double fz, double camber) {
    const double mu = p.mu_static - (p.mu_static - p.mu_sliding) * std::min(1., std::hypot(slip, tangent));
    const double limit = mu * fz;
    if (limit <= 0.) return {};
    double fx = p.cx * slip;
    if (std::abs(fx) > .5 * limit)
        fx = std::copysign(limit * (1. - .25 * limit / std::abs(fx)), fx);
    const double y = -p.cy * tangent;
    const double h = std::max(0., 1. - std::abs(y) / (3. * limit));
    double fy = std::copysign(std::min(std::abs(y) / 3., limit) * (1. + h + h*h), y)
                - p.camber_stiffness * camber;
    const double demand = std::hypot(fx, fy);
    if (demand > limit) {
        fx *= limit / demand;
        fy *= limit / demand;
    }
    return {fx, fy, h};
}

inline Tread brush(const Parameters &p, double slip, double tangent, double fz) {
    const double limit = p.mu_static * fz;
    if (limit <= 0.) return {};
    const double scale = p.nominal_load ? fz / p.nominal_load : 1.;
    const double x = p.cx * scale * slip, y = -p.cy * scale * tangent;
    const double demand = std::hypot(x, y);
    if (demand == 0.) return {0., 0., 1.};
    // Integrate both shear components over the same stick and slide regions.
    const double q = std::min(1., demand / (3. * limit));
    const double h = 1. - q;
    const double factor = h*h + p.mu_sliding * fz * q*q * (3. - 2.*q) / demand;
    return {x * factor, y * factor, h};
}

struct Load {
    Vec3 force, torque;
    std::array<double, 12> signals;
    double slip_rate{}, angle_rate{};
};

// Match tire.py: the wrench is in road axes, the readings in rolling axes.
inline Load load(const Parameters &p, const Surface &surface, Vec3 position, Vec3 axle,
                 Vec3 velocity, Vec3 omega, std::optional<double> edge, double slip_state, double angle_state) {
    const auto [ax, ay, az] = axle;
    const double horizontal = std::hypot(ax, ay);
    const double cos_yaw = horizontal > 1e-12 ? ay / horizontal : 1.;
    const double sin_yaw = horizontal > 1e-12 ? -ax / horizontal : 0.;
    const double camber = std::atan2(az, horizontal);
    const auto [vx, vy, vz] = velocity;
    const auto [wx, wy, wz] = omega;
    const double v = cos_yaw * vx + sin_yaw * vy;
    const double w = spatial::dot(axle, omega);
    const double roll = cos_yaw * wx + sin_yaw * wy;

    // Contact patch of the tilted wheel at its compressed radius.
    const double height = position[2] - surface.height;
    double gap = height - p.radius * horizontal;
    const double loaded = horizontal > 1e-12 ? std::min(p.radius, std::max(0., height) / horizontal) : 0.;
    const double depth = loaded * horizontal, offset = loaded * az;
    if (!surface.edges.empty() || surface.radii[0])
        edge = surface.edge_gap(position[0] - sin_yaw * offset, position[1] + cos_yaw * offset);
    if (edge && (*edge > 0. || height < 0.))
        gap = std::hypot(std::max(*edge, 0.), std::max({gap, -height, 0.}));
    const double gap_rate = vz + p.radius * az * roll;
    const double fz = gap < 0. ? std::max(0., -p.k * gap - p.c * gap_rate) : 0.;

    double trail = p.trail * std::tanh(v / p.low);
    const double side = -sin_yaw * vx + cos_yaw * vy + depth * roll - trail * wz;
    const double forward = std::max(std::abs(v), p.low);
    const double alpha = std::atan2(side, forward);
    const double speed = loaded * w;
    const double slip = longitudinal_slip(p, v, speed);
    const double resistance = p.rolling_resistance * loaded * fz * std::tanh(speed / p.low);
    double fx, fy;
    Load result;
    if (p.law == Law::MagicFormula) {
        fx = fz * p.longitudinal(slip);
        fy = -fz * p.lateral(alpha);
        const double demand = std::hypot(fx / p.longitudinal.d, fy / p.lateral.d);
        if (demand > fz) {
            fx *= fz / demand;
            fy *= fz / demand;
        }
    } else {
        double effective = slip, tangent = side / forward;
        if (p.relaxation_x) {
            effective = slip_state;
            result.slip_rate = forward / p.relaxation_x * ((fz > 0. ? slip : 0.) - slip_state);
        }
        if (p.relaxation_y) {
            tangent = std::tan(angle_state);
            result.angle_rate = forward / p.relaxation_y * ((fz > 0. ? alpha : 0.) - angle_state);
        }
        const auto tread = p.law == Law::Fiala ? fiala(p, effective, tangent, fz, camber)
                                               : brush(p, effective, tangent, fz);
        fx = tread.fx;
        fy = tread.fy;
        const double h = tread.sticking;
        trail *= 3. * std::pow(h, 3.) / (1. + h + h*h);
    }
    // Transfer the contact force and the rolling resistance to the hub.
    const double mx = offset * fz + depth * fy;
    const double my = -depth * fx - horizontal * resistance;
    const double mz = -offset * fx - trail * fy - az * resistance;
    result.force = {cos_yaw * fx - sin_yaw * fy, sin_yaw * fx + cos_yaw * fy, fz};
    result.torque = {cos_yaw * mx - sin_yaw * my, sin_yaw * mx + cos_yaw * my, mz};
    result.signals = {gap, slip, alpha, camber, fx, fy, fz, mx, my, mz, v, w};
    return result;
}

} // namespace pm::tire
