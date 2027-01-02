"""Periodic input voltages and integration across edges and turning points."""

from dataclasses import dataclass
import math
from numbers import Real

import numpy as np

from ..i18n import tr


@dataclass(frozen=True)
class PulsePattern:
    """A held PWM command, sampled on the physical grid with a free-running carrier."""

    frequency: float
    high: float
    intervals: tuple[tuple[float, float], ...]

    def __post_init__(self):
        def finite(value):
            return isinstance(value, Real) and not isinstance(value, bool) and math.isfinite(value)

        if not (finite(self.frequency) and self.frequency > 0 and finite(self.high)
                and all(finite(a) and finite(b) and 0 <= a <= b <= 1 for a, b in self.intervals)):
            raise ValueError(tr("server.pulsePattern"))

    def value_at(self, time):
        # Snap grid timestamps just below an edge to its right-hand value.
        cycles = time * self.frequency
        phase = (cycles + 4 * math.ulp(cycles)) % 1
        return self.high if any(a <= phase < b for a, b in self.intervals) else 0.0


def comparator_input(time, frequency, amplitude, reference):
    """Sample the comparator's internal trapezoid at scalar or array times."""
    cycles = time * frequency
    ramp = 10 * np.abs(np.mod(cycles, 1) - 0.5) - 2.5
    voltage = amplitude * np.clip(ramp, -1, 1)
    # A few ulps in the sampled phase become a voltage error on a ramp.
    # Preserve the exact tie at a crossing without changing external inputs.
    tolerance = 10 * amplitude * (4 * np.spacing(cycles) + np.finfo(float).eps)
    crossing = (np.abs(ramp) < 1) & (abs(reference) <= amplitude) & (
        np.abs(voltage - reference) <= tolerance)
    return np.where(crossing, reference, voltage)


def pulse_level(time, frequency, duty):
    """Right-continuous unit pulse for a scalar time or a vector of output times."""
    if duty == 0 or duty == 1:
        return duty
    cycles = time * frequency
    # A grid timestamp can be a few ulps below an exact rising or falling edge.
    tolerance = 4 * np.spacing(cycles)
    phase = cycles - np.floor(cycles + tolerance)
    return 1.0 * ((phase <= tolerance) | (phase + tolerance < duty))


def triangle_level(time, frequency):
    """Unit triangle at a scalar stage time or a vector of output times."""
    cycles = time * frequency
    # Twice the distance to the nearest whole cycle, with rounded grid
    # timestamps snapped to the exact minimum or maximum.
    level = 2 * np.abs(cycles - np.rint(cycles))
    nearest = np.rint(level)
    return np.where(np.abs(level - nearest) <= 8 * np.spacing(cycles), nearest, level)


def _switching_phases(pulse):
    if len(pulse) == 1:
        return (0.5, 1)
    if len(pulse) == 2:
        _, duty = pulse
        return (duty, 1) if 0 < duty < 1 else ()
    _, amplitude, reference = pulse
    if not -amplitude <= reference < amplitude:
        return ()
    # The falling ramp crosses zero at 1/4 period, with slope -10 * amplitude.
    falling = 0.25 - 0.1 * (reference / amplitude)
    return falling, 1 - falling, 1 + falling


def pulse_intervals(start, stop, pulses):
    """Yield each continuous interval and the input levels at its stage times."""
    levels = [None] * len(pulses)
    triangles = [(i, pulse[0])
                 for i, pulse in enumerate(pulses) if len(pulse) == 1]

    def levels_at(t):
        # Unlike a switch, a ramp varies within the integration interval.
        for i, frequency in triangles:
            levels[i] = triangle_level(t, frequency)
        return levels

    while start < stop:
        end = stop
        for pulse in pulses:
            phases = _switching_phases(pulse)
            if phases:
                frequency = pulse[0]
                cycles = start * frequency
                # Treat a rounded period boundary as the new cycle, just as
                # pulse_level does (for example, 0.29 * 100 rounds below 29).
                cycle = math.floor(cycles + 4 * math.ulp(cycles))
                for phase in phases:
                    edge = (cycle + phase) / frequency
                    if edge > start:
                        end = min(end, edge)
                        break
        # Use a single switch position for all RK stages in this interval,
        # including k4 at the left limit of the next switching instant.
        midpoint = start + (end - start) / 2
        for i, pulse in enumerate(pulses):
            if len(pulse) == 2:
                levels[i] = pulse_level(midpoint, *pulse)
            elif len(pulse) == 3:
                levels[i] = comparator_input(midpoint, *pulse)
        yield start, end, levels_at
        start = end


def advance_pulsed(advance, rate, start, state, stop, pulses):
    """Split at waveform boundaries without adding controller ticks or samples."""
    for begin, end, levels_at in pulse_intervals(start, stop, pulses):
        state = advance(lambda t, y: rate(
            t, y, levels_at(t)), begin, state, end)
    return state
