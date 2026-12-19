"""Rectangular voltage waveforms and integration across their switching edges."""

import math

import numpy as np


def pulse_level(time, frequency, duty):
    """Right-continuous unit pulse for a scalar time or a vector of output times."""
    if duty == 0 or duty == 1:
        return duty
    cycles = time * frequency
    # A grid timestamp can be a few ulps below an exact rising or falling edge.
    tolerance = 4 * np.spacing(cycles)
    phase = cycles - np.floor(cycles + tolerance)
    return 1.0 * ((phase <= tolerance) | (phase + tolerance < duty))


def advance_pulsed(advance, rate, start, state, stop, pulses):
    """Split a base step at pulse edges without adding controller ticks or samples."""
    while start < stop:
        end = stop
        for frequency, duty in pulses:
            if 0 < duty < 1:
                cycles = start * frequency
                # Treat a rounded period boundary as the new cycle, just as
                # pulse_level does (for example, 0.29 * 100 rounds below 29).
                cycle = math.floor(cycles + 4 * math.ulp(cycles))
                edge = (cycle + duty) / frequency
                if edge <= start:
                    edge = (cycle + 1) / frequency
                if edge > start:
                    end = min(end, edge)
        # Use a single switch position for all RK stages in this interval,
        # including k4 at the left limit of the next switching instant.
        midpoint = start + (end - start) / 2
        levels = tuple(pulse_level(midpoint, f, duty) for f, duty in pulses)
        state = advance(lambda t, y: rate(t, y, levels), start, state, end)
        start = end
    return state
