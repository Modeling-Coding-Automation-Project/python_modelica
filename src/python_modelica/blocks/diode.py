"""Diode functions used by the numerical simulator."""

import math

import numpy as np

from ..i18n import tr


def zener_current(v, breakdown, iz, zz, leakage, vf, ron):
    """Continuous reverse breakdown, leakage and forward conduction."""
    reverse = (v + breakdown) / zz - iz
    off = leakage * v
    if np.isscalar(reverse) and np.isscalar(off) and np.isscalar(vf) and np.isscalar(ron):
        return min(reverse, off) if v <= vf else leakage * vf + (v - vf) / ron
    return np.where(v <= vf, np.minimum(reverse, off), leakage * vf + (v - vf) / ron)


def zener_line(v, breakdown, iz, zz, leakage, vf, ron):
    """Slope and intercept for the active segment of the Zener characteristic."""
    if (v + breakdown) / zz - iz < leakage * v:
        return 1 / zz, breakdown / zz - iz
    if v > vf:
        return 1 / ron, vf * (leakage - 1 / ron)
    return leakage, 0.0


def ideal_diode_gap(b, a, c):
    """Solve min(a*d + b, c*d - b) = 0 for d, on scalars or arrays."""
    # A zero slope clamps the voltage or current. At the origin the other
    # quantity is then undetermined. Past it there is no solution.
    if np.any((a < 0) | (c < 0) | ((a == 0) & (b <= 0)) | ((c == 0) & (b >= 0))):
        raise ValueError(tr("server.idealDiodeSolution"))
    return np.abs(b) / np.where(b > 0, c, a)


def ideal_diode_pair(a, b1, b2):
    """Solve two opposing ideal clamps, for stages or arrays of saved samples."""
    # x1 + x2 = span. With both diodes blocking, d1=x1 and d2=x2,
    # so (1-2a)*x1 = b1-a*span. Beyond either end of [0, span]
    # one diode conducts and the other holds the entire reverse voltage.
    span = b1 + b2
    scale = 1 - 2 * a
    left, right = b1 - a * span, b2 - a * span
    if np.any((span < 0) | (a <= 0) | (scale < 0) | ((scale == 0) & (left == 0))):
        raise ValueError(tr("server.idealDiodeSolution"))
    if np.isscalar(span) and np.isscalar(a):
        if left < 0:
            return -left / a, span
        if right < 0:
            return span, -right / a
        return left / scale, right / scale
    divisor = np.where(scale == 0, 1, scale)
    return (np.where(left < 0, -left / a, np.where(right < 0, span, left / divisor)),
            np.where(right < 0, -right / a, np.where(left < 0, span, right / divisor)))


def limited_exp(z, limit):
    """Evaluate exp(z) with a linear continuation above limit, also for arrays."""
    # Bound the exponent before evaluation to avoid overflow in the linear branch.
    return np.exp(np.minimum(z, limit)) * (1 + np.maximum(z - limit, 0))


def _linear_inverse(b, k, limit, scale):
    """Invert the linear continuation with scale = exp(-limit)."""
    return (b * scale + limit - 1) / (1 + k * scale)


def inverse_exp(b, k, limit, weight=1):
    """Solve weight*limited_exp(z, limit) + k*z = b for a scalar z."""
    if weight == 0:  # An ideal switch fixes the voltage directly.
        return b / k
    if weight != 1:
        b, k = b / weight, k / weight
    if k < 0:
        raise ValueError(tr("server.diodeVoltage"))
    scale = math.exp(-limit)
    if (b - k * limit) * scale > 1:
        return _linear_inverse(b, k, limit, scale)
    if k == 0:
        return math.log(b)

    # Solve u + exp(u) = a, where z = log(k) + u. Starting above
    # the root avoids both exp(b/k) overflow and large cancellations.
    x = b / k
    log_k = math.log(k)
    a = x - log_k
    u = math.log(a) if a > 1 else min(0.0, a)
    for _ in range(12):
        w = math.exp(u)
        correction = (u + (w - a)) / (1 + w)
        u -= correction
        if abs(correction) <= 1e-15 * max(1, abs(u)):
            break
    return log_k + u if x > 0 else x - math.exp(u)
