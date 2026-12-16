"""Convert physical equations to a NumPy time simulation or project source."""

import argparse
from dataclasses import asdict, fields
import json
import math
from operator import getitem
from pathlib import Path
import re
import runpy
from tempfile import TemporaryDirectory

import numpy as np
import sympy as sp
from sympy.core.function import AppliedUndef
from sympy.printing.numpy import NumPyPrinter
from sympy.solvers.solveset import NonlinearError

from ..blocks.diode import ideal_diode_gap
from ..blocks.diode_symbolic import (
    _IdealDiodeGap, _InverseExp, _LimitedExp, _diode_laws, _inverse_exp, _limited_exp,
)
from ..blocks.electrical import COMPONENTS, validate_diagram, validate_parameters
from ..blocks.radiation import radiation_temperatures
from ..blocks.radiation_symbolic import _RadiationTemperatures, isolate_radiation
from ..codegen import render_module
from ..i18n import tr
from .controller import ControllerSpec, controller_spec
from .runner import SimulationResult, project_signature
from .settings import SimulationSettings, count_steps
from .simulator import INTEGRATORS, StepDelay

_ROOT = Path(__file__).resolve().parents[3]


class NonExplicitSystemError(ValueError):
    """Derivatives or algebraic variables could not be determined uniquely."""


class _StepCoefficient(sp.Function):
    """Keep a parameter-dependent branch intact during algebraic elimination."""

    @classmethod
    def eval(cls, expr):
        if not isinstance(expr, sp.Piecewise):
            return expr  # The parameters have been assigned numerical values.

    def _numpycode(self, printer):
        # Coefficients are scalars. np.select would evaluate inactive branches
        # too, including a possible reciprocal of zero for an ideal switch.
        return sp.pycode(self.args[0])


def _parameter_values(parameters):
    values, initial = {}, {}
    for block in fields(parameters):
        name = block.metadata["block"]
        part = asdict(getattr(parameters, block.name))
        kind = block.metadata["type"]
        for key in COMPONENTS[kind]["initial"]:
            value = part.pop(key)
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError(tr("server.finiteVariable", name=name, field=key))
            if kind == "ThermalMass" and key == "T" and value < 0:
                raise ValueError(tr("server.absoluteTemperature", name=name))
            initial[f"{name}_{key}"] = float(value)
        if kind == "ResistorWithHeatTransfer":
            initial[f"{name}_filtered"] = initial[f"{name}_Q_flow"]
        validate_parameters(kind, name, part)
        for key, value in part.items():
            values[sp.Symbol(f"{name}_{key}", real=True)] = sp.Rational(str(value))
    return values, initial


