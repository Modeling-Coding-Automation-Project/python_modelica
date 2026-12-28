"""Resolve disc brake and friction clutch reactions after eliminating the shaft balances."""

import sympy as sp


class _BrakeSlip(sp.Function):
    """Relative velocity at the beginning of a continuous integration interval."""


class _ContactSpeed(sp.Function):
    """Relative velocity allowing for roundoff in a moving reference frame."""


class _BrakeTorque(sp.Function):
    """Static reaction or signed sliding torque of one friction element."""


class _BrakeRate(sp.Function):
    """Select the exact kinematic constraint when static friction holds."""


class _ClutchCapacity(sp.Function):
    """Static torque available in the direction of the required reaction."""


class _ClutchSpeed(sp.Function):
    """Synchronize shafts that are within the locking tolerance."""


def brake_laws(expressions):
    # Elimination can expand the arguments of a function. A distinct symbol
    # keeps the same torque in the balances, sensors and reconstructed loads.
    brakes = {op for expr in expressions for op in expr.atoms(sp.Function)
              if op.func.__name__ in ("_DiscBrake", "_FrictionClutch")}
    return {op: sp.Dummy(real=True) for op in sorted(brakes, key=sp.default_sort_key)}


def brake_reactions(brakes, bind, solved, time, ports, states):
    """Find the torque required for zero relative acceleration at each contact."""
    groups = {}
    for op, torque in brakes.items():
        speed, *params = (bind(arg).xreplace(solved) for arg in op.args)
        sign = -1 if speed.could_extract_minus_sign() else 1
        clutch = op.func.__name__ == "_FrictionClutch"
        groups.setdefault(sign * speed, []).append((torque, sign, clutch, params))

    reactions, locks, measured = {}, {}, {}
    for speed, contacts in groups.items():
        # d(w_p - w_n)/dt = a_free - mobility * sum(signed friction torques).
        # This also handles two inertias, where mobility is 1/J_p + 1/J_n.
        acceleration = speed.diff(time).xreplace(solved)
        first, orientation, *_ = contacts[0]
        mobility = -orientation * acceleration.diff(first)
        free = acceleration.xreplace({torque: sp.S.Zero for torque, *_ in contacts})
        # No independent 1D acceleration is available for prescribed speeds,
        # a direct 3D joint or mutually dependent slip constraints.
        if not mobility or free.has(*ports, *brakes.values()):
            for torque, sign, clutch, params in contacts:
                direction = sp.sign(speed) if clutch else sp.tanh(speed / params[2])
                reactions[torque] = sign * params[0] * direction
            continue
        demand = sp.factor_terms(free / mobility)
        if speed.is_Add and (len(speed.args) > 2 or any(abs(x.as_coeff_Mul()[0]) != 1 for x in speed.args)):
            # Moving mounts and fractional gear ratios can leave a few ulps
            # of slip. Report the same zero as the contact event detector.
            slip = _ContactSpeed(*speed.args)
            measured.update({speed: slip, -speed: -slip})
        pads, clutches = [], []
        for torque, sign, clutch, params in contacts:
            if clutch:
                kinetic, upper, lower, tolerance, one_way, initial_lock = params
                # Clutch limits apply to F -> B torque, opposite to p.tau.
                capacity = _ClutchCapacity(-sign * demand, kinetic, upper, lower, one_way)
                clutches.append((kinetic, tolerance, sign * one_way, initial_lock))
                pads.append((torque, sign, kinetic, 1, 1, capacity))
            else:
                limit, ratio, scale = params
                pads.append((torque, sign, limit, ratio, scale, limit * ratio))
        total = sum(pad[-1] for pad in pads)
        for torque, sign, limit, ratio, scale, capacity in pads:
            reactions[torque] = sign * _BrakeTorque(speed, speed, demand, limit, ratio, scale, capacity, total)
        if clutches:
            # A locking impulse changes both speeds. Use each shaft's response
            # to the same internal torque so that angular momentum is conserved.
            (i, sign), *others = _speed_terms(speed, states)
            locked = {}
            for j, _ in others:
                state = states[j]
                response = solved[state.diff(time)].diff(first) * orientation
                locked[state] = state + speed * sp.cancel(response / mobility)
            locked[states[i]] = -speed.xreplace({**locked, states[i]: sp.S.Zero}) / sign
            settings = [arg for clutch in clutches for arg in clutch]
            for state, target in locked.items():
                locks[state] = _ClutchSpeed(time, state, target, speed, demand, total, *settings)
    return reactions, locks, measured


def _speed_terms(speed, states):
    # A geared shaft can contribute a fractional multiple of a state.
    speed = speed.expand()
    return tuple((i, speed.coeff(state)) for i, state in enumerate(states) if speed.has(state))


def hold_directions(states, rates, reactions):
    """Freeze only the slip direction during a trial step, never pressure or load."""
    laws = {op: _BrakeTorque(_BrakeSlip(op.args[0]), *op.args[1:])
            for expr in rates for op in expr.atoms(_BrakeTorque)}
    rates = [expr.xreplace(laws) for expr in rates]
    # Even a roundoff residual in T_load/J - T_brake/J would count as slip
    # on the next tick. While held, enforce d(w_p - w_n)/dt = 0 directly.
    # A mesh may also contain a trial friction reaction to decide whether a
    # clutch is held. Enforce the acceleration of the final contacts only.
    constraints = {}
    for reaction in reactions.values():
        torque = reaction.as_coeff_Mul()[1]
        if torque in laws:
            args = laws[torque].args
            constraints[args[0]] = args
    for slip, (_, speed, demand, *_, total) in constraints.items():
        (i, sign), *others = _speed_terms(speed, states)
        held = -sum((s * rates[j] for j, s in others), sp.S.Zero) / sign
        rates[i] = _BrakeRate(slip, demand, total, held, rates[i])
    return rates


def brake_inputs(states, rates):
    """Describe relative speeds as signed sums of states and imposed speeds."""
    slips = sorted({op for expr in rates for op in expr.atoms(_BrakeSlip)}, key=sp.default_sort_key)
    coordinates = []
    for op in slips:
        speed, = op.args
        terms = tuple((i, float(a)) for i, a in _speed_terms(speed, states))
        offset = speed.expand().xreplace(dict.fromkeys(states, sp.S.Zero))
        prescribed = tuple((s.name, float(offset.coeff(s))) for s in sorted(offset.free_symbols, key=str))
        coordinates.append((terms, prescribed, float(offset.xreplace(dict.fromkeys(offset.free_symbols, sp.S.Zero)))))
    return slips, tuple(coordinates)
