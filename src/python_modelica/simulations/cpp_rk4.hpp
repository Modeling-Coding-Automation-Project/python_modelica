#pragma once

#include "cpp_matrix.hpp"
#include <cmath>

namespace pm {

// As in numpy.mod, the result has the divisor's sign, including for reverse
// rotation.
inline double mod(double x, double y) {
  const double r = std::fmod(x, y);
  if (r == 0.0)
    return std::copysign(0.0, y);
  return std::signbit(r) == std::signbit(y) ? r : r + y;
}

namespace detail {

// Match the operation order of simulator.rk4, including division after scaling.
template <class Vector, std::size_t... I>
Vector advance(const Vector &y, double h, const Vector &k, double divisor,
               std::index_sequence<I...>) {
  Vector result;
  (result.template set<I, 0>(y.template get<I, 0>() +
                             h * k.template get<I, 0>() / divisor),
   ...);
  return result;
}

} // namespace detail

// Python resolves discontinuities and samples live inputs at the start,
// midpoint and end. The two midpoint evaluations have distinct trial states.
template <std::size_t N, std::size_t Count, bool Varying, class Rate>
Array rk4(double start, const Array &state, double end, const Array &inputs,
          Rate rate) {
  const auto y = from_numpy<Dense<N, 1>>(state);
  if (inputs.ndim() != 1 || inputs.size() != Count * (Varying ? 3 : 1)) {
    throw pybind11::value_error("Unexpected RK4 input count");
  }
  const double *p = inputs.data();
  constexpr auto stride = Varying ? Count : 0;
  constexpr auto indices = std::make_index_sequence<N>{};
  Dense<N, 1> result;
  {
    pybind11::gil_scoped_release release;
    const double h = end - start;
    const double mid = start + h / 2;
    const auto k1 = rate(start, y, p);
    const auto k2 =
        rate(mid, detail::advance(y, h, k1, 2, indices), p + stride);
    const auto k3 =
        rate(mid, detail::advance(y, h, k2, 2, indices), p + stride);
    const auto k4 =
        rate(end, detail::advance(y, h, k3, 1, indices), p + 2 * stride);
    result = detail::advance(y, h, k1 + k2 * 2.0 + k3 * 2.0 + k4, 6, indices);
  }
  return to_numpy(result, true);
}

} // namespace pm
