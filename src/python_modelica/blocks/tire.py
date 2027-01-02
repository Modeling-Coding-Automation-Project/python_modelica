"""Shared rolling kinematics and steady-state tire forces in wheel axes."""

from math import atan, copysign, hypot, sin, tanh

from ..i18n import tr


ROTATIONAL = ("MagicFormulaTire", "FialaTire", "BrushTire")
SPATIAL = tuple(kind + "3D" for kind in ROTATIONAL)


def parameters(kind):
    """Share the two new tread laws between axle and road-contact blocks."""
    yield "Cx", "N", 60000, "positive"
    if kind in SPATIAL:
        yield "Cy", "N/rad", 45000, "positive"
    yield "muStatic", "", 1, "nonnegative"
    yield "muSliding", "", .85, "nonnegative"
    yield "relaxationX", "m", 0, "nonnegative"
    if kind in SPATIAL:
        yield "relaxationY", "m", 0, "nonnegative"
    if kind == "FialaTire3D":
        yield "camberStiffness", "N/rad", 0, "nonnegative"
    if kind == "BrushTire3D":
        yield "nominalLoad", "N", 0, "nonnegative"


def validate(name, params):
    if not params["slipMin"] < 0 < params["slipMax"]:
        raise ValueError(tr("server.tireSlipRange", name=name))
    if "muStatic" in params:
        validate_friction(name, params["muStatic"], params["muSliding"])


def validate_friction(name, static, sliding):
    if sliding > static:
        raise ValueError(tr("server.tireFriction", name=name))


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


def fiala(slip, tangent, load, cx, cy, static, sliding, camber_thrust=0.):
    """Return Fx, Fy and the sticking fraction of the lateral contact patch."""
    mu = static - (static - sliding) * min(1., hypot(slip, tangent))
    limit = mu * load
    if limit <= 0:
        return 0., 0., 0.
    fx = cx * slip
    if abs(fx) > .5 * limit:
        fx = copysign(limit * (1 - .25 * limit / abs(fx)), fx)
    y = -cy * tangent
    h = max(0., 1 - abs(y) / (3 * limit))
    # Factor 1 - h³ to preserve the linear slope at small slip.
    fy = copysign(min(abs(y) / 3, limit) * (1 + h + h * h), y) + camber_thrust
    demand = hypot(fx, fy)
    if demand > limit:
        fx *= limit / demand
        fy *= limit / demand
    return fx, fy, h


def brush(slip, tangent, load, cx, cy, static, sliding):
    """Integrate elastic and sliding shear over a parabolic pressure profile."""
    limit = static * load
    if limit <= 0:
        return 0., 0., 0.
    x, y = cx * slip, -cy * tangent
    demand = hypot(x, y)
    if demand == 0:
        return 0., 0., 1.
    # Coordinate from the leading edge, normalised by patch length. The
    # stick/slip boundary is shared by both components of the bristle force.
    q = min(1., demand / (3 * limit))
    h = 1 - q
    scale = h * h + sliding * load * q * q * (3 - 2 * q) / demand
    return x * scale, y * scale, h


def relaxation_rate(state, target, v, low, length, load):
    """One relaxation length reduces the tread slip error by a factor of e."""
    return max(abs(v), low) / length * ((target if load > 0 else 0.) - state)


def elastic_load(v, w, radius, load, cx, static, sliding, v_low, slip_min, slip_max, resistance,
                 use_brush, length=0., state=0.):
    """Evaluate the same tread as a spatial wheel with zero lateral slip."""
    speed = radius * w
    slip = longitudinal_slip(v, speed, v_low, slip_min, slip_max)
    rate = relaxation_rate(state, slip, v, v_low,
                           length, load) if length else 0.
    law = brush if use_brush else fiala
    force, _, _ = law(state if length else slip, 0.,
                      load, cx, 0., static, sliding)
    rolling = resistance * radius * load * tanh(speed / v_low)
    return slip, force, rolling, rate
