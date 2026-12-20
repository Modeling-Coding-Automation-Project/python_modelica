"""Static IGBT characteristic and piecewise-linear switching balances."""

from bisect import bisect_right

import numpy as np

from ..i18n import tr


# Default on-state I-V data, simplified N-channel IGBT (IGBT.pdf, p. 17).
VCE = (0, 1.1, 1.3, 1.45, 1.75, 2.25, 2.7)
IC = (0, 10, 50, 100, 200, 400, 600)
_SLOPE = np.diff(IC) / np.diff(VCE)
_OFFSET = IC[:-1] - _SLOPE * VCE[:-1]


def _segment(voltage):
    # Zero denotes reverse bias. Forward segments are numbered 1 through 6.
    return min(bisect_right(VCE, voltage), len(_SLOPE))


def igbt_current(voltage, gate, threshold, leakage):
    """Linear interpolation, extending the final segment beyond 600 A."""
    if np.isscalar(voltage) and np.isscalar(gate):
        if gate <= threshold or voltage <= 0:
            return leakage * voltage
        index = _segment(voltage) - 1
        return _SLOPE[index] * voltage + _OFFSET[index]
    segment = np.clip(np.searchsorted(VCE, voltage, side="right") - 1, 0, len(_SLOPE) - 1)
    return np.where((gate > threshold) & (voltage > 0),
                    _SLOPE[segment] * voltage + _OFFSET[segment], leakage * voltage)


def _solve(count, size, data):
    # d = i - v for each semiconductor. The linear network gives x = A*d + b
    # and y = d - x. For an IGBT (x,y) = (-v,i), for an ideal diode the two
    # arguments of min(i,-v) can occur in either order.
    switches = data[:2 * count].reshape(count, 2)
    rows = data[2 * count:].reshape(size, size + 1)
    a, b = rows[:, :-1], rows[:, -1]
    identity = np.eye(size)
    x, y = b, -b
    clamps = x[count:] < y[count:]
    # Each active I-V segment has an exact linear solution. Re-select
    # segments until that solution also satisfies all branch conditions.
    previous = None
    d = None
    for _ in range(32):
        modes = tuple(_segment(-x[j]) if gate > 0 else 0
                      for j, (gate, _) in enumerate(switches))
        active = modes, tuple(clamps)
        if previous == active:
            return d
        previous = active
        matrix = identity - a
        load = b.copy()
        # For each IGBT, y = -gain*x + offset. For a diode the smaller
        # of x and y must be zero; the initial matrix already imposes y=0.
        for j, mode in enumerate(modes):
            gain = _SLOPE[mode - 1] if mode else switches[j, 1]
            offset = _OFFSET[mode - 1] if mode else 0
            matrix[j] += gain * a[j]
            load[j] += offset - gain * b[j]
        for j, clamp in enumerate(clamps, count):
            if clamp:
                matrix[j], load[j] = a[j], -b[j]
        try:
            updated = np.linalg.solve(matrix, load)
        except np.linalg.LinAlgError as exc:
            # With zero leakage, an open bridge can leave an inductor
            # without a current path. Switch the diode whose current must
            # become positive. Never accept a least-squares result as the
            # circuit solution.
            if len(clamps):
                trial = np.linalg.lstsq(matrix, load, rcond=None)[0]
                error = (matrix @ trial - load)[count:]
                k = np.argmax(error)
                if error[k] > 1e-12 * max(1, np.max(np.abs(load))):
                    clamps[k] = not clamps[k]
                    d = None
                    continue
            raise ValueError(tr("server.undeterminedVariables")) from exc
        # At a knot (notably v=0 on a conducting antiparallel diode),
        # roundoff can alternate between two equally valid segments.
        if d is not None and np.max(np.abs(updated - d)) <= 1e-12 * max(1, np.max(np.abs(updated))):
            return updated
        d = updated
        x = a @ d + b
        y = d - x
        clamps = x[count:] < y[count:]
    raise ValueError(tr("server.nonlinearConstraints"))


def igbt_gaps(count, size, *coefficients):
    """Solve one integration stage or the vector of recorded time samples."""
    if all(np.isscalar(value) or np.ndim(value) == 0 for value in coefficients):
        return _solve(count, size, np.asarray(coefficients, dtype=float))
    rows = np.stack(np.broadcast_arrays(*coefficients), axis=-1)
    return np.asarray([_solve(count, size, row) for row in rows]).T
