"""Periodic input voltages and integration across pulse edges."""

import math

import numpy as np


def comparator_input(time, frequency, amplitude, reference):
    """Sample the comparator's internal trapezoid at scalar or array times."""
    cycles = time * frequency
    ramp = 10 * np.abs(np.mod(cycles, 1) - 0.5) - 2.5
    voltage = amplitude * np.clip(ramp, -1, 1)
    # A few ulps in the sampled phase become a voltage error on a ramp.
    # Preserve the exact tie at a crossing without changing external inputs.
    tolerance = 10 * amplitude * (4 * np.spacing(cycles) + np.finfo(float).eps)
    crossing = (np.abs(ramp) < 1) & (abs(reference) <= amplitude) & (np.abs(voltage - reference) <= tolerance)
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


def _switching_phases(pulse):
    if len(pulse) == 2:
        _, duty = pulse
        return (duty, 1) if 0 < duty < 1 else ()
    _, amplitude, reference = pulse
    if not -amplitude <= reference < amplitude:
        return ()
    # The falling ramp crosses zero at 1/4 period, with slope -10 * amplitude.
    falling = 0.25 - 0.1 * (reference / amplitude)
    return falling, 1 - falling, 1 + falling


def advance_pulsed(advance, rate, start, state, stop, pulses):
    """Split a base step at pulse edges without adding controller ticks or samples."""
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
        levels = tuple(pulse_level(midpoint, *pulse) if len(pulse) == 2
                       else comparator_input(midpoint, *pulse) for pulse in pulses)
        state = advance(lambda t, y: rate(t, y, levels), start, state, end)
        start = end
    return state
