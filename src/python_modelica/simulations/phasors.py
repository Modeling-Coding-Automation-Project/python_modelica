"""Peak phasors on the sine reference used by the three-phase sources."""

import cmath
from collections.abc import Mapping
import math

import numpy as np


def polar(peak):
    """Return the magnitude, principal angle in radians and RMS magnitude."""
    amplitude = abs(peak)
    return {"amplitude": amplitude, "phase": cmath.phase(peak) if peak else 0.0,
            "rms": amplitude / math.sqrt(2)}


def format_phasor(peak):
    if not isinstance(peak, complex):
        return f"{peak:.12g}"
    phase = f"{math.degrees(cmath.phase(peak)):.12g}°" if peak else "—"
    return f"{abs(peak):.12g} ∠ {phase}"


def instantaneous(time, frequency, peak):
    """Reconstruct a sine-referenced phasor or repeat a real DC measurement."""
    if not isinstance(peak, complex):
        return np.full_like(time, peak, dtype=float)
    angle = (2 * np.pi * frequency) * time
    return peak.real * np.sin(angle) + peak.imag * np.cos(angle)


class Waveforms(Mapping):
    """Expose the normal real-valued time series without materializing the entire grid."""

    def __init__(self, time, frequency, phasors):
        self.time = time
        self.frequency = frequency
        self.phasors = phasors

    def __len__(self):
        return len(self.phasors)

    def __iter__(self):
        return iter(self.phasors)

    def __getitem__(self, key):
        return instantaneous(self.time, self.frequency, self.phasors[key])
