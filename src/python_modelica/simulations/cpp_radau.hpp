#pragma once

#include "cpp_radau_plan.hpp"
#include <algorithm>
#include <array>
#include <cmath>
#include <complex>
#include <cstddef>
#include <limits>
#include <optional>
#include <vector>

namespace pm::adaptive {

namespace radau_detail {

using Complex = std::complex<double>;
using Stages = std::array<Vector, 3>;

// Three-stage Radau IIA. The columns of T are a real basis for the real
// eigenvalue and conjugate pair of A^-1. Thus the simplified Newton system
// requires one real and one complex solve of size n instead of one of size 3n.
constexpr double nodes[] = {0.15505102572168222, 0.6449489742783178, 1.0};
constexpr double real_root = 3.637834252744496;
constexpr Complex complex_root(2.6810828736277523, -3.050430199247411);
constexpr double T[3][3] = {
    {0.09443876248897524, -0.1412552950209542, 0.03002919410514742},
    {0.2502131229653333, 0.20412935229379994, -0.3829421127572619},
    {1., 1., 0.}
};
constexpr double inverse[3][3] = {
    {4.178718591551904, 0.32768282076106237, 0.5233764454994495},
    {-4.178718591551904, -0.32768282076106237, 0.47662355450055044},
    {0.5028726349457868, -2.571926949855605, 0.5960392048282249}
};
// Inverse Vandermonde for the three nonconstant coefficients of the
// collocation polynomial. Its first row also gives the derivative at zero.
constexpr double polynomial[3][3] = {
    {10.048809399827414, -1.382142733160748, 1./3.},
    {-25.62959144707664, 10.296258113743303, -8./3.},
    {15.580782047249224, -8.914115380582556, 10./3.}
};

inline double dot(const double row[3], const Stages &v, std::size_t i) {
    return row[0] * v[0][i] + row[1] * v[1][i] + row[2] * v[2][i];
}

inline double magnitude(double a) { return std::abs(a); }
inline double magnitude(Complex a) { return std::abs(a.real()) + std::abs(a.imag()); }

inline double subtract_product(double a, double b, double c) { return a - b*c; }
// Expose both real operations to vectorization in the trailing matrix update.
inline Complex subtract_product(Complex a, Complex b, Complex c) {
    return {a.real() - (b.real()*c.real() - b.imag()*c.imag()),
            a.imag() - (b.real()*c.imag() + b.imag()*c.real())};
}

// In-place row-major LU with partial pivoting. Reuse the factors across
// Newton iterations, the error estimate, and subsequent unchanged steps.
template<class Scalar>
class DenseLU {
    std::size_t n;
    std::vector<std::size_t> pivots;
    std::vector<Scalar> lu;

public:
    explicit DenseLU(std::size_t size) : n(size), pivots(n), lu(n*n) {}

    bool factor(const Vector &jacobian, Scalar shift) {
        for (std::size_t i = 0; i < n*n; ++i) lu[i] = -jacobian[i];
        for (std::size_t i = 0; i < n; ++i) lu[i*n+i] += shift;
        for (std::size_t k = 0; k < n; ++k) {
            std::size_t pivot = k;
            for (std::size_t i = k+1; i < n; ++i) {
                if (magnitude(lu[i*n+k]) > magnitude(lu[pivot*n+k])) pivot = i;
            }
            auto *upper = lu.data() + k*n;
            pivots[k] = pivot;
            if (pivot != k) std::swap_ranges(upper, upper+n, lu.data() + pivot*n);
            if (upper[k] == Scalar{} || !std::isfinite(magnitude(upper[k]))) return false;
            for (std::size_t i = k+1; i < n; ++i) {
                auto *row = lu.data() + i*n;
                if (row[k] == Scalar{}) continue;
                const Scalar multiplier = row[k] /= upper[k];
                for (std::size_t j = k+1; j < n; ++j) {
                    row[j] = subtract_product(row[j], multiplier, upper[j]);
                }
            }
        }
        return true;
    }

    void solve(std::vector<Scalar> &rhs) const {
        for (std::size_t i = 0; i < n; ++i) std::swap(rhs[i], rhs[pivots[i]]);
        for (std::size_t i = 0; i < n; ++i) {
            for (std::size_t j = 0; j < i; ++j) rhs[i] -= lu[i*n+j] * rhs[j];
        }
        for (std::size_t i = n; i-- > 0;) {
            for (std::size_t j = i+1; j < n; ++j) rhs[i] -= lu[i*n+j] * rhs[j];
            rhs[i] /= lu[i*n+i];
        }
    }
};

template<class Scalar>
class ShiftedLU {
    DenseLU<Scalar> dense;
    std::optional<SparseLU<Scalar>> sparse;

public:
    ShiftedLU(std::size_t n, const SparsePlan* plan) : dense(plan ? 0 : n) {
        if (plan) sparse.emplace(*plan);
    }

