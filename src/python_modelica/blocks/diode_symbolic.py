"""Diode expressions and their vectorized evaluators for the SymPy solver."""

import numpy as np
from scipy.special import wrightomega
import sympy as sp

from .diode import _linear_inverse, limited_exp as _limited_exp


class _IdealDiodeGap(sp.Function):
    """The sum of forward current and reverse voltage, normalized to 1 A and 1 V."""


class _IdealDiodePair(sp.Function):
    """Gaps for two diodes clamping opposite excursions of a common voltage."""


def opposed_diodes(d1, d2, branches, free):
    """Find the complementary clamp terms regardless of SymPy's Min argument order."""
    # x1 = a*(d1-d2) + b1 and x2 = a*(d2-d1) + b2. Each other
    # argument is di-xi by construction. No other free variable may enter.
    for x1 in branches[d1]:
        a = x1.diff(d1)
        if a == 0 or x1.diff(d2) != -a:
            continue
        for x2 in branches[d2]:
            if x2.diff(d2) != a or x2.diff(d1) != -a:
                continue
            zero = {d1: sp.S.Zero, d2: sp.S.Zero}
            pair = _IdealDiodePair(a, x1.xreplace(zero), x2.xreplace(zero))
            if not pair.has(*free):
                return pair
    return None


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
        lower = np.where(x > 0, np.log(
            k) + np.log(np.where(x > 0, w, 1)), x - w)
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
