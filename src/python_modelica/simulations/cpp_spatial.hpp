#pragma once

#include <array>

namespace pm::spatial {

// Frame row shared by kinematics and dynamics. The two Jacobians after
// the fixed fields are row-major 3 x n arrays.
struct FrameLayout {
    static constexpr int Q = 3, Omega = 7, Bias = 10, Alpha = 13, Jacobians = 16;
};

using Vec3 = std::array<double, 3>;
using Quat = std::array<double, 4>; // Scalar first, local to world.
using Rotation = std::array<Vec3, 3>; // Columns are local axes in world coordinates.

inline Vec3 vec(const double *p) { return {p[0], p[1], p[2]}; }
inline Quat quat(const double *p) { return {p[0], p[1], p[2], p[3]}; }

inline Vec3 operator+(Vec3 a, Vec3 b) { return {a[0] + b[0], a[1] + b[1], a[2] + b[2]}; }
inline Vec3 operator-(Vec3 a, Vec3 b) { return {a[0] - b[0], a[1] - b[1], a[2] - b[2]}; }
inline Vec3 operator*(Vec3 a, double k) { return {a[0] * k, a[1] * k, a[2] * k}; }

inline double dot(Vec3 a, Vec3 b) {
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

inline Vec3 cross(Vec3 a, Vec3 b) {
    return {a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]};
}

inline Quat product(Quat a, Quat b) {
    auto [w, x, y, z] = a;
    auto [s, i, j, k] = b;
    return {w * s - x * i - y * j - z * k, w * i + x * s + y * k - z * j,
            w * j - x * k + y * s + z * i, w * k + x * j - y * i + z * s};
}

inline Rotation rotation(Quat q) {
    auto [w, x, y, z] = q;
    return {{{1 - 2 * (y * y + z * z), 2 * (x * y + w * z), 2 * (x * z - w * y)},
             {2 * (x * y - w * z), 1 - 2 * (x * x + z * z), 2 * (y * z + w * x)},
             {2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)}}};
}

inline Vec3 rotate(const Rotation &r, Vec3 v) {
    return r[0] * v[0] + r[1] * v[1] + r[2] * v[2];
}

inline Vec3 inverse_rotate(const Rotation &r, Vec3 v) {
    return {dot(r[0], v), dot(r[1], v), dot(r[2], v)};
}

} // namespace pm::spatial