def _isolate(residuals, unknowns, values, *, thermal=False):
    """Solve simultaneously for first derivatives and algebraic variables."""
    if not unknowns:
        if any(expr != 0 for expr in residuals):
            raise NonExplicitSystemError(tr("server.inconsistentCircuit"))
        return {}

    # Replace each unknown diode exponential by q and retain its argument z.
    # The linear system then gives q = b - k*z and all other unknowns in z.
    symbols = {var: sp.Dummy(real=True) for var in unknowns}
    rows = [expr.xreplace(symbols) for expr in residuals]
    laws = sorted({law for row in rows for law in row.atoms(_LimitedExp)
                   if law.has(*symbols.values())}, key=sp.default_sort_key)
    q = {law: sp.Dummy(real=True) for law in laws}
    z = {law: sp.Dummy(real=True) for law in laws}
    rows = [row.xreplace(q) for row in rows]
    rows.extend(law.args[0] - z[law] for law in laws)
    # For an ideal diode min(i, -v) = 0, leave d = i - v free. Unlike
    # choosing i or v, this works with both voltage and current clamps.
    gaps = {}
    for index, row in enumerate(rows):
        if isinstance(row, sp.Min) and len(row.args) == 2:
            d = sp.Dummy(real=True)
            gaps[d] = row.args
            rows[index] = sum(row.args) - d
    targets = [*symbols.values(), *q.values(), *z.values(), *gaps]
    try:
        solutions = sp.linsolve(rows, targets)
    except NonlinearError as exc:
        if thermal:
            try:
                solution = isolate_radiation(rows, targets)
            except (NonlinearError, ValueError) as error:
                raise NonExplicitSystemError(tr("server.radiationConstraint")) from error
            return {var: solution[symbol] for var, symbol in symbols.items()}
        raise NonExplicitSystemError(tr("server.nonlinearConstraints")) from exc
    if not solutions:
        raise NonExplicitSystemError(tr("server.inconsistentEquations"))
    solution = dict(zip(targets, next(iter(solutions))))
    free = {var for var in targets if solution[var] == var}
    # Generated node potentials are u0(t), u1(t), ... . A free potential
    # allows a common voltage shift even when all branch currents are known.
    if any(symbol in free and isinstance(var, AppliedUndef)
           and re.fullmatch(r"u[0-9]+", var.func.__name__)
           for var, symbol in symbols.items()):
        raise NonExplicitSystemError(tr("server.missingGround"))
    if any(symbol in free and isinstance(var, AppliedUndef)
           and re.fullmatch(r"theta[0-9]+", var.func.__name__)
           for var, symbol in symbols.items()):
        raise NonExplicitSystemError(tr("server.missingThermalReference"))
    if gaps.keys() - free:
        raise NonExplicitSystemError(tr("server.idealDiodeConstraint"))
    if free.intersection(symbols.values()):
        raise NonExplicitSystemError(tr("server.undeterminedVariables"))

    arguments = {}
    for d, (x, y) in gaps.items():
        # x = a*d + b and y = c*d - b since x+y=d. Only independent
        # scalar constraints are supported, never coupled diode modes.
        x, y = x.xreplace(solution), y.xreplace(solution)
        b = x.xreplace({d: sp.S.Zero})
        a, c = x.diff(d), y.diff(d)
        if b.has(*free) or a.has(*free) or c.has(*free):
            raise NonExplicitSystemError(tr("server.idealDiodeConstraint"))
        arguments[d] = _IdealDiodeGap(b, a, c)
    for law in laws:
        argument = z[law]
        if q[law] in free and not solution[argument].has(*free):
            # The circuit fixes the voltage, e.g. when a series R is zero.
            arguments[q[law]] = _LimitedExp(solution[argument], law.args[1])
            continue
        value, weight = solution[q[law]], sp.S.One
        if value.has(_StepCoefficient):
            # Closing an ideal switch can clamp the diode voltage. Keep the
            # unnormalized equation weight*exp(z) + k*z = b valid at weight=0.
            value, weight = sp.together(value).as_numer_denom()
        k = -value.diff(argument)
        b = value.xreplace({argument: sp.S.Zero})
        if (argument not in free or b.has(*free)
                or (k * weight).xreplace(values).is_nonnegative is not True):
            raise NonExplicitSystemError(tr("server.diodeConstraint"))
        if weight != 1:
            arguments[argument] = _InverseExp(b, k, law.args[1], weight)
        else:
            arguments[argument] = _InverseExp(b, k, law.args[1])
    return {var: solution[symbol].xreplace(arguments) for var, symbol in symbols.items()}


def _lower_delays(equations, values):
    """Replace each discrete SymPy operator by its held sample (or direct path)."""
    replace, inputs = {}, {}
    for eq in equations:
        for op in eq.atoms(sp.Function):
            if op.func.__name__ != "DelaySteps" or op in replace:
                continue
            drive, length = op.args
            steps = int(values[length])
            if steps:
                name = length.name.removesuffix("_delaySteps")
                sample = sp.Symbol(name + "_delayed", real=True)
                inputs[sample] = (steps, drive)
                replace[op] = sample
            else:
                replace[op] = drive
    return replace, dict(sorted(inputs.items(), key=lambda item: item[0].name))


def _is_thermal(function):
    name = function.func.__name__
    return name.endswith(("_T", "_Q_flow", "_filtered")) or bool(re.fullmatch(r"theta[0-9]+", name))


