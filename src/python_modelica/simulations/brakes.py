"""Static and sliding disc friction, with zero-slip events on the physical grid."""

import math

from .pulse import pulse_intervals


def _holds(demand, total):
    # The pressure solve can put a load exactly at the limit a few ulps
    # above it. Keep a released brake completely free of holding torque.
    return abs(demand) <= total or (total > 0 and abs(demand) - total <= 32 * math.ulp(total))


def brake_rate(direction, demand, total, held, sliding):
    return held if direction == 0 and _holds(demand, total) else sliding


def brake_torque(direction, speed, demand, limit, ratio, scale, total):
    """Return torque entering a caliper, sharing static load between parallel pads."""
    if direction == 0:
        if _holds(demand, total):
            capacity = limit * ratio
            return demand if capacity == total else demand * (capacity / total)
        direction = demand
    # Stribeck transition from breakaway to sliding friction.
    magnitude = limit * (1 + (ratio - 1) * math.exp(-(speed / scale)**2))
    return math.copysign(magnitude, direction)


def advance_braked(integrate, rate, start, state, end, pulses, simulator, indices):
    """Split the interval where relative speed reaches zero, then solve at rest.

    The same direction is used at all trial stages up to the stop. This keeps
    an RK stage from reversing the torque before the disc actually stops.
    """
    coordinates = []
    for terms, prescribed, offset in simulator.brake_coordinates:
        if indices is not None:
            terms = [(indices.index(i), sign) for i, sign in terms if i in indices]
        offset += sum(sign * getattr(simulator, name) for name, sign in prescribed)
        coordinates.append((terms, offset))

    def relative(y, terms):
        return sum(sign * y[i] for i, sign in terms)

    def speeds(y):
        return tuple(offset + relative(y, terms) if terms else 0. for terms, offset in coordinates)

    for left, right, levels_at in pulse_intervals(start, end, pulses):
        while left < right:
            initial_speed = speeds(state)
            direction = initial_speed
            if 0 in initial_speed:
                # A disc can start slipping and stop again in this same
                # interval, for example as pressure builds up from zero.
                initial = rate(left, state, (*levels_at(left), *initial_speed))
                direction = tuple(w or relative(initial, terms)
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
                state[i] = -sign * (offset + relative(state, others))
            left = stop
    return state
