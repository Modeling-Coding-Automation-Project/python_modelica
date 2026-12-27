"""Resolve disc brake reactions after eliminating the shaft balances."""

import sympy as sp


class _BrakeSlip(sp.Function):
    """Relative velocity at the beginning of a continuous integration interval."""


class _BrakeTorque(sp.Function):
    """Static reaction or signed sliding torque of one caliper."""


class _BrakeRate(sp.Function):
    """Select the exact kinematic constraint when static friction holds."""


def brake_laws(expressions):
    # Elimination can expand the arguments of a function. A distinct symbol
    # keeps the same torque in the balances, sensors and reconstructed loads.
    brakes = {op for expr in expressions for op in expr.atoms(sp.Function)
              if op.func.__name__ == "_DiscBrake"}
    return {op: sp.Dummy(real=True) for op in sorted(brakes, key=sp.default_sort_key)}


def brake_reactions(brakes, bind, solved, time, ports):
    """Find the torque required for zero relative acceleration at each brake."""
    groups = {}
    for op, torque in brakes.items():
        speed, limit, ratio, scale = (bind(arg).xreplace(solved) for arg in op.args)
        sign = -1 if speed.could_extract_minus_sign() else 1
        groups.setdefault(sign * speed, []).append((torque, sign, limit, ratio, scale))

    reactions = {}
    for speed, pads in groups.items():
        # d(w_p - w_n)/dt = a_free - mobility * sum(signed brake torques).
        # This also handles two inertias, where mobility is 1/J_p + 1/J_n.
        acceleration = speed.diff(time).xreplace(solved)
        first, orientation, *_ = pads[0]
        mobility = -orientation * acceleration.diff(first)
        free = acceleration.xreplace({torque: sp.S.Zero for torque, *_ in pads})
        # Retain the smooth law for prescribed motion or if the reaction
        # depends on a 3D joint or another independent slip constraint.
        if not mobility or free.has(*ports, *brakes.values()):
            for torque, sign, limit, _, scale in pads:
                reactions[torque] = sign * limit * sp.tanh(speed / scale)
            continue
        demand = sp.factor_terms(free / mobility)
        total = sum(limit * ratio for _, _, limit, ratio, _ in pads)
        for torque, sign, limit, ratio, scale in pads:
            reactions[torque] = sign * _BrakeTorque(speed, speed, demand, limit, ratio, scale, total)
    return reactions


def _speed_terms(speed, states):
    return tuple((i, int(speed.coeff(state))) for i, state in enumerate(states) if speed.has(state))


def hold_directions(states, rates):
    """Freeze only the slip direction during a trial step, never pressure or load."""
    laws = {op: _BrakeTorque(_BrakeSlip(op.args[0]), *op.args[1:])
            for expr in rates for op in expr.atoms(_BrakeTorque)}
    rates = [expr.xreplace(laws) for expr in rates]
    # Even a roundoff residual in T_load/J - T_brake/J would count as slip
    # on the next tick. While held, enforce d(w_p - w_n)/dt = 0 directly.
    constraints = {op.args[0]: op.args for op in laws.values()}
    for slip, (_, speed, demand, *_, total) in constraints.items():
        (i, sign), *others = _speed_terms(speed, states)
        held = -sign * sum(s * rates[j] for j, s in others)
        rates[i] = _BrakeRate(slip, demand, total, held, rates[i])
    return rates


def brake_inputs(states, rates):
    """Describe relative speeds as signed sums of states and imposed speeds."""
    slips = sorted({op for expr in rates for op in expr.atoms(_BrakeSlip)}, key=sp.default_sort_key)
    coordinates = []
    for op in slips:
        speed, = op.args
        terms = _speed_terms(speed, states)
        offset = speed.xreplace(dict.fromkeys(states, sp.S.Zero))
        prescribed = tuple((s.name, int(offset.coeff(s))) for s in sorted(offset.free_symbols, key=str))
        coordinates.append((terms, prescribed, float(offset.xreplace(dict.fromkeys(offset.free_symbols, sp.S.Zero)))))
    return slips, tuple(coordinates)
