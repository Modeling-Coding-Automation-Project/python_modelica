"""Quasistatic Shichman-Hodges currents and tangents for the FET branches."""

import math

import numpy as np


def _channel(v, gate, sign, threshold, beta, modulation):
    """D-to-S current and derivatives with respect to Vds and Vgs.

    The squared overdrives at the source and drain exchange roles in
    inverse mode. For the insulated gate device beta is half its gain K.
    """
    u = sign * (gate - threshold)
    w = u - sign * v
    if np.isscalar(u) and np.isscalar(w):
        source, drain = max(u, 0.), max(w, 0.)
        delta = sign * v if source and drain else source - drain
    else:
        source, drain = np.maximum(u, 0.), np.maximum(w, 0.)
        delta = np.where((source > 0.) & (drain > 0.),
                         sign * v, source - drain)
    # Factor the difference of squares for small drain-source voltages.
    base = sign * beta * delta * (source + drain)
    gain = 1 + modulation * abs(v)
    gds = 2 * beta * drain * gain + modulation * abs(base)
    gm = 2 * beta * delta * gain
    return base * gain, gds, gm


def fet_current(v, gate, sign, threshold, beta, modulation):
    return _channel(v, gate, sign, threshold, beta, modulation)[0]


def fet_line(v, gate, *parameters):
    """Coefficients of i = gds * v + gm * gate + offset at this operating point."""
    current, gds, gm = _channel(v, gate, *parameters)
    return gds, gm, current - gds * v - gm * gate


def gate_junction(v, sign, saturation, vt):
    """G-to-D or G-to-S diode, continued linearly beyond 40 thermal voltages."""
    z = sign * v / vt
    return sign * saturation * (np.expm1(np.minimum(z, 40)) + math.exp(40) * np.maximum(0., z - 40))


def junction_line(v, sign, saturation, vt):
    z = min(sign * v / vt, 40.)
    slope = saturation * math.exp(z) / vt
    return slope, sign * saturation * (math.expm1(z) - z * math.exp(z))
