"""Isothermal metering curves and zero-volume hydraulic junctions."""

from functools import partial
import math

import numpy as np

from ..i18n import tr


def _pipe_flow(dp, linear, quadratic, roughness):
    """Invert Darcy-Weisbach, interpolating between laminar and turbulent flow."""
    laminar = dp / linear
    reynolds = 64 * quadratic * abs(laminar) / linear
    if reynolds <= 2000:
        return laminar
    # Interpolate the pressure drop between Re = 2000 and Re = 4000.
    # This makes the transition monotone even on flow reversal.
    critical = 2000 * linear / (64 * quadratic)
    relative = (roughness / 3.7)**1.11
    low = linear * critical
    high = quadratic * \
        (2 * critical / (1.8 * math.log10(relative + 6.9 / 4000)))**2
    if abs(dp) <= high:
        return math.copysign(critical * (1 + (abs(dp) - low) / (high - low)), dp)
    # Invert the turbulent Haaland relation by fixed-point iteration.
    scale = math.sqrt(abs(dp) / quadratic)
    flow = 2 * critical
    for _ in range(20):
        re = 64 * quadratic * flow / linear
        new = -1.8 * math.log10(relative + 6.9 / re) * scale
        if abs(new - flow) <= 1e-10 * flow:
            break
        flow = new
    return math.copysign(new, dp)


def liquid_flow(dp, pilot, curve, a, b, c, *, fluid=None):
    """Continuous signed orifice law. The tangent near zero is finite."""
    # Generated simulators evaluate scalars at each integration stage.
    # Direct SymPy observations may instead cover the entire time series.
    vector = isinstance(dp, np.ndarray) or isinstance(pilot, np.ndarray)
    lower, upper, sqrt = (np.minimum, np.maximum,
                          np.sqrt) if vector else (min, max, math.sqrt)
    if curve in (2, 3, 7):
        # These curves use the mean pressure as their second argument.
        # Re-evaluate the fluid inside each junction iteration.
        if not vector and (b if curve == 3 and dp < 0 else a) == 0:
            return 0.  # Closed path, even at extreme trial pressures.
        rho = fluid.density(pilot)
        if curve == 3:  # Orifice or area change
            opening = np.where(
                dp >= 0, a, b) if vector else a if dp >= 0 else b
            return opening * dp / sqrt(rho * upper(abs(dp), 1000.))
        mu = rho * fluid.kinematic_viscosity
        if curve == 7:  # Laminar restriction
            return a * dp / mu
        if vector:
            return np.vectorize(_pipe_flow, otypes=[float])(dp, a * mu, b * rho, c)
        return _pipe_flow(dp, a * mu, b * rho, c)
    if curve == 5:  # Load-sensing pump destrokes at the specified margin.
        return lower(1., upper(0., 1 - dp / a))
    if curve == 6:  # Laminar conductance, including a closed path.
        return a * dp
    root = dp / sqrt(upper(abs(dp), 1000.))
    if curve == 1:  # Pilot band, including a spring valve driven by its own drop.
        return root * lower(1., upper(0., (pilot - a) / (b - a)))
    if curve == 4:
        return upper(0., root)
    return root


def _balance(n, count, data, flow_law, solve, module):
    """Solve A*x + B*f(C*x+d) = rhs, using Pa and m³/s at the external ports."""
    split = n * (n + count + 1)
    rows = data[:split].reshape(n, n + count + 1)
    if count == 0:
        # Evaluate the conductance matrix after all simultaneous writes.
        # An isolated node is harmless only if its net imposed flow is zero.
        if n == 1:
            conductance, flow = rows[0]
            if conductance:
                return (flow / conductance,)
            if flow == 0:
                return (0.,)
            raise ValueError(tr("server.liquidBalance"))
        matrix, rhs = rows[:, :-1], rows[:, -1]
        try:
            return solve(matrix, rhs)
        except np.linalg.LinAlgError:
            pressure = np.linalg.lstsq(matrix, rhs, rcond=None)[0]
            error = (matrix @ pressure - rhs if module is None else
                     getattr(module, f"error_{n}")(matrix, pressure, rhs))
            if np.max(abs(error)) > 1e-12:
                raise ValueError(tr("server.liquidBalance")) from None
            return pressure
    args = data[split:].reshape(count, 2 * (n + 1) + 4)
    pressure = args[:, :2 * (n + 1)].reshape(2 * count, n + 1)
    if module is not None:
        drop = getattr(module, f"drops_{n}_{count}")
        balance = getattr(module, f"residual_{n}_{count}")

    def residual(x):
        drops = (pressure[:, :-1] @ x + pressure[:, -1] if module is None else
                 drop(pressure[:, :-1], x, pressure[:, -1]))
        flows = [flow_law(dp, sense, *params) for (dp, sense),
                 params in zip(drops.reshape(count, 2), args[:, -4:])]
        if module is not None:
            return balance(rows[:, :n], x, rows[:, n:-1], flows, rows[:, -1])
        return rows[:, :n] @ x + rows[:, n:-1] @ flows - rows[:, -1]

    # For one junction use a bracket: a closed valve can have zero slope
    # all the way from zero pressure to its cracking pressure.
    from scipy.optimize import brentq, root
    if n == 1:
        def f(x):
            return residual([x])[0]

        value = f(0.)
        if value == 0:
            return (0.,)
        limit = math.copysign(1e6, -value)
        for _ in range(12):
            if f(limit) * value <= 0:
                return (brentq(f, 0., limit),)
            limit *= 4
    for start in (0., 1e6, 1e7):
        solution = root(lambda x: residual(x * 1e6), np.full(n, start / 1e6))
        if np.max(abs(solution.fun)) < 1e-12:
            return solution.x * 1e6
    raise ValueError(tr("server.liquidBalance"))


def liquid_balance(n, count, *coefficients, flow_law=liquid_flow, solve=np.linalg.solve, products=None):
    """Support both the stage-wise simulator and vectorized SymPy observations."""
    module = products.module if products is not None else None
    if all(np.ndim(x) == 0 for x in coefficients):
        return _balance(n, count, np.asarray(coefficients, dtype=float), flow_law, solve, module)
    rows = np.stack(np.broadcast_arrays(*coefficients), axis=-1)
    return np.asarray([_balance(n, count, row, flow_law, solve, module) for row in rows]).T


def liquid_functions(config):
    """Bind both direct branches and algebraic pressure solves to one project."""
    from .isothermal_liquid_properties import get_fluid

    fluid = get_fluid(config)
    flow = partial(liquid_flow, fluid=fluid)
    return fluid, flow, partial(liquid_balance, flow_law=flow)