    bool factor(const Vector& jacobian, Scalar shift) {
        return sparse ? sparse->factor(jacobian, shift) : dense.factor(jacobian, shift);
    }

    void solve(std::vector<Scalar>& rhs) const {
        if (sparse) sparse->solve(rhs);
        else dense.solve(rhs);
    }
};

class Jacobian {
    const JacobianPlan* plan;
    Vector delta, probe, candidate, best;
    JacobianPlan::Indices pending;

public:
    Vector values;
    Jacobian(std::size_t n, const JacobianPlan* pattern)
        : plan(pattern), delta(n, std::sqrt(std::numeric_limits<double>::epsilon())),
          probe(n), candidate(n), best(n), values(plan && plan->sparse() ? plan->pattern.rows.size() : n*n) {}

    // No two columns of a color affect the same row. Retry only columns
    // that lost precision, retaining the better difference per column.
    template<class Rate>
    void evaluate(Rate &rate, double t, const Vector &y, const Vector &f, double atol) {
        const auto n = y.size();
        constexpr auto eps = std::numeric_limits<double>::epsilon();
        const auto colors = plan ? plan->coloring(y, atol) : nullptr;
        const bool sparse = plan && plan->sparse();
        if (plan) std::fill(values.begin(), values.end(), 0.);
        probe = y;
        for (std::size_t c = 0; c < (colors ? colors->groups.size() : n); ++c) {
            if (colors) pending = colors->groups[c];
            else pending.assign(1, c);
            for (auto j : pending) best[j] = -1.;
            for (int attempt = 0; attempt < 2 && !pending.empty(); ++attempt) {
                const double widen = attempt ? 10. : 1.;
                for (auto j : pending) {
                    const double unit = (f[j] >= 0 ? 1. : -1.) * std::max(atol, std::abs(y[j]));
                    probe[j] = y[j] + unit * (delta[j] * widen);
                    if (probe[j] == y[j]) probe[j] = std::nextafter(y[j], y[j] + unit);
                    if (!std::isfinite(probe[j]) || probe[j] == y[j])
                        throw Failure("Invalid Jacobian perturbation");
                }
                rate(t, probe, candidate);
                std::size_t retries = 0;
                for (auto j : pending) {
                    const double step = probe[j] - y[j];
                    probe[j] = y[j];
                    const auto start = plan ? plan->pattern.offsets[j] : 0;
                    const auto end = plan ? plan->pattern.offsets[j+1] : n;
                    std::size_t k = n;
                    for (auto p = start; p < end; ++p) {
                        if (colors && !colors->enabled[p]) continue;
                        const auto i = plan ? plan->pattern.rows[p] : p;
                        if (k == n || std::abs(candidate[i]-f[i]) > std::abs(candidate[k]-f[k])) k = i;
                    }
                    const double scale = std::max(std::abs(f[k]), std::abs(candidate[k]));
                    const double quality = scale ? std::abs(candidate[k]-f[k]) / scale : 0.;
                    if (quality > best[j]) {
                        for (auto p = start; p < end; ++p) {
                            if (colors && !colors->enabled[p]) continue;
                            const auto i = plan ? plan->pattern.rows[p] : p;
                            values[sparse ? p : i*n+j] = (candidate[i]-f[i]) / step;
                        }
                        best[j] = quality;
                        delta[j] *= widen;
                    }
                    if (!attempt && scale && quality < 2.0097183471152322e-14) { // eps^0.875
                        pending[retries++] = j;
                        continue;
                    }
                    if (best[j] == 0.) delta[j] = std::sqrt(eps);
                    else if (best[j] < 0x1p-39) delta[j] *= 10;  // eps^0.75
                    else if (best[j] > 0x1p-13) delta[j] *= .1;  // eps^0.25
                    delta[j] = std::clamp(delta[j], 1000 * eps, 0x1p-13);
                }
                pending.resize(retries);
            }
        }
    }
};

constexpr int max_iterations = 6;

class Collocation {
    std::size_t n;
    ShiftedLU<double> real_lu;
    ShiftedLU<Complex> complex_lu;
    Stages w, slopes;
    std::vector<Complex> complex_rhs;
    Vector norm_terms, trial, correction;
public:
    Stages z;
    double contraction = 0.;
    int iterations = 0;
    bool factored = false;

