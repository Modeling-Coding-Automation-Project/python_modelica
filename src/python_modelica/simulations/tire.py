"""Road contact of a rolling wheel. The hub frame's local +Y is the axle."""

from math import atan2, hypot, tanh

from ..blocks.tire import longitudinal_load, magic_formula
from .spatial import _rotation


def tire_load(p, pose, u):
    """Return the hub wrench in world axes and signals in level wheel axes.

    The axle determines the heading independently of the spin angle. In the
    road frame, +X points forward, +Y left and +Z up. A positive spin drives
    the wheel forward. The road is the horizontal plane at groundZ.
    """
    ax, ay, az = _rotation(pose.quaternion)[:, 1]
    horizontal = hypot(ax, ay)
    # Only a horizontal wheel (vertical axle) has no preferred heading.
    cos_yaw, sin_yaw = (ay / horizontal, -ax / horizontal) if horizontal > 1e-12 else (1., 0.)
    camber = atan2(az, horizontal)
    vx, vy, vz = pose.linear @ u
    wx, wy, wz = pose.omega
    v = cos_yaw * vx + sin_yaw * vy
    w = ax * wx + ay * wy + az * wz
    roll = cos_yaw * wx + sin_yaw * wy

    # The lowest point is in the wheel plane. Its distance below the hub
    # decreases under load, affecting both the rolling speed and torque arm.
    height = pose.position[2] - p["groundZ"]
    radius = p["radius"]
    gap = height - radius * horizontal
    loaded = min(radius, max(0., height) / horizontal) if horizontal > 1e-12 else 0.
    depth, offset = loaded * horizontal, loaded * az
    gap_rate = vz + radius * az * roll
    fz = max(0., -p["k"] * gap - p["c"] * gap_rate) if gap < 0 else 0.

    # Evaluate slip at the point where lateral force acts, including the
    # yaw velocity at the pneumatic trail. The trail reverses in reverse.
    low = p["vLow"]
    trail = p["trail"] * tanh(v / low)
    side = -sin_yaw * vx + cos_yaw * vy + depth * roll - trail * wz
    alpha = atan2(side, max(abs(v), low))
    slip, fx, resistance = longitudinal_load(v, w, loaded, fz, p["B"], p["C"], p["D"], p["E"],
                                             low, p["slipMin"], p["slipMax"], p["rollingResistance"])
    fy = -fz * magic_formula(alpha, p["By"], p["Cy"], p["Dy"], p["Ey"])
    # Share one friction ellipse instead of independently saturating each axis.
    demand = hypot(fx / p["D"], fy / p["Dy"])
    if demand > fz:
        fx *= fz / demand
        fy *= fz / demand

    # Shift the patch forces to the hub and apply rolling resistance along
    # the tilted axle. Projecting this wrench also loads the spin joint.
    mx = offset * fz + depth * fy
    my = -depth * fx - horizontal * resistance
    mz = -offset * fx - trail * fy - az * resistance
    force = (cos_yaw * fx - sin_yaw * fy, sin_yaw * fx + cos_yaw * fy, fz)
    torque = (cos_yaw * mx - sin_yaw * my, sin_yaw * mx + cos_yaw * my, mz)
    return force, torque, (gap, slip, alpha, camber, fx, fy, fz, mx, my, mz, v, w)
