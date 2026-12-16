"""Diode expressions and their vectorized evaluators for the SymPy solver."""

import numpy as np
from scipy.special import wrightomega
import sympy as sp

from .diode import _linear_inverse, limited_exp as _limited_exp


class _IdealDiodeGap(sp.Function):
    """The sum of forward current and reverse voltage, normalized to 1 A and 1 V."""


class _LimitedExp(sp.Function):
    """The two branches of the generated diode characteristic."""


class _InverseExp(sp.Function):
    """Solve weight*limited_exp(z, limit) + k*z = b. The default weight is 1."""


def _inverse_exp(b, k, limit):
    # Below the limit, z = b/k - W(exp(b/k)/k). Wright omega evaluates
    # W(exp(x)) without constructing an overflowing exponential.
    if k == 0:
        lower = np.log(b)
    else:
        x = b / k
        w = wrightomega(x - np.log(k))
        # Avoid subtracting two nearly equal large numbers for positive x.
        lower = np.where(x > 0, np.log(k) + np.log(np.where(x > 0, w, 1)), x - w)
    upper = _linear_inverse(b, k, limit, np.exp(-limit))
    return np.where(lower > limit, upper, lower)


def _diode_laws(expressions):
    """Recognize the generated Piecewise before numerical substitutions."""
    replacements = {}
    for expr in expressions:
        for switch in expr.atoms(sp.Piecewise):
            if len(switch.args) != 2:
                continue
            upper, lower = switch.args
            if not isinstance(upper.cond, (sp.StrictGreaterThan, sp.StrictLessThan)):
                continue
            z, limit = upper.cond.gts, upper.cond.lts
            if lower.expr == sp.exp(z) and upper.expr == sp.exp(limit) * (1 + z - limit):
                replacements[switch] = _LimitedExp(z, limit)
    return replacements
