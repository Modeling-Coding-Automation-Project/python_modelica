"""Section aerodynamics at a moving frame, with world-resolved wind and force."""

from math import atan2, hypot, pi, remainder

from .spatial import _rotation


def wing_force(p, pose, u, incidence=None):
    """+X forward, +Y span, +Z up. Ignore flow parallel to the span."""
    rotation = _rotation(pose.quaternion)
    wind = (p["windX"], p["windY"], p["windZ"])
    x, _, z = rotation.T @ (pose.linear @ u - wind)
    speed = hypot(x, z)
    if not speed:
        return (0.,) * 7
    setting = p["incidence"] if incidence is None else incidence
    alpha = remainder(atan2(-z, x) + setting, 2 * pi)
    # Limit the small-angle law and taper lift to zero at broadside.
    # Reverse flow is outside this model's lift envelope. Drag remains passive.
    cl = max(-p["CLmax"], min(p["CLmax"], p["CL0"] + p["CLalpha"] * alpha))
    cl *= min(1., max(0., 2. - abs(alpha) * (4. / pi)))
    scale = .5 * p["rho"] * p["S"] * speed**2
    lift = scale * cl
    drag = scale * (p["CD0"] + p["k"] * cl**2)
    # Lift is perpendicular to the actual flow, including at nonzero incidence.
    force = rotation @ ((-z * lift - x * drag) / speed,
                        0., (x * lift - z * drag) / speed)
    return speed, alpha, lift, drag, *force
