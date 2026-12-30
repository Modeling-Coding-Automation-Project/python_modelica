"""Shared tread kinematics and Magic Formula tire characteristics."""

from math import atan, sin, tanh

from ..i18n import tr


def validate(name, params):
    if not params["slipMin"] < 0 < params["slipMax"]:
        raise ValueError(tr("server.tireSlipRange", name=name))


def magic_formula(slip, B, C, D, E):
    """Signed friction coefficient for a dimensionless slip or slip angle in radians."""
    x = B * slip
    return D * sin(C * atan(x - E * (x - atan(x))))


def _smooth_floor(value, lower, width):
    """Join a constant and the identity through a short quadratic segment."""
    if value <= lower - width:
        return lower
    if value >= lower + width:
        return value
    return lower + (value - lower + width)**2 / (4 * width)


def longitudinal_slip(v, circumferential_speed, v_low, slip_min, slip_max):
    """Positive when driving forwards. A locked wheel sliding forwards gives -1."""
    # Smooth over 0.1 m/s at the velocity floor and 0.1 at the slip limits.
    # Reduce the widths if needed to preserve linearity near zero.
    denominator = _smooth_floor(abs(v), v_low, min(.05, .5 * v_low))
    slip = (circumferential_speed - v) / denominator
    if slip < 0:
        return _smooth_floor(slip, slip_min, min(.05, -.5 * slip_min))
    return -_smooth_floor(-slip, -slip_max, min(.05, .5 * slip_max))


def longitudinal_load(v, w, radius, normal_load, B, C, D, E, v_low, slip_min, slip_max, resistance):
    """Rigid tire with rolling resistance applied as a moment about the axle."""
    speed = radius * w
    slip = longitudinal_slip(v, speed, v_low, slip_min, slip_max)
    force = normal_load * magic_formula(slip, B, C, D, E)
    rolling = resistance * radius * normal_load * tanh(speed / v_low)
    return slip, force, rolling
