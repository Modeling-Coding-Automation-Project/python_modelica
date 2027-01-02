"""Signed force and torque curves for springs and dampers in SI units."""

from bisect import bisect_left, bisect_right
import math

import numpy as np

from ..i18n import tr
from ..validation import check_number


VECTORS = ("coefficients", "negativeCoefficients", "inputTable", "effortTable")
OPTIONS = {"parameterization": (0, 1), "symmetry": (0, 1), "interpolation": (0, 1),
           "extrapolation": (0, 1, 2)}
# Positive and negative sides of the default polynomial, and the tabulated effort.
_DEFAULTS = {
    "NonlinearTranslationalSpring": ([100, 0, 10, 0, 1], [1000, -10, 100, 0, 0], [50, 200, 400, 1000]),
    "NonlinearTranslationalDamper": ([10, 0, 1, 0, .1], [100, -1, 10, 0, 0], [5, 20, 40, 100]),
    "NonlinearRotationalSpring": ([1, 0, .1, 0, .01], [10, -.1, 1, 0, 0], [.5, 2, 4, 10]),
    "NonlinearRotationalDamper": ([.0001, 0, 1e-5, 0, 1e-6], [.001, -1e-5, .0001, 0, 0],
                                  [5e-6, 2e-5, 4e-5, .0001]),
}
MODELS = frozenset(_DEFAULTS)


def parameters(kind):
    positive, negative, effort = _DEFAULTS[kind]
    rotational = "Rotational" in kind
    spring = kind.endswith("Spring")
    position, load = ("rad", "N·m") if rotational else ("m", "N")
    unit = (load if spring else load + "·s") + "/" + position
    yield "parameterization", "", 0, "parameterization"
    yield "symmetry", "", 0, "symmetry"
    yield "coefficients", unit, positive.copy(), "mechanicalTable"
    yield "negativeCoefficients", unit, negative.copy(), "mechanicalTable"
    yield "inputTable", position if spring else position + "/s", [-1, -.5, -.3, -.1, .1, .3, .5, 1], "mechanicalTable"
    yield "effortTable", load, [-y for y in reversed(effort)] + effort, "mechanicalTable"
    yield "interpolation", "", int(spring and not rotational), "interpolation"
    yield "extrapolation", "", 0, "extrapolation"
    if spring:
        yield "preload", position, 0


def validate(kind, name, params):
    minimum = 3 if params["interpolation"] else 2
    for key in VECTORS:
        values = params[key]
        vector = isinstance(values, (tuple, list))
        polynomial = key in ("coefficients", "negativeCoefficients")
        if polynomial:
            if not vector or len(values) != 5:
                raise ValueError(
                    tr("server.mechanicalCoefficients", name=name, field=key))
        elif not vector or len(values) < minimum:
            raise ValueError(tr("server.mechanicalTable",
                             name=name, minimum=minimum))
        label = tr("server.parameter", name=name, field=key)
        for value in values:
            check_number(value, label)
        if polynomial and kind.endswith("Spring"):
            if next((c for c in reversed(values) if c), 0) <= 0:
                raise ValueError(
                    tr("server.springCoefficients", name=name, field=key))
    x, y = params["inputTable"], params["effortTable"]
    if (len(x) != len(y) or any(a >= b for a, b in zip(x, x[1:]))
            or (0 in x and y[x.index(0)] != 0)):
        raise ValueError(tr("server.mechanicalTable",
                         name=name, minimum=minimum))


def _polynomial(value, coefficients):
    # Signed extension of a polynomial defined on the magnitude of the input.
    x = abs(value)
    c1, c2, c3, c4, c5 = coefficients
    return value * (c1 + x * (c2 + x * (c3 + x * (c4 + x * c5))))


def _curve(name, params):
    if not params["parameterization"]:
        positive = params["coefficients"]
        if not params["symmetry"]:
            return lambda x: _polynomial(x, positive)
        negative = params["negativeCoefficients"]

        def two_sided(x):
            if isinstance(x, np.ndarray):
                return np.where(x < 0, _polynomial(x, negative), _polynomial(x, positive))
            return _polynomial(x, negative if x < 0 else positive)

        return two_sided

    # Insert the unloaded point on a private copy, never in the project data.
    x, y = list(params["inputTable"]), list(params["effortTable"])
    origin = bisect_left(x, 0)
    if origin == len(x) or x[origin] != 0:
        x.insert(origin, 0.)
        y.insert(origin, 0.)
    return table_curve(name, x, y, params["interpolation"], params["extrapolation"])


def table_curve(name, x, y, smooth, outside):
    """Prepare a scalar or vector 1-D curve on an already validated axis."""
    if smooth:
        from scipy.interpolate import PchipInterpolator

        # Precompute cubic coefficients and end tangents once per curve.
        cubic = PchipInterpolator(x, y)
        coefficients = cubic.c.T.tolist()
        slopes = cubic([x[0], x[-1]], nu=1).tolist()
    else:
        coefficients = [(0., 0., (v - u) / (b - a), u)
                        for a, b, u, v in zip(x, x[1:], y, y[1:])]
        slopes = (coefficients[0][2], coefficients[-1][2])

    def lookup(value):
        if not math.isfinite(value):
            raise FloatingPointError(tr("server.nonfiniteResult"))
        if value < x[0] or value > x[-1]:
            if outside == 2:
                raise ValueError(tr("server.mechanicalRange",
                                 name=name, value=value, low=x[0], high=x[-1]))
            i = 0 if value < x[0] else -1
            return y[i] if outside == 1 else y[i] + slopes[i] * (value - x[i])
        if value == x[-1]:
            return y[-1]
        i = bisect_right(x, value) - 1
        a, b, c, d = coefficients[i]
        offset = value - x[i]
        return d + offset * (c + offset * (b + offset * a))

    vector_lookup = np.vectorize(lookup, otypes=[float])
    return lambda value: vector_lookup(value) if isinstance(value, np.ndarray) else lookup(value)


def make_lookup(configurations):
    """Bind one curve per block for the generated and interactive solvers."""
    curves = [_curve(name, params) for name, params in configurations]

    def evaluate(index, value):
        return curves[index](value)

    return evaluate
