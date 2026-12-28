"""Resolve bidirectional tooth friction against the shaft network at each stage."""

import math

import numpy as np
import sympy as sp

from ..i18n import tr
from . import gears
from .brake_symbolic import _BrakeRate, _BrakeTorque


class _MeshBalance(sp.Function):
    """Joint solution of the loss reactions for a set of interacting gears."""


def mesh_laws(expressions):
    operations = {op for expr in expressions for op in expr.atoms(sp.Function)
                  if op.func.__name__ == "_MeshLoss"}
    return {op: sp.Dummy(real=True) for op in sorted(operations, key=sp.default_sort_key)}


def _contact_loads(contacts, columns):
    """Linear response of sticking clutches to the unknown mesh losses.

    A sliding contact exerts its kinetic torque. A held contact instead
    carries the full demand, which is affine in the mesh loss torques.
    """
    zero = dict.fromkeys(columns, sp.S.Zero)
    loads = {}
    for key, expr in contacts.items():
        replacements = {}
        for op in expr.atoms(_BrakeTorque):
            _, speed, demand, *_, capacity, total = op.args
            if capacity == total and demand.has(*columns):
                base = demand.xreplace(zero)
                held = _BrakeRate(speed, base, total.xreplace(zero), 1, 0)
                replacements[op] = op.xreplace(zero) + held * (demand - base)
            else:
                replacements[op] = op.xreplace(zero)
        loads[key] = expr.xreplace(replacements)
    return loads


def reactions(meshes, bind, solved, at, contacts):
    """Condense the linear shaft equations to the much smaller mesh system.

    With the loss torques d left free, the mean referred torque and relative
    speed of every mesh satisfy T = T0 + A*d and w = w0 + B*d. Usually B=0,
    but a damper with no adjacent inertia has an algebraic speed.
    """
    columns = list(meshes.values())
    inputs = []
    loads = _contact_loads(contacts, columns)
    for op in meshes:
        gear, path, torque, speed, efficiency = op.args
        inputs.extend((gear, path, bind(efficiency)))
        for variable in (torque, speed):
            expr = bind(variable).xreplace(solved).xreplace(loads)
            matrix, rhs = sp.linear_eq_to_matrix([expr], columns)
            inputs.extend((-rhs[0], *matrix))
    balance = _MeshBalance(len(columns), *inputs)
    return {d: at(balance, i) for i, d in enumerate(columns)}


def _worm_efficiency(params):
    c = math.cos(params["pressureAngle"])
    t = math.tan(params["leadAngle"])
    f = params["friction"]
    return max(0., (c - f*t) / (c + f/t)), max(0., (c - f/t) / (c + f*t))


def make_functions(configurations):
    """Build the two numerical functions used by both forms of the solver."""
    tables, indices, settings = [], {}, []
    for i, (name, kind, params) in enumerate(configurations):
        if "speedTable" in params or "torqueTable" in params:
            indices[i] = len(tables)
            tables.append((name, params))
        worm = kind == "WormGear" and not params["frictionModel"]
        forward, back = _worm_efficiency(params) if worm else (None, params.get("backEfficiency"))
        settings.append((params, forward, back))
    lookup = gears.make_lookup(tables)

    def table(index, value):
        return lookup(indices[index], value)

    def coefficient(index, command, torque, speed, drag):
        params, forward, back = settings[index]
        power = torque * speed
        if params.get("losses") == 2:
            efficiency = table(index, torque + drag)
            blend = math.copysign(1., torque) * math.tanh(4 * speed / params["velocityThreshold"])
        else:
            efficiency = back if power < 0 and back is not None else forward
            if efficiency is None:
                efficiency = min(1., max(params.get("minEfficiency", 0.), command))
            blend = math.tanh(4 * power / params["powerThreshold"])
        return blend * (1 - efficiency) / (1 + efficiency)

    def balance(count, *inputs):
        # For one mesh the solution at constant efficiency is just a division.
        # Iterate only to account for the low-power transition or a load curve.
        if count == 1:
            index, _, command, t, a, w, b = inputs
            d = 0.
            for _ in range(16):
                k = coefficient(index, command, t + a*d, w + b*d, d)
                if abs(1 - k*a) < 1e-13:
                    break
                updated = k * t / (1 - k*a)
                if math.isclose(updated, d, rel_tol=1e-12, abs_tol=1e-13):
                    return (updated,)
                d = updated

            # Highly sloped extrapolation may have a turning point. Bracket
            # the loss torque on its dissipative side of zero in that case.
            from scipy.optimize import brentq

            def error(x):
                load = t + a*x
                return x - coefficient(index, command, load, w + b*x, x) * load

            bound = math.copysign(abs(t), w)
            for _ in range(24):
                if error(bound) * bound >= 0:
                    return (brentq(error, min(0., bound), max(0., bound)),)
                bound *= 2
            raise ValueError(tr("server.gearBalance"))

        # For cascades the reactions change the torques at neighbouring
        # meshes. Solve simultaneously, including the two paths of a Ravigneaux.
        rows = np.asarray(inputs, dtype=float).reshape(count, 5 + 2*count)
        t0, a = rows[:, 3], rows[:, 4:4+count]
        w0, b = rows[:, 4+count], rows[:, 5+count:]

        def factors(d):
            torque, speed = t0 + a @ d, w0 + b @ d
            return np.array([coefficient(int(row[0]), row[2], torque[i], speed[i], d[i])
                             for i, row in enumerate(rows)])

        d = np.zeros(count)
        for _ in range(16):
            k = factors(d)
            try:
                updated = np.linalg.solve(np.eye(count) - k[:, None] * a, k * t0)
            except np.linalg.LinAlgError:
                break
            if np.allclose(updated, d, rtol=1e-12, atol=1e-13):
                return updated
            d = updated

        # A steep table can make fixed-point iteration oscillate.
        from scipy.optimize import root

        def residual(x):
            return x - factors(x) * (t0 + a @ x)

        result = root(residual, d)
        if not np.all(np.abs(result.fun) <= 1e-9 * (1 + np.abs(result.x))):
            raise ValueError(tr("server.gearBalance"))
        return result.x

    return table, balance