    Collocation(std::size_t size, const SparsePlan* plan)
        : n(size), real_lu(n, plan), complex_lu(n, plan), w{Vector(n),Vector(n),Vector(n)}, slopes(w),
          complex_rhs(n), norm_terms(3*n), trial(n), correction(n), z(w) {}

    template<class Rate>
    bool solve(Rate &rate, double t, const Vector &y, double h, const Vector &jacobian,
               const Vector &scale, double tolerance) {
        const double lambda = real_root / h;
        const Complex mu = complex_root / h;
        if (!factored) {
            factored = real_lu.factor(jacobian, lambda) && complex_lu.factor(jacobian, mu);
            if (!factored) return false;
        }
        for (int k = 0; k < 3; ++k) {
            for (std::size_t i = 0; i < n; ++i) w[k][i] = dot(inverse[k], z, i);
        }
        double previous = 0.;
        contraction = 0.;
        for (iterations = 1; iterations <= max_iterations; ++iterations) {
            for (int k = 0; k < 3; ++k) {
                for (std::size_t i = 0; i < n; ++i) trial[i] = y[i] + z[k][i];
                rate(t + nodes[k] * h, trial, slopes[k]);
            }
            for (std::size_t i = 0; i < n; ++i) {
                correction[i] = dot(inverse[0], slopes, i) - lambda*w[0][i];
                complex_rhs[i] = Complex(dot(inverse[1], slopes, i), dot(inverse[2], slopes, i))
                                 - mu*Complex(w[1][i], w[2][i]);
            }
            real_lu.solve(correction);
            complex_lu.solve(complex_rhs);
            for (std::size_t i = 0; i < n; ++i) {
                norm_terms[i] = correction[i] / scale[i];
                norm_terms[n+i] = complex_rhs[i].real() / scale[i];
                norm_terms[2*n+i] = complex_rhs[i].imag() / scale[i];
            }
            const double change = rms(norm_terms);
            if (!std::isfinite(change)) return false;
            // The tail of a geometric series estimates the remaining error.
            if (iterations > 1) {
                contraction = change / previous;
                if (contraction >= 1. || std::pow(contraction, max_iterations+1-iterations)
                    * change / (1.-contraction) > tolerance) return false;
            }
            for (std::size_t i = 0; i < n; ++i) {
                w[0][i] += correction[i];
                w[1][i] += complex_rhs[i].real();
                w[2][i] += complex_rhs[i].imag();
                for (int k = 0; k < 3; ++k) z[k][i] = dot(T[k], w, i);
            }
            if (!change || (iterations > 1 && contraction*change < tolerance*(1.-contraction))) return true;
            previous = change;
        }
        return false;
    }

    // Embedded order-three estimate. On a repeated rejection refine the
    // estimate by evaluating the derivative at the corrected initial state.
    template<class Rate>
    double error(Rate &rate, double t, const Vector &y, const Vector &f, double h,
                 const Vector &scale, bool rejected) {
        auto &scaled = slopes[0];
        auto &slope = slopes[1];
        for (int attempt = 0; attempt < 2; ++attempt) {
            const auto &initial = attempt ? slope : f;
            for (std::size_t i = 0; i < n; ++i) {
                correction[i] = initial[i] - dot(polynomial[0], z, i) / h;
            }
            real_lu.solve(correction);
            for (std::size_t i = 0; i < n; ++i) scaled[i] = correction[i] / scale[i];
            const double estimate = rms(scaled);
            if (!rejected || estimate <= 1. || attempt) return estimate;
            for (std::size_t i = 0; i < n; ++i) trial[i] = y[i] + correction[i];
            rate(t, trial, slope);
        }
        return 0.;
    }
};

// The previous accepted cubic also supplies the Newton predictor. Keep it
// intact until acceptance so a smaller retry starts from the same curve.
struct Cubic {
    double start = 0., h = 0.;
    Vector base, coefficients;

    explicit Cubic(std::size_t n) : base(n), coefficients(3*n) {}

    double value(std::size_t i, double x) const {
        const double *q = coefficients.data() + 3*i;
        return base[i] + (x*q[0] + (x*x)*q[1] + (x*x*x)*q[2]);
    }

