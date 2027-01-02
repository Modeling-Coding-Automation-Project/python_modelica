"""Static and sliding friction in disc brakes and clutches."""

import math

from ..i18n import tr
from .pulse import pulse_intervals


def _holds(demand, total):
    # The pressure solve can put a load exactly at the limit a few ulps
    # above it. Keep a released brake completely free of holding torque.
    return abs(demand) <= total or (total > 0 and abs(demand) - total <= 32 * math.ulp(total))


def brake_rate(direction, demand, total, held, sliding):
    return held if direction == 0 and _holds(demand, total) else sliding


def contact_speed(first, *others):
    """Match the order used to project the first coordinate at a stop."""
    speed = first + sum(others)
    scale = max(abs(first), *map(abs, others))
    return 0. if abs(speed) <= 32 * math.ulp(scale) else speed


def clutch_capacity(demand, kinetic, upper, lower, one_way):
    """Static capacity in the direction of the required F to B torque."""
    if one_way and demand < 0:
        # The one-way constraint acts even with the plates open.
        return -demand
    if not kinetic:
        return 0.
    return upper if demand >= 0 else -lower


def clutch_speed(time, current, synchronized, speed, demand, total, *settings):
    """Apply an inelastic capture only at a physical tick, never at an RK stage."""
    if speed != 0:
        for i in range(0, len(settings), 4):
            kinetic, tolerance, one_way, initial_lock = settings[i:i + 4]
            if one_way * speed > 0 or (time == 0 and initial_lock and kinetic):
                return synchronized
            if kinetic and abs(speed) <= tolerance and _holds(demand, total):
                return synchronized
    return current


def load_torque(direction, load, response, forward, back=None):
    """Solve T = k*(load + response*T) for a sliding clutch or screw."""
    if not direction or not load:
        return 0.
    if back is None:
        # The clutch takes compression only. Its friction opposes slip.
        k = math.copysign(forward, direction)
    else:
        k = forward if direction * load > 0 else back
    denominator = 1 - k * response
    if denominator <= 0:
        if back is None:
            raise ValueError(tr("server.clutchSelfLock"))
        raise ValueError(tr("server.screwLocked"))
    return k * load / denominator


# Older generated projects import the screw-specific name.
thread_torque = load_torque


def brake_torque(direction, speed, demand, limit, ratio, scale, capacity, total=None, *feedback):
    """Return inward torque, sharing static load between parallel contacts."""
    if total is None:  # Previously generated hydraulic brake models.
        total, capacity = capacity, limit * ratio
    if direction == 0:
        if _holds(demand, total):
            return demand if capacity == total else demand * (capacity / total)
        direction = demand
    if feedback:
        orientation, response, *coefficients = feedback
        return orientation * load_torque(orientation * direction, limit, response, *coefficients)
    # Stribeck transition from breakaway to sliding friction.
    magnitude = limit if ratio == 1 else limit * \
        (1 + (ratio - 1) * math.exp(-(speed / scale)**2))
    return math.copysign(magnitude, direction)


def advance_braked(integrate, rate, start, state, end, pulses, simulator, indices):
    """Split the interval where relative speed reaches zero, then solve at rest.

    The same direction is used at all trial stages up to the stop. This keeps
    an RK stage from reversing the torque before the disc actually stops.
    """
    coordinates = []
    for terms, prescribed, offset in simulator.brake_coordinates:
        if indices is not None:
            terms = [(indices.index(i), sign)
                     for i, sign in terms if i in indices]
        offset += sum(sign * getattr(simulator, name)
                      for name, sign in prescribed)
        coordinates.append((terms, offset))

    def relative(y, terms, offset=0.):
        if len(terms) > 2 or (len(terms) == 2 and offset) or any(abs(a) != 1 for _, a in terms):
            return contact_speed(*(sign * y[i] for i, sign in terms), offset)
        return offset + sum(sign * y[i] for i, sign in terms)

    def speeds(y):
        return tuple(relative(y, terms, offset) if terms else 0. for terms, offset in coordinates)

    def departure(rate, terms, y, dt):
        # With a moving reference, evaluating the locked acceleration in a
        # different order can leave a residual. Do not repeatedly search for
        # a stop if the resulting slip is below the shaft speeds' resolution.
        acceleration = relative(rate, terms)
        if acceleration and abs(acceleration) * dt <= 32 * math.ulp(max(abs(y[i]) for i, _ in terms)):
            return 0.
        return acceleration

    for left, right, levels_at in pulse_intervals(start, end, pulses):
        while left < right:
            initial_speed = speeds(state)
            direction = initial_speed
            if 0 in initial_speed:
                # A disc can start slipping and stop again in this same
                # interval, for example as pressure builds up from zero.
                initial = rate(left, state, (*levels_at(left), *initial_speed))
                direction = tuple(w or departure(initial, terms, state, right - left)
                                  for w, (terms, _) in zip(initial_speed, coordinates))

            def sliding(t, y):
                return rate(t, y, (*levels_at(t), *direction))

            def crossed(y):
                # Ignore a stationary pair that never developed slip.
                return [j for j, (a, b) in enumerate(zip(direction, speeds(y)))
                        if a and (initial_speed[j] or b) and math.copysign(1, a) * b <= 32 * math.ulp(initial_speed[j])]

            trial = integrate(sliding, left, state, right)
            stops = crossed(trial)
            if not stops:
                state = trial
                break
            # Locate the first stop even when pressure and deceleration
            # change within a step. Trial steps never commit drive history.
            lo, hi = left, right
            for _ in range(40):
                mid = (lo + hi) / 2
                if mid == lo or mid == hi:
                    break
                candidate = integrate(sliding, left, state, mid)
                events = crossed(candidate)
                if events:
                    hi, stops = mid, events
                else:
                    lo = mid
            # Log the held state at a sample coinciding with the event.
            # Use the left side of the bracket so the next interval owns it.
            stop = math.nextafter(lo, left)
            if stop <= left:
                stop = hi
            state = integrate(sliding, left, state, stop)
            for j in stops:
                terms, offset = coordinates[j]
                (i, sign), *others = terms
                state[i] = -(offset + sum(s * state[k]
                             for k, s in others)) / sign
            left = stop
    return state
