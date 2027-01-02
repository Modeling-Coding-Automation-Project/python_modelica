"""Resolve disc brake and friction clutch reactions after eliminating the shaft balances."""

import sympy as sp


class _BrakeSlip(sp.Function):
    """Relative velocity at the beginning of a continuous integration interval."""


class _ContactSpeed(sp.Function):
    """Relative velocity allowing for roundoff in a moving reference frame."""


class _BrakeTorque(sp.Function):
    """Static reaction or signed sliding torque of one friction element."""


class _LoadTorque(sp.Function):
    """Load-dependent friction when the slip speed is imposed."""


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
              if op.func.__name__ in ("_DiscBrake", "_FrictionClutch", "_ThreadFriction")}
    return {op: sp.Dummy(real=True) for op in sorted(brakes, key=sp.default_sort_key)}


def contact_loads(contacts, columns):
    """Linear response of sticking clutches to the additional loads.

    A sliding contact exerts its kinetic torque. A held contact instead
    carries the full demand, which is affine in the other torques.
    """
    zero = dict.fromkeys(columns, sp.S.Zero)
    loads = {}
    for key, expr in contacts.items():
        replacements = {}
        for op in expr.atoms(_BrakeTorque):
            _, speed, demand, *_, capacity, total = op.args[:8]
            if capacity == total and demand.has(*columns):
                # A secondary holding contact can itself depend on the
                # applied load. Freeze that trial contact during this solve.
                demand = demand.xreplace(
                    {t: t.xreplace(zero) for t in demand.atoms(_BrakeTorque)})
                base = demand.xreplace(zero)
                held = _BrakeRate(speed, base, total.xreplace(zero), 1, 0)
                replacements[op] = op.xreplace(zero) + held * (demand - base)
            else:
                replacements[op] = op.xreplace(zero)
        loads[key] = expr.xreplace(replacements)
    return loads


def _compression(force):
    return sp.Piecewise((force, force > 0), (0, True))