    void predict(Stages &z, double t, const Vector &y, double step) const {
        for (int k = 0; k < 3; ++k) {
            if (h == 0.) {
                std::fill(z[k].begin(), z[k].end(), 0.);
            } else {
                const double x = (t + nodes[k]*step - start) / h;
                for (std::size_t i = 0; i < y.size(); ++i) z[k][i] = value(i, x) - y[i];
            }
        }
    }

    void fit(double t, double step, const Vector &y, const Stages &z) {
        start = t;
        h = step;
        base = y;
        for (std::size_t i = 0; i < y.size(); ++i) {
            for (int j = 0; j < 3; ++j) coefficients[3*i+j] = dot(polynomial[j], z, i);
        }
    }
};

} // namespace radau_detail

template<class Rate, class Output>
void radau(Rate &rate, double t, Vector &y, double end, double max_step,
           double rtol, double atol, Output &output, const radau_detail::JacobianPlan* plan = nullptr) {
    using namespace radau_detail;
    const std::size_t n = y.size();
    if (!n || t >= end) return;
    if (plan && plan->n != n) throw Failure("Radau plan does not match the state dimension");
    const auto* sparse = plan && plan->sparse() ? &plan->pattern : nullptr;
    if (!sparse && n > std::vector<Complex>().max_size() / n) throw Failure("Radau system too large");
    const double tolerance = std::max(10 * std::numeric_limits<double>::epsilon() / rtol,
                                      std::min(.03, std::sqrt(rtol)));
    Vector f(n), trial(n), scale(n), error_scale(n);
    rate(t, y, f);
    double proposal = initial_step(rate, t, y, end, max_step, rtol, atol, f, 3);
    Jacobian jac(n, plan);
    jac.evaluate(rate, t, y, f, atol);
    bool current = true;
    Collocation stages(n, sparse);
    Cubic cubic(n);
    double old_proposal = 0., old_error = 0.;
    while (t < end) {
        const double minimum = min_step(t);
        double h = std::min(max_step, std::max(minimum, proposal));
        if (h != proposal) old_proposal = 0.;
        for (std::size_t i = 0; i < n; ++i) scale[i] = atol + rtol * std::abs(y[i]);
        bool rejected = false;
        for (;;) {
            if (h < minimum) throw Failure("Required step size is less than spacing between numbers.");
            const double next = std::min(t+h, end);
            h = next-t;
            // A clipped interval changes both shifts even with an unchanged Jacobian.
            if (h != cubic.h) stages.factored = false;
            cubic.predict(stages.z, t, y, h);
            if (!stages.solve(rate, t, y, h, jac.values, scale, tolerance)) {
                stages.factored = false;
                if (current) {
                    h *= .5;
                } else {
                    jac.evaluate(rate, t, y, f, atol);
                    current = true;
                }
                continue;
            }
            for (std::size_t i = 0; i < n; ++i) {
                trial[i] = y[i] + stages.z[2][i];
                error_scale[i] = atol + rtol * std::max(std::abs(y[i]), std::abs(trial[i]));
            }
            const double error = stages.error(rate, t, y, f, h, error_scale, rejected);
            // Use the previous accepted error for a two-step controller.
            // The embedded estimator is third order, so error scales as h^4.
            double factor = 10.;
            if (error > 0.) {
                const double history = old_proposal ? h / old_proposal * std::pow(old_error/error, .25) : 1.;
                const double safety = .9 * (2*max_iterations+1) / (2*max_iterations+stages.iterations);
                factor = std::min(10., safety * std::min(1., history) * std::pow(error, -.25));
            }
            if (!(error <= 1.)) {
                h *= std::isfinite(error) ? std::max(.2, factor) : .2;
                stages.factored = false;
                rejected = true;
                continue;
            }
            cubic.fit(t, h, y, stages.z);
            if (output.enabled) output(t, next, y, cubic.coefficients);
            if (next == end) {
                // Use the same polynomial at the endpoint as at output times.
                for (std::size_t i = 0; i < n; ++i) y[i] = cubic.value(i, 1.);
                return;
            }
            t = next;
            y.swap(trial);
            rate(t, y, f);
            current = stages.iterations > 2 && stages.contraction > 1e-3;
            if (current) jac.evaluate(rate, t, y, f, atol);
            if (current || factor >= 1.2) stages.factored = false;
            else factor = 1.;
            old_proposal = proposal;
            old_error = error;
            proposal = factor*h;
            break;
        }
    }
}

} // namespace pm::adaptive
