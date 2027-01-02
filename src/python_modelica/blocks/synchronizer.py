"""Axial and rotational contacts of a cone and dog synchronizer."""

import math

from ..i18n import tr
from . import linear_drives


def make_synchronizer(configurations):
    """Build fixed geometry and friction curves once per synchronizer."""
    settings = {}
    speed_tables, temperature_tables = [], []
    for i, (name, kind, p) in enumerate(configurations):
        if kind == "Synchronizer":
            radius = (p["outerDiameter"] + p["innerDiameter"]) / \
                (4 * math.sin(p["coneAngle"]))
            tables = temperature_tables if p["frictionModel"] == 2 else speed_tables
            settings[i] = (p, radius, len(tables))
            if p["frictionModel"]:
                tables.append((name, p))
    by_speed = linear_drives.make_lookup(speed_tables)
    by_temperature = linear_drives.make_cone_lookup(
        temperature_tables) if temperature_tables else None

    def evaluate(index, position, velocity, angle, slip, temperature=None, response=None):
        p, radius, curve = settings[index]
        sign = 1 - 2 * p["reverse"]
        x, v = sign * position, sign * velocity
        if p["frictionModel"] == 2:
            mu, static_mu, capacity = by_temperature(curve, temperature)
        else:
            mu, static_mu, capacity = p["friction"], p["staticFriction"], p["maxTorque"]
        gap = p["dogGap"]
        start = gap + p["overlap"]
        full = gap + p["toothHeight"]
        stop = full
        dog = heat = 0.
        if p["dogModel"]:
            # Zero relative angle puts a tooth in the centre of the gap.
            # Once inserted, the tooth faces carry torque on either flank.
            phase = math.remainder(angle, math.tau / p["teeth"])
            penetration = abs(phase) - p["backlash"] / 2
            if x <= start:
                if penetration > 0 or abs(slip) > p["engagementSpeed"]:
                    stop = gap
            elif penetration > 0:
                approach = max(0., math.copysign(1., phase) * slip)
                dog = math.copysign(
                    p["dogStiffness"] * penetration + p["dogDamping"] * approach, phase)
                heat += p["dogDamping"] * approach**2
        else:
            dog = capacity * min(1., max(0., (x - start) / (full - start)))

        # The ring follows the sleeve until it seats. Continued sleeve
        # travel compresses, then releases, the detent across the notch.
        x1 = min(stop, max(0., x))
        x2 = min(x1, p["coneGap"])
        width = min(p["notchWidth"], start - p["coneGap"])
        detent = p["peakForce"] * max(0., 1 - abs(2 * (x1 - x2) / width - 1))
        damping, friction = p["shiftDamping"], 0.
        if x >= p["coneGap"]:
            damping += p["detentDamping"]
            friction = p["detentFriction"] * p["peakForce"]
        # Only dissipate energy while compressing a stop, never pull on it.
        compression = side = 0.
        if x >= stop:
            compression, side = x - stop, 1
        elif p["rearStop"] and x <= 0:
            compression, side = x, -1
        elastic = detent + p["stopStiffness"] * compression
        if response is not None:
            # v + a*(F(v)-v) = b. Remove the spring load first to determine
            # the direction of travel, including the unilateral stop damper.
            rhs = v - response * elastic
            if rhs * side > 0:
                damping += p["stopDamping"]
            slope = 1 + response * (damping - 1)
            if slope <= 0:
                raise ValueError(tr("server.shiftDamping"))
            speed = rhs / slope
            if friction and speed:
                from scipy.optimize import brentq

                def residual(u):
                    return slope * u + response * friction * math.tanh(u / p["frictionSpeed"]) - rhs

                speed = brentq(residual, min(
                    0., 2 * speed), max(0., 2 * speed))
            force = elastic + damping * speed + friction * \
                math.tanh(speed / p["frictionSpeed"])
            return sign * (force - speed)
        if v * side > 0:
            damping += p["stopDamping"]
        drag = damping * v + friction * math.tanh(v / p["frictionSpeed"])
        force = elastic + drag
        heat += drag * v
        kinetic = static = 0.
        if detent > p["thresholdForce"]:
            if p["frictionModel"] == 1:
                mu = by_speed(curve, slip)
            kinetic = radius * detent * mu
            static = radius * detent * static_mu
        return sign * force, x1, x2, kinetic, static, dog, heat

    return evaluate