def brake_reactions(brakes, bind, solved, time, ports, states):
    """Find the torque required for zero relative acceleration at each contact."""
    threads = {op: d for op, d in brakes.items() if op.func.__name__ ==
               "_ThreadFriction"}
    if threads and len(threads) < len(brakes):
        # The normal load of a self-locking screw includes reactions from
        # the clutch on its shaft. First retain the thread friction as an
        # unknown, then use the mobility of the engaged (or free) assembly.
        others = {op: d for op, d in brakes.items() if op not in threads}
        reactions, locks, measured = brake_reactions(
            others, bind, solved, time, ports, states)
        loads = contact_loads(reactions, list(threads.values()))
        assembly = {var: expr.xreplace(loads) for var, expr in solved.items()}
        friction, _, stopped = brake_reactions(
            threads, bind, assembly, time, ports, states)
        reactions = {var: expr.xreplace(friction)
                     for var, expr in reactions.items()}
        locks = {var: expr.xreplace(friction) for var, expr in locks.items()}
        return friction | reactions, locks, measured | stopped

    groups = {}
    for op, torque in brakes.items():
        speed, *params = (bind(arg).xreplace(solved) for arg in op.args)
        sign = -1 if speed.could_extract_minus_sign() else 1
        groups.setdefault(sign * speed, []).append((torque,
                                                    sign, op.func.__name__, params))

    reactions, locks, measured = {}, {}, {}
    for speed, contacts in groups.items():
        # d(w_p - w_n)/dt = a_free - mobility * sum(signed friction torques).
        # This also handles two inertias, where mobility is 1/J_p + 1/J_n.
        acceleration = speed.diff(time).xreplace(solved)
        first, orientation, *_ = contacts[0]
        mobility = -orientation * acceleration.diff(first)
        free = acceleration.xreplace(
            {torque: sp.S.Zero for torque, *_ in contacts})
        # No independent 1D acceleration is available for prescribed speeds,
        # a direct 3D joint or mutually dependent slip constraints.
        if not mobility or free.has(*ports, *brakes.values()):
            for torque, sign, kind, params in contacts:
                if kind == "_ThreadFriction":
                    load, forward, back = params
                    base = load.xreplace({torque: sp.S.Zero})
                    reactions[torque] = _LoadTorque(
                        sign * speed, base, load.diff(torque), forward, back)
                    continue
                if kind == "_FrictionClutch":
                    kinetic, _, _, _, _, _, *pressure = params
                    if pressure:
                        load, = pressure
                        base = _compression(load.xreplace({torque: sp.S.Zero}))
                        reactions[torque] = _LoadTorque(
                            sign * speed, base, load.diff(torque), kinetic)
                    else:
                        reactions[torque] = sign * kinetic * sp.sign(speed)
                    continue
                reactions[torque] = sign * params[0] * \
                    sp.tanh(speed / params[2])
            continue
        demand = sp.factor_terms(free / mobility)
        if speed.is_Add and (len(speed.args) > 2 or any(abs(x.as_coeff_Mul()[0]) != 1 for x in speed.args)):
            # Moving mounts and fractional gear ratios can leave a few ulps
            # of slip. Report the same zero as the contact event detector.
            slip = _ContactSpeed(*speed.args)
            measured.update({speed: slip, -speed: -slip})
        pads, clutches = [], []
        for torque, sign, kind, params in contacts:
            if kind == "_ThreadFriction":
                # Referred load T = T0 + a*D includes the nut inertia.
                # At rest D is the demand. While sliding D = k*T, so
                # D = k*T0/(1-k*a). Resolve the latter in the RK direction.
                load, forward, back = params
                base = load.xreplace({torque: sp.S.Zero})
                response = load.diff(torque)
                held = base + response * sign * demand
                # At rest the inertial portion of the nut force cancels.
                # Cancel before substituting any coupled mesh balances.
                held = sp.cancel(held)
                capacity = ((forward - back) * sp.Abs(held)
                            + (forward + back) * sign * sp.sign(demand) * held) / 2
                pads.append((torque, sign, base, 1, 1, capacity,
                            (sign, response, forward, back)))
            elif kind == "_FrictionClutch":
                kinetic, upper, lower, tolerance, one_way, initial_lock, *pressure = params
                limit, feedback = kinetic, ()
                if pressure:
                    # The gear reaction can include the clutch torque T.
                    # Test sticking at N(T_required), then solve sliding
                    # with N(T) = max(0, base + response*T).
                    load, = pressure
                    if load.has(torque):
                        feedback = (sign, load.diff(torque), kinetic)
                        limit = _compression(
                            load.xreplace({torque: sp.S.Zero}))
                    else:
                        limit = kinetic * _compression(load)
                    held = _compression(load.xreplace({torque: sign * demand}))
                    kinetic, upper, lower = kinetic * held, upper * held, lower * held
                # Clutch limits apply to F -> B torque, opposite to p.tau.
                required = 0 if upper == -lower and not one_way else -sign * demand
                capacity = _ClutchCapacity(
                    required, kinetic, upper, lower, one_way)
                clutches.append(
                    (kinetic, tolerance, sign * one_way, initial_lock))
                pads.append((torque, sign, limit, 1, 1, capacity, feedback))
            else:
                limit, ratio, scale = params
                pads.append((torque, sign, limit, ratio,
                            scale, limit * ratio, ()))
        total = sum(pad[5] for pad in pads)
        for torque, sign, limit, ratio, scale, capacity, feedback in pads:
            reactions[torque] = sign * _BrakeTorque(
                speed, speed, demand, limit, ratio, scale, capacity, total, *feedback)
        if clutches:
            # A locking impulse changes both speeds. Use each shaft's response
            # to the same internal torque so that angular momentum is conserved.
            (i, sign), *others = _speed_terms(speed, states)
            locked = {}
            for j, _ in others:
                state = states[j]
                response = solved[state.diff(time)].diff(first) * orientation
                locked[state] = state + speed * sp.cancel(response / mobility)
            locked[states[i]] = - \
                speed.xreplace({**locked, states[i]: sp.S.Zero}) / sign
            settings = [arg for clutch in clutches for arg in clutch]
            for state, target in locked.items():
                locks[state] = _ClutchSpeed(
                    time, state, target, speed, demand, total, *settings)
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
            constraints[args[0]] = args[:8]
    for slip, (_, speed, demand, *_, total) in constraints.items():
        (i, sign), *others = _speed_terms(speed, states)
        held = -sum((s * rates[j] for j, s in others), sp.S.Zero) / sign
        rates[i] = _BrakeRate(slip, demand, total, held, rates[i])
    return rates


def brake_inputs(states, rates):
    """Describe relative speeds as signed sums of states and imposed speeds."""
    slips = sorted({op for expr in rates for op in expr.atoms(
        _BrakeSlip)}, key=sp.default_sort_key)
    coordinates = []
    for op in slips:
        speed, = op.args
        terms = tuple((i, float(a)) for i, a in _speed_terms(speed, states))
        offset = speed.expand().xreplace(dict.fromkeys(states, sp.S.Zero))
        prescribed = tuple((s.name, float(offset.coeff(s)))
                           for s in sorted(offset.free_symbols, key=str))
        coordinates.append((terms, prescribed, float(
            offset.xreplace(dict.fromkeys(offset.free_symbols, sp.S.Zero)))))
    return slips, tuple(coordinates)
