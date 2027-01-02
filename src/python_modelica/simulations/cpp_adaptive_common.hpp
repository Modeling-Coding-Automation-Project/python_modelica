#pragma once

#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>
#include <vector>

namespace pm::adaptive {

using Vector = std::vector<double>;

struct Failure : std::runtime_error {
  using std::runtime_error::runtime_error;
};

inline double rms(const Vector &v) {
  double sum = 0.;
  for (double x : v)
    sum += x * x;
  return std::sqrt(sum / static_cast<double>(v.size()));
}

inline double min_step(double t) {
  return 10. * (std::nextafter(t, std::numeric_limits<double>::infinity()) - t);
}

// Estimate the time scale from scaled state, velocity and a single Euler
// probe of the curvature. Do not probe beyond the current event boundary.
template <class Rate>
double initial_step(Rate &rate, double t, const Vector &y, double end,
                    double max_step, double rtol, double atol, const Vector &f,
                    int order) {
  const auto n = y.size();
  Vector scale(n), probe(n), slope(n);
  for (std::size_t i = 0; i < n; ++i) {
    scale[i] = atol + rtol * std::abs(y[i]);
    probe[i] = y[i] / scale[i];
    slope[i] = f[i] / scale[i];
  }
  const double state = rms(probe), speed = rms(slope);
  const double dt = std::min(
      end - t, state < 1e-5 || speed < 1e-5 ? 1e-6 : .01 * state / speed);
  for (std::size_t i = 0; i < n; ++i)
    probe[i] = y[i] + dt * f[i];
  rate(t + dt, probe, slope);
  for (std::size_t i = 0; i < n; ++i)
    slope[i] = (slope[i] - f[i]) / scale[i];
  const double variation = std::max(speed, rms(slope) / dt);
  const double estimate = variation <= 1e-15
                              ? std::max(1e-6, dt * .001)
                              : std::pow(.01 / variation, 1. / (order + 1));
  return std::min({max_step, end - t, 100. * dt, estimate});
}

} // namespace pm::adaptive
