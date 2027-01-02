"""Emit the scalar part of a fixed-size RK4 stage at model generation time."""

from dataclasses import dataclass
import re

from sympy.printing.cxx import CXX17CodePrinter
from sympy.printing.codeprinter import PrintMethodNotImplementedError


@dataclass(frozen=True)
class Step:
    size: int
    inputs: tuple[str, ...]
    code: str
    setup: tuple[tuple[str, str], ...] = ()


class _StagePrinter(CXX17CodePrinter):
    def __init__(self, names):
        super().__init__({"math_macros": {}, "inline": True, "precision": 17})
        self.names = names

    def _print_Symbol(self, expr):
        # Component and project names must never become C++ identifiers.
        return self.names[expr.name]

    def _print_Integer(self, expr):
        return f"{expr}.0"

    def _print__GapAt(self, expr):
        if str(expr.args[0]) != "network" or not expr.args[1].is_Integer:
            raise PrintMethodNotImplementedError()
        return f"network.get<{int(expr.args[1])}, 0>()"

    def _print_Mod(self, expr):
        return f"pm::mod({self._print(expr.args[0])}, {self._print(expr.args[1])})"

    def _print__StepCoefficient(self, expr):
        # Preserve lazy evaluation of conditional inverses (e.g. zero lag).
        return self._print(expr.args[0])


def _printer(group, rows, terms):
    local = {index: i for i, index in enumerate(group or range(rows))}
    symbols = {s.name for term in terms for s in term.free_symbols}
    inputs = []
    names = {"t": "t"}
    for name in sorted(symbols):
        if match := re.fullmatch(r"y\[(\d+)\]", name):
            index = int(match[1])
            if index in local:
                names[name] = f"z.get<{local[index]}, 0>()"
                continue
            # A different domain's state is held over this group's interval.
            value = f"full[{index}]"
        elif name.startswith(("self.", "levels[")):
            value = name
        else:
            continue
        names[name] = f"p[{len(inputs)}]"
        inputs.append(value)

    return _StagePrinter(names), tuple(inputs)


def _assign(lines, printer, temps):
    for key, expr in temps:
        lines.append(f"const double {key} = {printer.doprint(expr)};")
        printer.names[key.name] = key.name


def stage_code(mask, states, temps, entries, group):
    """Use the exact CSE and column order of the single-stage matrix operation."""
    rows, cols = len(mask), len(states)
    printer, inputs = _printer(
        group, rows, [*states, *entries, *(expr for _, expr in temps)])
    code = printer.doprint
    lines = []
    try:
        _assign(lines, printer, temps)
        lines.extend(
            ["Matrix a;", f"pm::Dense<{cols}, 1> x;", f"pm::Dense<{rows}, 1> b;"])
        for i, row in enumerate(mask):
            for j, present in enumerate(row):
                if present:
                    lines.append(
                        f"a.set<{i}, {j}>({code(entries[i * cols + j])});")
            lines.append(f"b.set<{i}, 0>({code(entries[rows * cols + i])});")
        for j, state in enumerate(states):
            lines.append(f"x.set<{j}, 0>({code(state)});")
    except (KeyError, PrintMethodNotImplementedError):
        # A new Python-only symbol or function keeps the single-stage path.
        return None
    lines.append("return a * x + b;")
    return Step(rows, inputs, "\n".join(lines))


def network_stage(group, network, temps, results):
    """Keep A and its factors on the simulator, evaluating b and rates at each stage."""
    setup, rhs_temps, rhs = network
    terms = [*rhs, *results, *
             (expr for _, expr in rhs_temps), *(expr for _, expr in temps)]
    printer, inputs = _printer(group, len(results), terms)
    lines = []
    try:
        _assign(lines, printer, rhs_temps)
        lines.append(f"pm::Dense<{len(rhs)}, 1> rhs;")
        for i, expr in enumerate(rhs):
            lines.append(f"rhs.set<{i}, 0>({printer.doprint(expr)});")
        lines.append("const auto network = lu.solve_vector(rhs);")
        _assign(lines, printer, temps)
        lines.append(f"pm::Dense<{len(results)}, 1> rates;")
        for i, expr in enumerate(results):
            lines.append(f"rates.set<{i}, 0>({printer.doprint(expr)});")
    except (KeyError, PrintMethodNotImplementedError):
        return None
    lines.append("return rates;")
    return Step(len(results), inputs, "\n".join(lines), setup)


def network_setup(matrix, temps, entries, n, slots, code):
    """Only share the factor if the coefficient matrix is invariant within a step."""
    if any(not s.name.startswith("self.") or "(" in s.name
           for expr in matrix for s in expr.free_symbols):
        return None

    def required(expressions):
        used = {s for expr in expressions for s in expr.free_symbols}
        for key, expr in reversed(temps):
            if key in used:
                used.update(expr.free_symbols)
        return [(key, expr) for key, expr in temps if key in used]

    setup = [(str(key), code(expr)) for key, expr in required(entries[:-n])]
    setup.append(("lu", f"self._cpp.network_factor(({', '.join(slots)},))"))
    return tuple(setup), required(entries[-n:]), entries[-n:]
