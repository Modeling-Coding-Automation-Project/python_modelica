"""Retain pressure/flow balances that depend on nonlinear curves or valve openings."""

import sympy as sp
from sympy.solvers.solveset import NonlinearError

from ..i18n import tr
from .liquid import PORTS


_PRESSURES = {"p" + pin for ports in PORTS.values() for pin in ports}


def is_liquid_pressure(variable):
    """Match a pressure variable by its per-port signal name."""
    return variable.func.__name__.rsplit("_", 1)[-1] in _PRESSURES


class _LiquidBalance(sp.Function):
    """Solution of the instantaneous junction equations."""


class _LiquidAt(sp.Function):
    def _numpycode(self, printer):
        return f"{printer._print(self.args[0])}[{self.args[1]}]"


def isolate_liquid(rows, symbols):
    """Lift each pressure-dependent curve, keeping all other terms linear."""
    laws = {op for row in rows for op in row.atoms(sp.Function)
            if op.func.__name__ == "_LiquidFlow" and op.has(*symbols)}
    # Stamp the laminar conductance directly into the matrix. Solving for
    # pressure symbolically here would divide by a possibly zero opening.
    linear = {op: op.args[0] * op.args[3] for op in laws if op.args[2] == 6}
    curves = sorted(laws - linear.keys(), key=sp.default_sort_key)
    if len(rows) != len(symbols):
        raise ValueError(tr("server.liquidBalance"))
    replaced = {op: sp.Dummy(real=True) for op in curves}
    try:
        substitutions = linear | replaced
        matrix, load = sp.linear_eq_to_matrix([r.xreplace(substitutions) for r in rows],
                                              [*symbols, *replaced.values()])
        data = list(matrix.row_join(load))
        for op in curves:
            # Only the drop and pilot pressure may depend on the unknowns.
            inputs, offset = sp.linear_eq_to_matrix(op.args[:2], symbols)
            data.extend(inputs.row_join(-offset))
            data.extend(op.args[2:])
    except NonlinearError as exc:
        raise ValueError(tr("server.liquidBalance")) from exc
    roots = _LiquidBalance(len(symbols), len(curves), *data)
    return {symbol: _LiquidAt(roots, j) for j, symbol in enumerate(symbols)}
