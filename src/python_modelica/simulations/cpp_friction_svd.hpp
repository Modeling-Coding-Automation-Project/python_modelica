#pragma once

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <limits>
#include <stdexcept>
#include <vector>

namespace pm::friction {

// A point supplies two tangent directions. Keep the largest Jacobi work
// matrices live for the next stage even if very few points are sticking.
struct ReactionBuffers {
    std::vector<double> weights, target, matrix, force, trial, a, v, squared;

    void reserve(std::size_t n) {
        for (auto *values : {&weights, &target, &force, &trial, &squared})
            values->reserve(n);
        for (auto *values : {&matrix, &a, &v})
            values->reserve(n*n);
    }
};

namespace detail {

// Active tangents change at every stage. A one-sided Jacobi SVD avoids
// squaring the condition number and also supports nonsymmetric responses.
inline double least_squares(ReactionBuffers &work) {
    const auto &matrix = work.matrix, &target = work.target;
    auto &solution = work.force;
    const std::size_t n = target.size();
    double scale = 0.;
    for (double x : matrix) {
        if (!std::isfinite(x))
            throw std::runtime_error("Non-finite static friction response");
        scale = std::max(scale, std::abs(x));
    }
    if (!scale) return 0.;

    // Store columns contiguously. Apply the same rotations to A and I to
    // obtain U times the singular values, and V, respectively.
    auto &a = work.a, &v = work.v;
    a.resize(n*n);
    v.assign(n*n, 0.);
    for (std::size_t i = 0; i < n; ++i) {
        v[i*n+i] = 1.;
        for (std::size_t j = 0; j < n; ++j)
            a[i*n+j] = matrix[j*n+i] / scale;
    }

    constexpr double eps = std::numeric_limits<double>::epsilon();
    const double tolerance = std::max<std::size_t>(n, 8) * eps;
    for (int sweep = 0; ; ++sweep) {
        if (sweep == 64)
            throw std::runtime_error("Static friction SVD did not converge");
        bool changed = false;
        for (std::size_t i = 0; i < n; ++i) {
            for (std::size_t j = i+1; j < n; ++j) {
                const auto x = a.data() + i*n, y = a.data() + j*n;
                double xx = 0., yy = 0., xy = 0.;
                for (std::size_t k = 0; k < n; ++k) {
                    xx += x[k]*x[k];
                    yy += y[k]*y[k];
                    xy += x[k]*y[k];
                }
                // Do not chase roundoff in a redundant contact direction.
                if (xx <= eps*eps || yy <= eps*eps || std::abs(xy) <= tolerance*std::sqrt(xx*yy))
                    continue;
                const double d = yy - xx;
                const double t = 2.*xy / (d + std::copysign(std::sqrt(d*d + 4.*xy*xy), d));
                const double c = 1. / std::sqrt(1. + t*t), s = t*c;
                auto rotate = [&](double *p, double *q) {
                    for (std::size_t k = 0; k < n; ++k) {
                        const double old = p[k];
                        p[k] = c*old - s*q[k];
                        q[k] = s*old + c*q[k];
                    }
                };
                rotate(x, y);
                rotate(v.data() + i*n, v.data() + j*n);
                changed = true;
            }
        }
        if (!changed) break;
    }

    auto &squared = work.squared;
    squared.assign(n, 0.);
    for (std::size_t i = 0; i < n; ++i)
        for (std::size_t k = 0; k < n; ++k)
            squared[i] += a[i*n+k] * a[i*n+k];
    const double largest = *std::max_element(squared.begin(), squared.end());
    // Match lstsq(rcond=1e-9). The columns of a still include sigma, so
    // (a_i dot target) / sigma_i^2 is the coefficient of v_i.
    for (std::size_t i = 0; i < n; ++i) {
        if (squared[i] <= 1.e-18 * largest) continue;
        double projection = 0.;
        for (std::size_t k = 0; k < n; ++k)
            projection += a[i*n+k] * target[k];
        const double factor = (projection / squared[i]) / scale;
        for (std::size_t k = 0; k < n; ++k)
            solution[k] += factor * v[i*n+k];
    }
    return scale * std::sqrt(largest);
}

} // namespace detail

// One two-dimensional Coulomb disk per point, in the same order as the
// tangential Jacobian rows. The mobility matrix is stored in row-major order.
inline void reactions(const std::vector<double> &mobility, const std::vector<double> &demand,
                      const std::vector<double> &limits, ReactionBuffers &work) {
    const std::size_t n = demand.size();
    if (n % 2 || limits.size() != n/2 || (n && n > mobility.size()/n) || mobility.size() != n*n)
        throw std::invalid_argument("Invalid static friction dimensions");
    auto &weights = work.weights, &target = work.target, &matrix = work.matrix, &force = work.force;
    force.assign(n, 0.);
    if (!n) return;
    weights.resize(n);
    target.resize(n);
    matrix.resize(n*n);
    for (std::size_t i = 0; i < n; i += 2) {
        if (limits[i/2] < 0. || !std::isfinite(limits[i/2]))
            throw std::invalid_argument("Invalid static friction limit");
        weights[i] = weights[i+1] = std::sqrt(limits[i/2]);
    }
    for (std::size_t i = 0; i < n; ++i) {
        target[i] = weights[i] * demand[i];
        if (!std::isfinite(target[i]))
            throw std::runtime_error("Non-finite static friction demand");
        for (std::size_t j = 0; j < n; ++j)
            matrix[i*n+j] = weights[i] * mobility[i*n+j] * weights[j];
    }

    const double largest = detail::least_squares(work);
    if (largest == 0.) {
        // Prescribed motion leaves no free acceleration to counteract.
        for (std::size_t i = 0; i < n; i += 2) {
            const double speed = std::hypot(demand[i], demand[i+1]);
            const double factor = speed > 0. ? limits[i/2] / speed : 0.;
            force[i] = demand[i] * factor;
            force[i+1] = demand[i+1] * factor;
        }
        return;
    }

    bool saturated = false;
    for (std::size_t i = 0; i < n; i += 2)
        if (std::hypot(force[i], force[i+1]) > weights[i]) saturated = true;
    if (saturated) {
        // Project all points together so one saturated contact can transfer
        // part of its load to the other points. Keep the Python stopping rule.
        const double step = 1. / largest;
        auto &trial = work.trial;
        trial.resize(n);
        for (int iteration = 0; iteration < 40; ++iteration) {
            for (std::size_t i = 0; i < n; ++i) {
                double response = 0.;
                for (std::size_t j = 0; j < n; ++j)
                    response += matrix[i*n+j] * force[j];
                trial[i] = force[i] + step * (target[i] - response);
            }
            double change = 0.;
            for (std::size_t i = 0; i < n; i += 2) {
                const double norm = std::hypot(trial[i], trial[i+1]);
                const double factor = norm > weights[i] ? weights[i]/norm : 1.;
                for (std::size_t j = i; j < i+2; ++j) {
                    trial[j] *= factor;
                    change = std::max(change, std::abs(trial[j]-force[j]));
                }
            }
            force.swap(trial);
            if (change < 1.e-10) break;
        }
    }
    for (std::size_t i = 0; i < n; ++i)
        force[i] *= weights[i];
}

} // namespace pm::friction
