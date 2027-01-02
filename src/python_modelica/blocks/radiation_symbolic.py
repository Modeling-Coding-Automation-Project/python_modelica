"""Reduce nonlinear heat balances to their radiating node temperatures."""

import sympy as sp
from sympy.solvers.solveset import NonlinearError

from ..i18n import tr


class _RadiationTemperatures(sp.Function):
    """Positive roots of A T + B T^4 = load."""


class _TemperatureAt(sp.Function):
    """Index a shared nonlinear solve after common subexpression elimination."""

    def _numpycode(self, printer):
        return f"{printer._print(self.args[0])}[{self.args[1]}]"


def isolate_radiation(rows, symbols):
    """Temporarily lift unknown fourth powers to independent linear variables."""
    powers = {x**4: sp.Dummy(real=True)
              for x in symbols if any(row.has(x**4) for row in rows)}
    if not powers:
        raise NonlinearError
    temperatures = [power.base for power in powers]
    lifted = [*temperatures, *powers.values()]
    others = [x for x in symbols if x not in temperatures]
    order = others + lifted
    solutions = sp.linsolve([r.xreplace(powers) for r in rows], order)
    if not solutions:
        raise ValueError(tr("server.inconsistentEquations"))
    solution = dict(zip(order, next(iter(solutions))))
    if any(solution[x] == x for x in others):
        raise ValueError(tr("server.undeterminedVariables"))
    constraints = [x - solution[x] for x in lifted if solution[x] != x]
    if len(constraints) != len(temperatures):
        raise ValueError(tr("server.radiationConstraint"))
    matrix, load = sp.linear_eq_to_matrix(constraints, lifted)
    roots = _RadiationTemperatures(len(temperatures), *matrix.row_join(load))
    resolved = {x: _TemperatureAt(roots, j)
                for j, x in enumerate(temperatures)}
    resolved.update({dummy: power.xreplace(resolved)
                    for power, dummy in powers.items()})
    return {x: solution[x].xreplace(resolved) for x in others} | {
        x: resolved[x] for x in temperatures
    }
