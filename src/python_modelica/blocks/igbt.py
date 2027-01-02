"""Static IGBT characteristic and piecewise-linear switching balances."""

from bisect import bisect_right

import numpy as np

from ..i18n import tr
from .diode import zener_line
from .fet import fet_line, junction_line
from .thyristor import anode_line, gate_line


# Default on-state I-V data for the N-channel IGBT.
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
    segment = np.clip(np.searchsorted(
        VCE, voltage, side="right") - 1, 0, len(_SLOPE) - 1)
    return np.where((gate > threshold) & (voltage > 0),
                    _SLOPE[segment] * voltage + _OFFSET[segment], leakage * voltage)


def _solve(count, anodes, gates, zeners, size, data, solve, module, junctions, channels):
    # d = i - v for each semiconductor. The linear network gives x = A*d + b
    # and y = d - x. For an IGBT (x,y) = (-v,i), for an ideal diode the two
    # arguments of min(i,-v) can occur in either order.
    switches = data[:2 * count].reshape(count, 2)
    start = 2 * count
    main = data[start:start + 5 * anodes].reshape(anodes, 5)
    start += 5 * anodes
    gate_data = data[start:start + 3 * gates].reshape(gates, 3)
    start += 3 * gates
    zener_data = data[start:start + 6 * zeners].reshape(zeners, 6)
    start += 6 * zeners
    if junctions:
        diodes = data[start:start + 3 * junctions].reshape(junctions, 3)
        start += 3 * junctions
    if channels:
        channel_data = data[start:start + 4 * channels].reshape(channels, 4)
        start += 4 * channels
        width = channels * (size + 1)
        vgs = data[start:start + width].reshape(channels, size + 1)
        drive_voltage = getattr(
            module, f"gates_{size}_{channels}") if module is not None else None
        start += width
    rows = data[start:].reshape(size, size + 1)
    first_zener = count + anodes + gates
    first_junction = first_zener + zeners
    first_channel = first_junction + junctions
    first_diode = first_channel + channels
    a, b = rows[:, :-1], rows[:, -1]
    base = np.eye(size) - a if module is None else getattr(module,
                                                           f"complement_{size}")(a)
    switch = getattr(module, f"switch_{size}") if module is not None else None
    x, y = b, -b
    clamps = x[first_diode:] < y[first_diode:]
    # Each active I-V segment has an exact linear solution. Re-select
    # segments until that solution also satisfies all branch conditions.
    previous = None
    d = None
    # The SCR and JFET junctions can need one Newton step per thermal
    # voltage. An almost pinched-off channel can also have a small slope.
    for iteration in range(64 if anodes or junctions or channels else 32):
        modes = tuple(_segment(-x[j]) if gate > 0 else 0
                      for j, (gate, _) in enumerate(switches))
        # The SCR's control voltage is a state. Only reverse breakdown
        # and the gate knee can require a new tangent within this stage.
        lines = [anode_line(-x[j], *params)
                 for j, params in enumerate(main, count)]
        lines.extend(gate_line(-x[j], *params)
                     for j, params in enumerate(gate_data, count + anodes))
        lines.extend(zener_line(-x[j], *params)
                     for j, params in enumerate(zener_data, first_zener))
        if junctions:
            lines.extend(junction_line(-x[j], *p)
                         for j, p in enumerate(diodes, first_junction))
        tangents = []
        if channels:
            # Start at Vds = 0 so an initially saturated channel (zero
            # slope) can also be solved against a large load resistor.
            if d is None:
                drive = vgs[:, -1]
            elif drive_voltage is None:
                drive = vgs[:, :-1] @ d + vgs[:, -1]
            else:
                drive = drive_voltage(vgs[:, :-1], d, vgs[:, -1])
            tangents = [fet_line(0. if d is None else -x[j], gate, *params)
                        for j, (gate, params) in enumerate(zip(drive, channel_data), first_channel)]
        active = modes, tuple(clamps), lines, tangents
        if previous == active:
            return d
        previous = active
        matrix = base.copy()
        load = b.copy()
        # For each IGBT, y = -gain*x + offset. For a diode the smaller
        # of x and y must be zero; the initial matrix already imposes y=0.
        for j, mode in enumerate(modes):
            gain = _SLOPE[mode - 1] if mode else switches[j, 1]
            offset = _OFFSET[mode - 1] if mode else 0
            matrix[j] += gain * a[j]
            load[j] += offset - gain * b[j]
        for j, (gain, offset) in enumerate(lines, count):
            matrix[j] += gain * a[j]
            load[j] += offset - gain * b[j]
        for j, (gds, gm, offset) in enumerate(tangents, first_channel):
            # i = -gds*(A*d + b) + gm*(C*d + e) + offset.
            gate = vgs[j - first_channel]
            matrix[j] += gds * a[j] - gm * gate[:-1]
            load[j] += offset - gds * b[j] + gm * gate[-1]
        for j, clamp in enumerate(clamps, first_diode):
            if clamp:
                matrix[j], load[j] = a[j], -b[j]
        if channels and iteration >= 8 and d is not None:
            # A nearly open channel may alternate between nearby voltages
            # even at machine precision in current. At its tangent point d
            # the linearized system has the exact nonlinear residual.
            residual = (matrix @ d - load if module is None else
                        getattr(module, f"error_{size}")(matrix, d, load))
            if np.all(np.abs(residual) <= 32 * np.finfo(float).eps * np.maximum(1., np.abs(load))):
                return d
        try:
            updated = solve(matrix, load)
        except np.linalg.LinAlgError as exc:
            # With zero leakage, an open bridge can leave an inductor
            # without a current path. Switch the diode whose current must
            # become positive. Never accept a least-squares result as the
            # circuit solution.
            if len(clamps) or zeners:
                trial = np.linalg.lstsq(matrix, load, rcond=None)[0]
                error = (matrix @ trial - load if module is None else
                         getattr(module, f"error_{size}")(matrix, trial, load))
                tol = 1e-12 * max(1, np.max(np.abs(load)))
                # A current-driven Zener with zero leakage cannot stay
                # open. The residual gives the required current direction.
                for j, (vz, _, _, goff, vf, ron) in enumerate(zener_data, first_zener):
                    if goff == 0 and lines[j - count][0] == 0 and abs(error[j]) > tol:
                        x = x.copy()
                        x[j] = vz if error[j] < 0 else -vf - ron * error[j]
                        break
                else:
                    if not len(clamps) or max(error[first_diode:]) <= tol:
                        raise ValueError(
                            tr("server.undeterminedVariables")) from exc
                    k = np.argmax(error[first_diode:])
                    clamps[k] = not clamps[k]
                d = None
                continue
            raise ValueError(tr("server.undeterminedVariables")) from exc
        # At a knot (notably v=0 on a conducting antiparallel diode),
        # roundoff can alternate between two equally valid segments.
        if d is not None and np.max(np.abs(updated - d)) <= 1e-12 * max(1, np.max(np.abs(updated))):
            return updated
        d = updated
        if switch is None:
            x = a @ d + b
            y = d - x
        else:
            x, y = switch(a, d, b)
        clamps = x[first_diode:] < y[first_diode:]
    raise ValueError(tr("server.nonlinearConstraints"))


def semiconductor_gaps(count, anodes, gates, zeners, size, *coefficients, solve=np.linalg.solve, products=None,
                       junctions=0, channels=0):
    """Solve one integration stage or the vector of recorded time samples."""
    module = products.module if products is not None else None
    if all(np.isscalar(value) or np.ndim(value) == 0 for value in coefficients):
        return _solve(count, anodes, gates, zeners, size, np.asarray(coefficients, dtype=float), solve, module,
                      junctions, channels)
    rows = np.stack(np.broadcast_arrays(*coefficients), axis=-1)
    return np.asarray([_solve(count, anodes, gates, zeners, size, row, solve, module, junctions, channels)
                       for row in rows]).T


def fet_gaps(count, anodes, gates, zeners, junctions, channels, size, *coefficients,
             solve=np.linalg.solve, products=None):
    return semiconductor_gaps(count, anodes, gates, zeners, size, *coefficients,
                              junctions=junctions, channels=channels, solve=solve, products=products)


def switching_gaps(count, anodes, gates, size, *coefficients):
    return semiconductor_gaps(count, anodes, gates, 0, size, *coefficients)


def igbt_gaps(count, size, *coefficients):
    return switching_gaps(count, 0, 0, size, *coefficients)
