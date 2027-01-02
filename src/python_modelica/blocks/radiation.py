"""Nonnegative absolute temperatures at algebraic radiation junctions."""

import numpy as np

from ..i18n import tr


def _solve(linear, fourth, load, solve, module):
    # Solve A T + B T^4 = load, with powers taken elementwise. Prescribed
    # temperatures and thermal masses have already been absorbed into load.
    if len(load) == 1:
        a, b, c = linear[0, 0], fourth[0, 0], load[0]
        if a < 0 or (a == 0 and b < 0):
            a, b, c = -a, -b, -c
        if b < 0 or c < 0 or a == b == 0:
            raise ValueError(tr("server.radiationConstraint"))
        if c == 0 or b == 0:
            return (0.0 if c == 0 else c / a,)
        # Both the purely conductive and purely radiative solutions bound
        # the root from above. Newton then converges monotonically.
        t = (c / b)**0.25
        if a:
            t = min(t, c / a)
        for _ in range(32):
            step = (t * (a + b * t**3) - c) / (a + 4 * b * t**3)
            t -= step
            if abs(step) <= 1e-13 * max(1, t):
                return (t,)
    else:
        # Several radiating nodes share the same nonlinear balance. A damped
        # Newton step keeps the iterates on the physical (nonnegative) branch.
        n = len(load)
        if module is not None:
            balance = getattr(module, f"residual_{n}_{n}")
            scaling = getattr(module, f"scale_{n}")
            jacobian = getattr(module, f"jacobian_{n}")

        def error(t):
            if module is not None:
                return balance(linear, t, fourth, t**4, load)
            return linear @ t + fourth @ (t**4) - load

        t = np.full(n, 293.15)
        for _ in range(80):
            residual = error(t)
            scale = (1 + abs(load) + abs(linear) @ t + abs(fourth) @ (t**4) if module is None else
                     scaling(abs(linear), t, abs(fourth), t**4, 1 + abs(load)))
            if np.all(abs(residual) <= 1e-12 * scale):
                return t
            try:
                matrix = linear + fourth * \
                    (4 * t**3) if module is None else jacobian(linear, fourth, 4 * t**3)
                step = solve(matrix, residual)
            except np.linalg.LinAlgError as exc:
                raise ValueError(tr("server.radiationConstraint")) from exc
            for _ in range(24):
                trial = t - step
                if np.all(trial >= 0):
                    err = error(trial)
                    if np.max(abs(err) / scale) < np.max(abs(residual) / scale):
                        t = trial
                        break
                step *= 0.5
            else:
                break
    raise ValueError(tr("server.radiationConstraint"))


def radiation_temperatures(count, *coefficients, solve=np.linalg.solve, products=None):
    """Evaluate one integrator stage or broadcast across saved samples."""
    module = products.module if products is not None else None

    def evaluate(row):
        data = np.asarray(row, dtype=float).reshape(count, 2 * count + 1)
        return _solve(data[:, :count], data[:, count:-1], data[:, -1], solve, module)

    if all(np.ndim(value) == 0 for value in coefficients):
        return evaluate(coefficients)
    rows = np.stack(np.broadcast_arrays(*coefficients), axis=-1)
    return np.asarray([evaluate(row) for row in rows]).T
