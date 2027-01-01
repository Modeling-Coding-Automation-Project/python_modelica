#pragma once

#include "cpp_adaptive_common.hpp"
#include <algorithm>
#include <array>
#include <cmath>

namespace pm::adaptive {

// Dormand–Prince 5(4). Row s forms the state at c[s], with the final
// row giving the fifth-order solution and its derivative for the next step.
template<class Rate, class Output>
void rk45(Rate& rate, double t, Vector& y, double end, double max_step,
          double rtol, double atol, Output& output) {
    constexpr double c[] = {0, 1./5, 3./10, 4./5, 8./9, 1, 1};
    constexpr double a[7][6] = {
        {},
        {1./5},
        {3./40, 9./40},
        {44./45, -56./15, 32./9},
        {19372./6561, -25360./2187, 64448./6561, -212./729},
        {9017./3168, -355./33, 46732./5247, 49./176, -5103./18656},
        {35./384, 0, 500./1113, 125./192, -2187./6784, 11./84}
    };
    constexpr double error[] = {
        -71./57600, 0, 71./16695, -71./1920, 17253./339200, -22./525, 1./40
    };
    // Quartic continuous extension. The coefficient of x is k[0].
    constexpr double interpolation[7][3] = {
        {-8048581381./2820520608., 8663915743./2820520608., -12715105075./11282082432.},
        {},
        {131558114200./32700410799., -68118460800./10900136933., 87487479700./32700410799.},
        {-1754552775./470086768., 14199869525./1410260304., -10690763975./1880347072.},
        {127303824393./49829197408., -318862633887./49829197408., 701980252875./199316789632.},
        {-282668133./205662961., 2019193451./616988883., -1453857185./822651844.},
        {40617522./29380423., -110615467./29380423., 69997945./29380423.}
    };

    const auto n = y.size();
    std::array<Vector, 7> k;
    for (auto& slope : k) slope.resize(n);
    Vector stage(n), residual(n), coefficients(4*n);
    rate(t, y, k[0]);
    double h = initial_step(rate, t, y, end, max_step, rtol, atol, k[0], 4);
    bool retry = false;
    while (t < end) {
        const double minimum = min_step(t);
        if (!retry) h = std::min(max_step, std::max(h, minimum));
        if (!(h >= minimum)) throw Failure("RK45 step is too small");
        const double next = std::min(t + h, end);
        h = next - t;
        for (int s = 1; s < 7; ++s) {
            for (std::size_t i = 0; i < n; ++i) {
                double sum = 0;
                for (int j = 0; j < s; ++j) sum += a[s][j] * k[j][i];
                stage[i] = y[i] + h * sum;
            }
            rate(c[s] == 1 ? next : t + c[s]*h, stage, k[s]);
        }
        for (std::size_t i = 0; i < n; ++i) {
            double sum = 0;
            for (int j = 0; j < 7; ++j) sum += error[j] * k[j][i];
            const double scale = atol + rtol * std::max(std::abs(y[i]), std::abs(stage[i]));
            residual[i] = h * sum / scale;
        }
        const double norm = rms(residual);
        const double factor = norm == 0 ? 10. : 0.9 * std::pow(norm, -0.2);
        if (!(norm < 1.)) {
            // The starting state and first slope stay valid across retries.
            h *= std::max(0.2, factor);
            retry = true;
            continue;
        }
        // The interval endpoint is always sampled from the same polynomial.
        // Enabling interior output must not change the next interval's state.
        if (output.enabled || next == end) {
            for (std::size_t i = 0; i < n; ++i) {
                coefficients[4*i] = h * k[0][i];
                for (int column = 0; column < 3; ++column) {
                    double sum = 0;
                    for (int j = 0; j < 7; ++j) sum += interpolation[j][column] * k[j][i];
                    coefficients[4*i + 1 + column] = h * sum;
                }
            }
            if (output.enabled) output(t, next, y, coefficients);
            if (next == end) {
                for (std::size_t i = 0; i < n; ++i) {
                    const double* q = coefficients.data() + 4*i;
                    y[i] += q[0] + q[1] + q[2] + q[3];
                }
                return;
            }
        }
        y.swap(stage);
        k[0].swap(k[6]);
        t = next;
        h *= std::min(retry ? 1. : 10., factor);
        retry = false;
    }
}

} // namespace pm::adaptive