def _explicit(equations, values, initial, *, symbolic=False):
    """Isolate the same DAE for numerical evaluation and source generation."""
    dae, auxiliary = equations if isinstance(equations, tuple) else (equations, [])
    delay_ops, delays = _lower_delays([*dae, *auxiliary], values)
    raw, thermal, functions = [], [], set()
    for eq in dae:
        # Collect unknowns before subtraction can cancel a free variable.
        lhs, rhs = eq.lhs.xreplace(delay_ops), eq.rhs.xreplace(delay_ops)
        terms = lhs.atoms(AppliedUndef) | rhs.atoms(AppliedUndef)
        functions.update(terms)
        (thermal if any(map(_is_thermal, terms)) else raw).append(lhs - rhs)
    restore = {eq.lhs: eq.rhs.xreplace(delay_ops) for eq in auxiliary}
    expressions = [*raw, *thermal, *restore.values(), *(expr for _, expr in delays.values())]
    laws = _diode_laws(expressions)

    # A zero resistance or saturation current can change which diode law
    # is invertible. Specialize those structural zeros before elimination.
    bindings = values
    if symbolic:
        bindings = {p: v for p, v in values.items()
                    if laws and v == 0 and p.name.endswith(("_R", "_Ids"))}
        # In particular keep 1 / (Ron if closed else 1) as a single division.
        laws.update({pw: _StepCoefficient(pw) for expr in expressions
                     for pw in expr.atoms(sp.Piecewise)
                     if pw not in laws and pw.free_symbols <= values.keys()})

    def bind(expr):
        return expr.xreplace(laws).xreplace(bindings)

    derivatives = sorted({d for r in raw + thermal for d in r.atoms(sp.Derivative)}, key=str)
    time = sp.Symbol("t", real=True)
    if any(not isinstance(d.expr, AppliedUndef) or d.variables != (time,)
           or d.expr.args != (time,) for d in derivatives):
        raise NonExplicitSystemError(tr("server.derivativeOrder"))
    states = [d.expr for d in derivatives]
    algebraic = sorted(functions.difference(states), key=str)
    # Electrical power is a one-way coupling. Resolve currents before squaring
    # them, keeping all time-dependent terms live for the integrator's stages.
    electrical_vars, thermal_vars = [], []
    for var in derivatives + algebraic:
        function = var.expr if isinstance(var, sp.Derivative) else var
        (thermal_vars if _is_thermal(function) else electrical_vars).append(var)
    solved = _isolate([bind(r) for r in raw], electrical_vars, values)
    if thermal:
        solved.update(_isolate([bind(r).xreplace(solved) for r in thermal], thermal_vars, values,
                               thermal=True))
    rates = [solved[d] for d in derivatives]
    outputs = {var: solved[var] for var in algebraic}
    outputs.update({var: bind(expr).xreplace(solved) for var, expr in restore.items()})

    drives = {key: (steps, bind(expr).xreplace(solved)) for key, (steps, expr) in delays.items()}
    allowed = {time, *delays}
    if symbolic:
        allowed.update(values)
    for expr in (*rates, *outputs.values(), *(expr for _, expr in drives.values())):
        if (expr.free_symbols - allowed
                or expr.has(sp.Derivative, sp.zoo, sp.nan, sp.oo, -sp.oo)
                or expr.atoms(AppliedUndef).difference(states)):
            raise NonExplicitSystemError(tr("server.expressionConversion", expr=expr))
    names = [state.func.__name__ for state in states]
    try:
        start = np.array([initial[name] for name in names], dtype=float)
    except KeyError as exc:
        raise ValueError(tr("server.initialMissing", variable=exc)) from exc
    output_names = [var.func.__name__ for var in outputs]
    if isinstance(equations, tuple):
        missing = set(initial).difference(names, output_names)
        if missing:
            variables = ", ".join(sorted(missing))
            raise NonExplicitSystemError(tr("server.missingVariables", variables=variables))
    return states, rates, outputs, start, bindings, drives


def _compile(equations, parameters):
    values, initial = _parameter_values(parameters)
    states, rates, outputs, start, _, drives = _explicit(equations, values, initial)
    names = [state.func.__name__ for state in states]
    output_names = [var.func.__name__ for var in outputs]
    time = sp.Symbol("t", real=True)
    # Give CSE plain symbols, including where a state appears in several outputs.
    inputs = {state: sp.Dummy(real=True) for state in (*states, *drives)}
    modules = [{"_LimitedExp": _limited_exp, "_InverseExp": _inverse_exp,
                "_IdealDiodeGap": ideal_diode_gap,
                "_RadiationTemperatures": radiation_temperatures, "_TemperatureAt": getitem}, "numpy"]

    def compile_numpy(expressions):
        exprs = [expr.xreplace(inputs) for expr in expressions]
        return sp.lambdify((time, *inputs.values()), exprs, modules, cse=True, docstring_limit=0)

    delays = [StepDelay(steps) for steps, _ in drives.values()]
    drive = compile_numpy(expr for _, expr in drives.values()) if delays else None
    return (names, start, compile_numpy(rates), output_names, compile_numpy(outputs.values()),
            delays, drive)


