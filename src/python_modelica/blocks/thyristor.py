"""Dynamic three-terminal SCR, following Modelica Analog.Semiconductors.Thyristor."""

import math

import numpy as np


def conductance(control, ron, roff):
    """Cubic interpolation in log resistance between Voff=1.5 V and Von=5 V."""
    if np.isscalar(control):
        if control <= 1.5:
            return 1 / roff
        if control >= 5:
            return 1 / ron
        u = (control - 1.5) / 3.5
    else:
        u = np.clip((control - 1.5) / 3.5, 0, 1)
    return (roff / ron)**(u * u * (3 - 2 * u)) / roff


def anode_line(voltage, control, ron, roff, breakdown, width):
    """Return the slope and intercept of the local anode I-V characteristic."""
    if voltage >= -breakdown:
        return conductance(control, ron, roff), 0.
    # Continue along the tangent at 30 thermal voltages, including during
    # Newton iterations whose first voltage can exceed the supply rails.
    z = min(-(voltage + breakdown) / width, 30.)
    current = -breakdown / roff * math.exp(z)
    slope = -current / width
    return slope, current + slope * (breakdown + width * z)


def thyristor_current(voltage, control, ron, roff, breakdown, width):
    """Anode current for a directly imposed voltage or a reconstructed node."""
    if np.isscalar(voltage) and np.isscalar(control):
        slope, offset = anode_line(voltage, control, ron, roff, breakdown, width)
        return slope * voltage + offset
    z = -(voltage + breakdown) / width
    reverse = -breakdown / roff * np.exp(np.minimum(z, 30)) * (1 + np.maximum(z - 30, 0))
    return np.where(z > 0, reverse, conductance(control, ron, roff) * voltage)


def gate_line(voltage, vgt, igt, ref):
    if voltage < ref:
        return igt / vgt, 0.
    slope = igt / (vgt - ref)
    return slope, -slope * ref**2 / vgt


def thyristor_gate(voltage, vgt, igt, ref):
    """The two gate conductances meet at the knee voltage vRef."""
    if np.isscalar(voltage):
        slope, offset = gate_line(voltage, vgt, igt, ref)
        return slope * voltage + offset
    return np.where(voltage < ref, voltage * igt / vgt, (voltage - ref**2 / vgt) * igt / (vgt - ref))


def thyristor_rate(control, voltage, current, gate, breakover, holding, trigger, ton, toff):
    """Internal control voltage stores conduction across a gate pulse."""
    main = 5. if current > holding or voltage > breakover else 0.
    gain = min(10., max(0., 1e4 * (gate - 0.95 * trigger)))
    delta = main + gain * voltage - control
    return delta / (1.87 * ton if delta > 0 else 0.638 * toff)