def _times(settings):
    count = count_steps(0, settings.end_time, settings.time_step)
    time = np.arange(count + 1, dtype=float) * settings.time_step
    time[-1] = settings.end_time
    return time


def _integrate(time, start, rhs, method, delays, drive):
    states = np.empty((len(start), len(time)), dtype=float)
    states[:, 0] = start
    history = np.zeros((len(delays), len(time)), dtype=float)
    if not len(start) and not delays:
        return states, history

    def rate(t, y):
        return np.asarray(rhs(t, *y, *held), dtype=float)

    advance = INTEGRATORS[method]
    held = ()
    for j in range(1, len(time)):
        if delays:
            held = history[:, j - 1]
            samples = drive(time[j - 1], *states[:, j - 1], *held)
            for k, (line, sample) in enumerate(zip(delays, samples, strict=True)):
                line.advance(sample)
                history[k, j] = line.value
        states[:, j] = advance(rate, time[j - 1], states[:, j - 1], time[j])
    return states, history


class SympyPhiscalSolver:
    """Explicit fixed-step solver for DiagramToSympyPhysical.generate()."""

    def solve(self, equations, settings: SimulationSettings, parameters) -> SimulationResult:
        """Return states, algebraic variables and reconstructed variables at each time."""
        names, start, rhs, output_names, evaluate, delays, drive = _compile(equations, parameters)
        time = _times(settings)
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            states, history = _integrate(time, start, rhs, settings.solver, delays, drive)
            variables = dict(zip(names, states))
            for name, value in zip(output_names, evaluate(time, *states, *history)):
                variables[name] = np.broadcast_to(np.asarray(value, dtype=float), time.shape).copy()
        if any(not np.isfinite(series).all() for series in variables.values()):
            raise FloatingPointError(tr("server.nonfiniteResult"))
        return SimulationResult(time, variables)


def _member(name: str) -> str:
    """Keep NumPy archive keys, including names subject to Python name mangling."""
    if not re.fullmatch(r"[a-zA-Z_]\w*", name, re.ASCII):
        raise ValueError(tr("server.variableName", name=name))
    return f"self.__dict__[{name!r}]" if name.startswith("__") else f"self.{name}"


def _numpy_code(expressions, substitutions):
    """Print NumPy assignments, sharing terms within each evaluation stage."""
    printer = NumPyPrinter({"user_functions": {
        "_LimitedExp": "limited_exp", "_InverseExp": "inverse_exp",
        "_IdealDiodeGap": "ideal_diode_gap",
        "_RadiationTemperatures": "radiation_temperatures",
    }})

    def code(expr):
        return printer.doprint(expr).replace("numpy.", "np.")

    terms = [expr.xreplace(substitutions) for expr in expressions]
    temps, results = sp.cse(terms, symbols=sp.numbered_symbols("tmp"), optimizations="basic")
    return [(str(symbol), code(expr)) for symbol, expr in temps], [code(expr) for expr in results]


def _required_nonzero(controller, equations, values, initial, expressions):
    """Catch lost constraints such as R*i = 0 simplifying to i = 0."""
    used = set().union(*(expr.free_symbols for expr in expressions))
    for _, name, key in controller.targets:
        symbol = sp.Symbol(f"{name}_{key}", real=True)
        if key not in {"R", "L", "C", "Ids"} or symbol in used or not values[symbol]:
            continue
        # Only recheck parameters that disappeared during elimination.
        try:
            _explicit(equations, {**values, symbol: sp.S.Zero}, initial)
        except NonExplicitSystemError:
            yield symbol.name

    # A switch can lose a voltage reference on opening, or the unique
    # current split on closing, even if only its control signal is writable.
    switches = {name for kind, name, _ in controller.targets if kind == "IdealClosingSwitch"}
    for name in sorted(switches):
        control = sp.Symbol(f"{name}_control", real=True)
        for state, key in ((0, "Goff"), (1, "Ron")):
            symbol = sp.Symbol(f"{name}_{key}", real=True)
            if symbol in used:
                continue
            try:
                _explicit(equations, {**values, control: sp.Integer(state), symbol: sp.S.Zero}, initial)
            except NonExplicitSystemError:
                yield symbol.name


def _simulator_source(folder: Path, model, settings: SimulationSettings, signature: str,
                      controller: ControllerSpec | None = None) -> str:
    equations = model.generate()
    values, initial = _parameter_values(model.parameters)
    # Check rank at the actual operating parameters before symbolic elimination
    # can cancel a zero coefficient and hide an undetermined variable.
    _explicit(equations, values, initial)
    states, rates, outputs, start, fixed, drives = _explicit(equations, values, initial, symbolic=True)
    time = sp.Symbol("t", real=True)
    state_names = [state.func.__name__ for state in states]
    state_members = [_member(name) for name in state_names]
    output_names = [var.func.__name__ for var in outputs]
    params = {key: sp.Symbol(_member(key.name)) for key in (*values, *drives)}
    delays = tuple((key.name, steps) for key, (steps, _) in drives.items())
    samples = [expr for _, expr in drives.values()]
    rate_temps, derivatives = _numpy_code(rates, {
        **params, **{state: sp.Symbol(f"y[{i}]") for i, state in enumerate(states)},
    })
    members = {
        **params, time: sp.Symbol("self.time"),
        **{state: sp.Symbol(member) for state, member in zip(states, state_members)},
    }
    output_temps, formulas = _numpy_code(outputs.values(), members)
    delay_temps, inputs = _numpy_code(samples, members)
    expressions = (*rates, *outputs.values(), *samples)
    diode_functions = [name for func, name in ((_LimitedExp, "limited_exp"), (_InverseExp, "inverse_exp"),
                                              (_IdealDiodeGap, "ideal_diode_gap"))
                       if any(expr.has(func) for expr in expressions)]
    return render_module(
        "sympy_physical_simulator.py", folder=folder, signature=signature,
        method=settings.solver, time_step=settings.time_step, end_time=settings.end_time,
        controller=controller, controller_time_step=settings.controller_time_step,
        required_nonzero=tuple(_required_nonzero(controller, equations, values, initial, expressions))
        if controller else (),
        parameters=[(_member(p.name), int(value) if p.name.endswith("_delaySteps") else float(value))
                    for p, value in values.items()],
        delays=delays, delay_temps=delay_temps, delay_inputs=inputs,
        radiation=any(expr.has(_RadiationTemperatures) for expr in expressions),
        fixed_zeros=tuple(p.name for p in fixed), diode_functions=diode_functions,
        states=list(zip(state_members, start.tolist())), state_names=tuple(state_names),
        rate_temps=rate_temps, rates=derivatives, output_names=tuple(output_names),
        output_temps=output_temps, outputs=zip(map(_member, output_names), formulas),
    )


def generate_simulator(project: str | Path) -> Path:
    """Generate the numerical model from a saved project's equations and settings."""
    folder = Path(project).resolve()
    module = folder / "diagram_to_sympy_physical.py"
    diagram = folder / "diagram.json"
    target = folder / "sympy_physical_simulator.py"
    for file in (module, diagram, target):
        if file.is_symlink() or (file.exists() and not file.is_file()):
            raise ValueError(tr("server.regularFile", name=file.name))
    signature = project_signature(folder)
    data = validate_diagram(json.loads(diagram.read_text(encoding="utf-8")))
    settings = SimulationSettings(**data.get("settings", {}))
    model = runpy.run_path(str(module))["DiagramToSympyPhysical"]()
    source = _simulator_source(folder, model, settings, signature, controller_spec(data))
    with TemporaryDirectory(dir=folder) as staging:
        temporary = Path(staging) / target.name
        temporary.write_bytes(source.encode("utf-8"))
        temporary.chmod(0o600)
        if signature != project_signature(folder):
            raise ValueError(tr("server.projectChanged"))
        temporary.replace(target)
    return target


def main():
    default = Path.cwd() if (Path.cwd() / "diagram.json").is_file() else _ROOT / "work/my_elec"
    parser = argparse.ArgumentParser(description=tr("server.solverDescription"))
    parser.add_argument("project", nargs="?", type=Path, default=default,
                        help=tr("server.solverHelp"))
    args = parser.parse_args()
    try:
        target = generate_simulator(args.project)
    except (ValueError, ArithmeticError, OSError) as error:
        parser.error(str(error))
    print(tr("server.simulatorGenerated", path=target))


if __name__ == "__main__":
    main()
