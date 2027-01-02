"""Convert physical equations to a NumPy time simulation or project source."""

import argparse
from dataclasses import asdict, dataclass, fields, replace
from functools import partialmethod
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

from ..blocks import battery, gas, gear_losses, generic_engine, linear_drives, nonlinear_mechanics, power, sensors, thermal_liquid, torque_converter, two_phase
from ..blocks import liquid as isothermal
from ..blocks.brake_symbolic import brake_inputs, brake_laws, brake_reactions, hold_directions
from ..blocks.dc_converter import dc_input
from ..blocks.fluid_evaluation import vectorized
from ..blocks.two_phase_flow import two_phase_functions
from ..blocks.diode import ideal_diode_gap, ideal_diode_pair, zener_current
from ..blocks.diode_symbolic import (
    _IdealDiodeGap, _IdealDiodePair, _InverseExp, _LimitedExp, _diode_laws, _inverse_exp, _limited_exp,
    opposed_diodes,
)
from ..blocks.electrical import (
    AC_MOTOR_MEASUREMENTS, COMPONENTS, DRIVELINE_PINS, FLUID_HEAT_PORTS, FLUID_MECHANICAL_BRIDGES, validate_diagram, validate_parameters,
)
from ..blocks.fet import fet_current, gate_junction
from ..blocks.igbt import fet_gaps, igbt_current, semiconductor_gaps
from ..blocks.liquid_flow import liquid_balance, liquid_flow, liquid_functions
from ..blocks.liquid_symbolic import is_liquid_pressure, isolate_liquid
from ..blocks.thyristor import thyristor_current, thyristor_gate, thyristor_rate
from ..blocks.multibody import INTERFACES, LOAD_FIELDS, VARIABLES as FRAME_VARIABLES, gas_frame_part, interface_joint
from ..blocks.physical import render_physical_module
from ..blocks.synchronizer import make_synchronizer
from ..blocks.tire import ROTATIONAL as ROTATIONAL_TIRES, elastic_load, longitudinal_load
from ..blocks.radiation import radiation_temperatures
from ..blocks.radiation_symbolic import _RadiationTemperatures, isolate_radiation
from ..codegen import render_module
from ..i18n import tr
from ..libraries import library_files, load_diagram
from ..meshes import project_meshes
from .brakes import brake_rate, brake_torque, clutch_capacity, clutch_speed, contact_speed, load_torque
from .controller import ControllerSpec, controller_spec
from .pulse import advance_pulsed, comparator_input, pulse_level, triangle_level
from .runner import SimulationResult, project_signature, record, sample_times
from .signals import physical_names
from .settings import ADAPTIVE_SOLVERS, SimulationSettings, domain_strides
from .simulator import INTEGRATORS, AdaptiveIntegrator, PhysicalSimulator, SampledDrive

_ROOT = Path(__file__).resolve().parents[3]
# Electrical losses have a continuous filter state upstream of the delay.
_HEAT_OUTPUTS = {kind for kind, spec in COMPONENTS.items()
                 if "heatPort" in spec["pins"] and "electrical" in spec["pinDomains"].values()
                 and kind not in ("BatteryCell", "DCDCConverter")}


class NonExplicitSystemError(ValueError):
    """Derivatives or algebraic variables could not be determined uniquely."""


class _SwitchingGaps(sp.Function):
    """Values of i - v in coupled semiconductor branches."""


class _FetGaps(sp.Function):
    """Semiconductor balance with a second independent voltage per channel."""


class _GapAt(sp.Function):
    """Index a shared piecewise-linear solve after common subexpression elimination."""

    def _numpycode(self, printer):
        return f"{printer._print(self.args[0])}[{self.args[1]}]"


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


_NETWORK = sp.Dummy("network")


def _switching_matrix(rows, variables):
    """Keep a large linear switch network in the form A(t) x = b(t).

    Expanding the symbolic inverse multiplies independent on/off coefficients
    across branches. The numeric rank check still runs before code generation.
    """
    if len(rows) != len(variables):
        return ()
    # Keep small bridges on the cheaper explicit scalar path. Eight distinct
    # binary coefficients can already give 256 combinations during expansion.
    coefficients = {op for row in rows for op in row.atoms(_StepCoefficient)}
    if len(coefficients) < 8:
        return ()
    try:
        matrix, rhs = sp.linear_eq_to_matrix(rows, variables)
    except NonlinearError:
        return ()  # Nonlinear devices have their own branch solvers.
    return tuple(matrix), tuple(rhs)


def _parameter_fields(parameters, prefix=""):
    """Walk generated parameter dataclasses, retaining both names and Python paths."""
    for block in fields(parameters):
        name = block.metadata["block"]
        kind = block.metadata["type"]
        value = getattr(parameters, block.name)
        path = prefix + block.name
        yield name, path, kind, value
        if kind == "Subsystem":
            yield from _parameter_fields(value, path + ".")


def _multibody_parts(parameters):
    parts = []
    for name, _, kind, data in _parameter_fields(parameters):
        if kind in FRAME_VARIABLES:
            params = asdict(data)
            initial = {key: params.pop(key)
                       for key in COMPONENTS[kind]["initial"]}
            parts.append(dict(name=name, type=kind, pins=data._frames,
                         parameters=params, initial=initial))
            if hasattr(data, "_mesh_points"):
                parts[-1]["mesh_points"] = data._mesh_points
            if hasattr(data, "_road_surface"):
                parts[-1]["road_surface"] = data._road_surface
            if hasattr(data, "_contact_surface"):
                parts[-1]["contact_surface"] = data._contact_surface
        elif kind in gas.FRAME_INPUTS:
            parts.append(gas_frame_part(
                name, kind, asdict(data), data._frames))
        elif kind == "MultiBodySensor":
            parts.append(dict(data._sensor, pins={},
                         initial={}, parameters={}))
        elif kind in INTERFACES:
            params = asdict(data)
            initial = {key: params.pop(key)
                       for key in COMPONENTS[kind]["initial"]}
            parts.append(interface_joint(dict(name=name, type=kind, pins=data._frames,
                                              parameters=params, initial=initial,
                                              diameter=getattr(data, "_diameter", None))))
    return parts


def _interfaces(parameters):
    return {sp.Symbol(name + "_transfer", real=True): (name, kind)
            for name, _, kind, _ in _parameter_fields(parameters) if kind in INTERFACES}


def _motor_specs(parameters):
    return tuple((name, data.delaySteps, data.timeConstant, data.k)
                 for name, _, kind, data in _parameter_fields(parameters)
                 if kind == "DCMotor" and (getattr(data, "delaySteps", 0) or getattr(data, "timeConstant", 0)))


def _power_windows(parameters, outputs, plan):
    """Filter only reconstructed P, Q and S, at the sensor's own output rate."""
    durations = {f"{name}_{key}": float(data.movingAverageTime)
                 for name, _, kind, data in _parameter_fields(parameters)
                 if kind == "ThreePhaseSensor" and data.movingAverageTime > 0
                 for key in sensors.THREE_PHASE_POWER}
    return tuple((key, durations[key], plan.output_strides[i] if plan.output_strides else 1)
                 for i, key in enumerate(outputs) if key in durations)


def _motor_inputs(motors):
    """Ordered as (torque, relative speed) for each sampled drive."""
    return tuple(sp.Symbol(f"{name}_{signal}", real=True)
                 for name, *_ in motors for signal in ("driveTorque", "feedbackSpeed"))


def _interface_values(ports, outputs, parameters):
    """Express the flange effort as an affine function of all port transfers."""
    time = sp.Symbol("t", real=True)
    values = []
    for name, kind in ports.values():
        q, v, effort = (sp.Function(f"{name}_{key}", real=True)(
            time) for key in COMPONENTS[kind]["initial"])
        position, speed = outputs.get(q, q), outputs.get(v, v)
        try:
            response, constant = sp.linear_eq_to_matrix(
                [outputs[effort]], list(ports))
        except NonlinearError as error:
            raise NonExplicitSystemError(
                tr("server.interfaceLoop", name=name)) from error
        if position.has(*ports) or speed.has(*ports):
            raise NonExplicitSystemError(tr("server.interfaceLoop", name=name))
        values.extend((position, speed, -constant[0], *response))
    # Keep gas inputs in the same traversal order as the spatial parts.
    for name, _, kind, _ in _parameter_fields(parameters):
        if kind in gas.FRAME_INPUTS:
            signal = sp.Function(
                f"{name}_{gas.FRAME_INPUTS[kind]}", real=True)(time)
            values.append(outputs[signal])
    return values


def _interface_coordinates(ports, table, states, values):
    """Map a scalar state change to each interface (position, speed) pair."""
    if not any(values.get(sp.Symbol(f"{name}_{key}", real=True))
               for name, _ in ports.values() for key in ("delaySteps", "timeConstant")):
        return ()
    rows = []
    for index, (name, _) in enumerate(ports.values()):
        offset = index * (3 + len(ports))
        for expr in table[offset:offset + 2]:
            try:
                coefficients, _ = sp.linear_eq_to_matrix([expr], states)
                rows.append(tuple(float(c.xreplace(values))
                            for c in coefficients))
            except (NonlinearError, TypeError) as error:
                raise NonExplicitSystemError(
                    tr("server.interfaceLoop", name=name)) from error
    return tuple(rows)


def _phasor_frequency(parameters):
    return next((float(data.f) for _, _, kind, data in _parameter_fields(parameters)
                 if kind == power.SOURCE and data.steadyState), None)


def _peak_values(outputs):
    # Power readings are real constants, independent of the waveform phase.
    result = {var.func.__name__: float(value) if var.is_real else complex(value)
              for var, value in outputs.items()}
    if not all(math.isfinite(abs(value)) for value in result.values()):
        raise FloatingPointError(tr("server.nonfiniteResult"))
    return result


def _parameter_values(parameters, settings):
    values, initial = {}, {}
    steady = _phasor_frequency(parameters) is not None
    for name, _, kind, data in _parameter_fields(parameters):
        if kind == "Subsystem":
            continue
        part = asdict(data)
        for key in COMPONENTS[kind]["initial"]:
            value = part.pop(key)
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError(
                    tr("server.finiteVariable", name=name, field=key))
            if kind in gas.STORAGE:
                gas.validate_initial(name, key, value)
            if kind in two_phase.STORAGE:
                two_phase.validate_initial(name, key, value)
            if kind == "BatteryCell" and key == "soc":
                isothermal.validate_fraction(name, key, value, signed=False)
            if (kind in ("ThermalMass", "BatteryCell") or kind in thermal_liquid.STORAGE) and key == "T" and value < 0:
                raise ValueError(tr("server.absoluteTemperature", name=name))
            if kind not in FRAME_VARIABLES:
                initial[f"{name}_{key}"] = float(value)
        if kind in _HEAT_OUTPUTS:
            initial[f"{name}_filtered"] = initial[f"{name}_Q_flow"]
        validate_parameters(
            kind, name, part, two_phase_fluid=settings.two_phase_fluid)
        if kind in DRIVELINE_PINS:
            # A free shaft can provide an independent coordinate when the
            # user sets a gear inertia and does not add an external Inertia.
            for pin in DRIVELINE_PINS[kind]:
                q, v = ("s", "v") if pin == linear_drives.LINEAR_PIN.get(
                    kind) else ("phi", "w")
                initial[f"{name}_{q}{pin}"] = initial[f"{name}_{v}{pin}"] = 0.
        if kind in ROTATIONAL_TIRES:
            if data.J:
                initial[f"{name}_wA"] = data.initialSpeed
            if part.get("relaxationX"):
                initial[f"{name}_treadSlip"] = 0.
        if kind == "GenericEngine":
            if data.inertiaEnabled:
                initial[f"{name}_wF"] = data.initialSpeed * math.pi / 30
            initial.update({f"{name}_{key}": value for key,
                           value in generic_engine.state_initials(part).items()})
        if kind == "VariableRatioTransmission":
            # The initial base torque specifies the elastic preload before
            # adding the instantaneous damper and bearing reactions.
            initial[f"{name}_twist"] = -data.tau / data.kp
        if kind in power.LINES and not steady:
            # A transient line starts unenergized. Directly imposed terminal
            # voltages are eliminated and follow their sources from t=0.
            for key in (*power.MEASUREMENTS[kind], *power.line_internals(kind, data.sections)):
                initial[f"{name}_{key}"] = 0.
        for key, value in part.items():
            # Validated tables are not scalar parameters.
            if isinstance(value, (tuple, list)):
                continue
            values[sp.Symbol(f"{name}_{key}", real=True)
                   ] = sp.Rational(str(value))
    return values, initial


_SWITCHES = ("_IGBTCurrent", "_ThyristorCurrent", "_ThyristorGate",
             "_ZenerCurrent", "_GateJunction", "_FetCurrent")


def _switching_gaps(gaps, devices, solution, free):
    """Resolve i - v for the semiconductor branches of the linear network."""
    if devices:
        # The IGBT drive and SCR state must be independent of the active
        # segments. The SCR gate junction has its own row in the balance.
        switches, gate_rows = [], []
        counts = [0] * len(_SWITCHES)
        for op in devices:
            mode = _SWITCHES.index(op.func.__name__)
            counts[mode] += 1
            _, *parameters = op.args
            if op.func.__name__ == "_IGBTCurrent":
                gate, threshold, leakage = parameters
                parameters = [gate - threshold, leakage]
            elif op.func.__name__ == "_FetCurrent":
                # Source degeneration or a finite gate resistor feeds the
                # instantaneous branch currents back into Vgs = C*d + e.
                gate = parameters.pop(0).xreplace(devices).xreplace(solution)
                gate_rows.append(gate)
            for param in parameters:
                drive = param.xreplace(solution)
                if drive.has(*free):
                    raise NonExplicitSystemError(
                        tr("server.nonlinearConstraints"))
                switches.append(drive)
        # x = A*d + b. The second argument is y = d - x for each device.
        matrix, rhs = sp.linear_eq_to_matrix(
            [x.xreplace(solution) for x, _ in gaps.values()], list(gaps))
        if any(counts[4:]):
            if gate_rows:
                try:
                    coefficients, constant = sp.linear_eq_to_matrix(
                        gate_rows, list(gaps))
                except NonlinearError as exc:
                    raise NonExplicitSystemError(
                        tr("server.nonlinearConstraints")) from exc
                switches.extend(coefficients.row_join(-constant))
            shared = _FetGaps(*counts, len(gaps), *switches,
                              *matrix.row_join(-rhs))
        else:
            shared = _SwitchingGaps(
                *counts[:4], len(gaps), *switches, *matrix.row_join(-rhs))
        return {d: _GapAt(shared, j) for j, d in enumerate(gaps)}

    # Solve independent diodes and pairs such as a center-tapped rectifier.
    branches = {d: (x.xreplace(solution), y.xreplace(solution))
                for d, (x, y) in gaps.items()}
    arguments = {}
    for d, (x, y) in branches.items():
        if d in arguments:
            continue
        # x = a*d + b and y = c*d - b since x+y=d.
        b = x.xreplace({d: sp.S.Zero})
        a, c = x.diff(d), y.diff(d)
        others = b.free_symbols & gaps.keys()
        if len(others) == 1:
            other, = others
            pair = opposed_diodes(d, other, branches, free)
            if pair is not None:
                arguments[d], arguments[other] = _GapAt(
                    pair, 0), _GapAt(pair, 1)
                continue
        if b.has(*free) or a.has(*free) or c.has(*free):
            raise NonExplicitSystemError(tr("server.idealDiodeConstraint"))
        arguments[d] = _IdealDiodeGap(b, a, c)
    return arguments


def _dc_balance(currents, solved):
    """Close the constant-power feedback on each independent DC supply."""
    # With the converters' currents held, their regulated outputs and the
    # linear input circuit are known. Converters on one bus share a voltage.
    buses = {}
    for op, token in currents.items():
        voltage, power = (arg.xreplace(currents).xreplace(solved)
                          for arg in op.args[:2])
        buses.setdefault(voltage, {})[token] = (op.func, power)
    restore = {}
    for voltage, loads in buses.items():
        # V = Voc - sum(Rj * Ij), and Ij = Pj / V. Independent of the
        # source model (e.g. a cell, a DC link capacitor or an ideal source).
        try:
            coefficients, rhs = sp.linear_eq_to_matrix([voltage], list(loads))
        except NonlinearError as exc:
            raise NonExplicitSystemError(
                tr("server.nonlinearConstraints")) from exc
        drop = -sum(c * power for c, (_, power)
                    in zip(coefficients, loads.values()))
        for token, (func, power) in loads.items():
            restore[token] = func(-rhs[0], power, drop)
    if any(expr.has(*restore) for expr in restore.values()):
        raise NonExplicitSystemError(tr("server.nonlinearConstraints"))
    return {var: expr.xreplace(restore) for var, expr in solved.items()}


def _shift_balance(forces, residuals, unknowns, values):
    # For a massless shifter the force is nonlinear in an unknown speed.
    # Temporarily give each shifter unit damping and solve for v = b - a*d,
    # where d = F(v) - v is the correction returned by the contact model.
    held = {op: op.args[0].args[2] + d for op, d in forces.items()}
    solved = _isolate([row.xreplace(held)
                      for row in residuals], unknowns, values)
    corrections = {}
    for op, d in forces.items():
        contact, _ = op.args
        index, x, v, angle, slip, temperature = contact.args
        speed = v.xreplace(solved)
        free = speed.xreplace({d: sp.S.Zero})
        reaction = contact.func(index, x, free, angle,
                                slip, temperature, -speed.diff(d))
        if reaction.has(*forces.values(), *unknowns):
            raise NonExplicitSystemError(tr("server.nonlinearConstraints"))
        corrections[d] = reaction
    return {var: expr.xreplace(corrections) for var, expr in solved.items()}


def _isolate(residuals, unknowns, values, *, thermal=False):
    """Solve simultaneously for first derivatives and algebraic variables."""
    if not unknowns:
        if any(expr != 0 for expr in residuals):
            raise NonExplicitSystemError(tr("server.inconsistentCircuit"))
        return {}

    # Gate and gas storage derivatives depend on the instantaneous branch
    # solution. Neither feeds back until the integrator advances.
    rates, currents, shifters = {}, {}, {}
    for row in residuals:
        for op in row.atoms(sp.Function):
            if op.func.__name__ in ("_ThyristorRate", "_GasRates"):
                rates[op] = sp.Dummy(real=True)
            elif op.func.__name__ == "_DCInput" and op.has(*unknowns):
                currents[op] = sp.Dummy(real=True)
            elif op.func.__name__ == "_SyncAt" and op.args[1] == 0 and op.args[0].args[2].has(*unknowns):
                shifters[op] = sp.Dummy(real=True)
    if shifters:
        return _shift_balance(shifters, residuals, unknowns, values)
    if rates:
        solved = _isolate([row.xreplace(rates)
                          for row in residuals], unknowns, values, thermal=thermal)
        restore = {token: op.xreplace(solved) for op, token in rates.items()}
        return {var: expr.xreplace(restore) for var, expr in solved.items()}

    if currents:
        held = [row.xreplace(currents) for row in residuals]
        return _dc_balance(currents, _isolate(held, unknowns, values, thermal=thermal))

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
    # In a switching network, lift each unknown device current and solve the linear
    # part once. Its on-state segment is chosen at each integration stage.
    devices = {op for row in rows for op in row.atoms(sp.Function)
               if op.func.__name__ in _SWITCHES and op.has(*symbols.values())}
    order = sorted(devices, key=lambda op: (
        _SWITCHES.index(op.func.__name__), sp.default_sort_key(op)))
    devices = {op: sp.Dummy(real=True) for op in order}
    gaps = {}
    if devices:
        rows = [row.xreplace(devices) for row in rows]
        for op, current in devices.items():
            d = sp.Dummy(real=True)
            # Node elimination may already have substituted another
            # device's current into this branch's voltage (e.g. series R).
            voltage = op.args[0].xreplace(devices)
            gaps[d] = (-voltage, current)
            rows.append(current - voltage - d)
    # For an ideal diode min(i, -v) = 0, leave d = i - v free. Unlike
    # choosing i or v, this works with both voltage and current clamps.
    for index, row in enumerate(rows):
        if isinstance(row, sp.Min) and len(row.args) == 2:
            d = sp.Dummy(real=True)
            gaps[d] = row.args
            rows[index] = sum(row.args) - d
    targets = [*symbols.values(), *q.values(), *z.values(),
               *devices.values(), *gaps]
    try:
        solutions = sp.linsolve(rows, targets)
    except NonlinearError as exc:
        if any(op.func.__name__ == "_LiquidFlow" and op.has(*symbols.values())
               for row in rows for op in row.atoms(sp.Function)):
            solution = isolate_liquid(rows, list(symbols.values()))
            return {var: solution[symbol] for var, symbol in symbols.items()}
        if thermal:
            try:
                solution = isolate_radiation(rows, targets)
            except (NonlinearError, ValueError) as error:
                raise NonExplicitSystemError(
                    tr("server.radiationConstraint")) from error
            return {var: solution[symbol] for var, symbol in symbols.items()}
        # A comparator can sense an algebraic voltage, e.g. a resistive
        # divider. Solve the circuit with its switched level held symbolic,
        # then evaluate each selector once its input has been determined.
        switches = {pw: sp.Dummy(real=True) for row in residuals for pw in row.atoms(sp.Piecewise)
                    if pw.has(*unknowns) and not any(branch.expr.has(*unknowns) for branch in pw.args)}
        if switches:
            held = [row.xreplace(switches) for row in residuals]
            solved = _isolate(held, unknowns, values)
            pending = {key: pw.xreplace(solved)
                       for pw, key in switches.items()}
            while pending:
                ready = {k: v for k, v in pending.items()
                         if not v.has(*pending)}
                if not ready:  # Algebraic feedback would require choosing a branch.
                    raise NonExplicitSystemError(
                        tr("server.nonlinearConstraints")) from exc
                solved = {k: v.xreplace(ready) for k, v in solved.items()}
                pending = {k: v.xreplace(ready)
                           for k, v in pending.items() if k not in ready}
            return solved
        raise NonExplicitSystemError(
            tr("server.nonlinearConstraints")) from exc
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
    if free.intersection(symbols.values()) or free.intersection(devices.values()):
        raise NonExplicitSystemError(tr("server.undeterminedVariables"))

    arguments = _switching_gaps(gaps, devices, solution, free)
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
    """Separate sampled inputs from the simultaneous equations at each stage."""
    replace, inputs = {}, {}
    for eq in equations:
        for op in eq.atoms(sp.Function):
            if op.func.__name__ not in ("DelaySteps", "_FluidTransfer") or op in replace:
                continue
            drive, length, *lag = op.args
            steps = int(values[length])
            tau = float(values[lag[0]]) if lag else 0.
            if steps or tau:
                name = length.name.removesuffix("_delaySteps")
                sample = sp.Symbol(name + "_delayed", real=True)
                inputs[sample] = ((steps, tau), drive)
                replace[op] = sample
            else:
                replace[op] = drive
    # A heating device with its own delay can supply a fluid heat port.
    return replace, {key: (spec, expr.xreplace(replace))
                     for key, (spec, expr) in sorted(inputs.items(), key=lambda item: item[0].name)}


def _is_thermal(function):
    # Gas pressure and temperature derivatives both include the wall heat flow.
    name = function.func.__name__
    return (name.endswith(("_T", "_P", "_Q_flow", "_filtered", "_h", "_U", "_M"))
            or bool(re.fullmatch(r"theta[0-9]+", name)))


def _components(variables, links):
    """Connect variables used together, retaining deterministic column order."""
    graph = {var: set() for var in variables}
    for link in links:
        if link:
            first = next(iter(link))
            for var in link:
                graph[first].add(var)
                graph[var].add(first)
    for var in variables:
        if var in graph:
            group = set()
            stack = [var]
            while stack:
                node = stack.pop()
                if node in graph:
                    group.add(node)
                    stack.extend(graph.pop(node))
            yield group


def _isolate_components(rows, variables, values):
    """Solve each connected set of instantaneous balances independently."""
    unknowns = set(variables)
    links = [row.atoms(AppliedUndef, sp.Derivative) & unknowns for row in rows]
    # A fully closed restriction can remove the only pressure-dependent
    # term at a junction. A prescribed inflow then has no path to leave.
    if any(map(is_liquid_pressure, unknowns.difference(*links))):
        raise NonExplicitSystemError(tr("server.liquidBalance"))
    solution = _isolate([r for r, link in zip(
        rows, links) if not link], [], values)
    for group in _components(variables, links):
        balances = [r for r, link in zip(
            rows, links) if not link.isdisjoint(group)]
        columns = [var for var in variables if var in group]
        # Chamber and spool equations already have the form d(state)/dt = f.
        # Expanding the whole valve network in linsolve can dominate codegen.
        if len(columns) == len(balances) == 1 and isinstance(columns[0], sp.Derivative):
            rhs = columns[0] - balances[0]
            if not rhs.has(columns[0]):
                solution[columns[0]] = rhs
                continue
        # A flow balance can determine a junction pressure before the spool
        # and chamber rates that depend on it. Keep these downstream rates
        # (and their saturations) out of the nonlinear pressure solve.
        rates = [v for v in columns if isinstance(v, sp.Derivative)]
        if rates and any(map(is_liquid_pressure, columns)):
            static = [r for r in balances if not r.has(*rates)]
            if len(static) == len(columns) - len(rates):
                pressure = _isolate(
                    static, [v for v in columns if v not in rates], values)
                solution.update(pressure)
                balances = [r.xreplace(pressure)
                            for r in balances if r.has(*rates)]
                columns = rates
        solution.update(_isolate(balances, columns, values))
    return solution


def _cell_string(rows, variables, *, keep_network):
    """Separate one common branch balance from any number of explicit rates.

    Test the actual reduced equations, not the number or names of the cells.
    A branched circuit or coupled derivatives go through the full DAE solver.
    """
    algebraic = [v for v in variables if not isinstance(v, sp.Derivative)]
    if len(algebraic) != 1 or len(rows) != len(variables):
        return None
    rates, balances = {}, []
    for row in rows:
        derivatives = row.atoms(sp.Derivative)
        if not derivatives:
            balances.append(row)
            continue
        if len(derivatives) != 1:
            return None
        d = next(iter(derivatives))
        if d in rates or row.coeff(d) != 1 or (d - row).has(d):
            return None
        rates[d] = d - row
    if len(balances) != 1 or rates.keys() != set(variables) - set(algebraic):
        return None
    try:
        matrix, rhs = sp.linear_eq_to_matrix(balances, algebraic)
    except NonlinearError:
        return None
    if matrix[0].is_zero:
        return None
    # Keep the sum of all cell voltages and resistances out of each local
    # derivative. The generated program evaluates the balance once per stage.
    network = (tuple(matrix), tuple(rhs)) if keep_network else ()
    solution = {algebraic[0]: _GapAt(
        _NETWORK, 0) if keep_network else rhs[0] / matrix[0]}
    solution.update({d: expr.xreplace(solution) for d, expr in rates.items()})
    return solution, network


def _explicit(equations, values, initial, *, symbolic=False, ports=(), motors=(), check_only=False):
    """Isolate the same DAE for numerical evaluation and source generation."""
    dae, auxiliary = equations if isinstance(
        equations, tuple) else (equations, [])
    delay_ops, delays = _lower_delays([*dae, *auxiliary], values)
    raw, thermal, functions = [], [], set()
    cells = False
    for eq in dae:
        # Collect unknowns before subtraction can cancel a free variable.
        lhs, rhs = eq.lhs.xreplace(delay_ops), eq.rhs.xreplace(delay_ops)
        terms = lhs.atoms(AppliedUndef) | rhs.atoms(AppliedUndef)
        functions.update(terms)
        is_heat = not getattr(eq, "hydraulic_balance", False) and any(
            map(_is_thermal, terms))
        if is_heat:
            # Fluid devices and battery cells use temperatures and stored energies.
            # These are stage inputs, not thermal unknowns in the shaft balance.
            networks = {op: sp.Dummy() for op in eq.atoms(sp.Function)
                        if op.func.__name__ in ("_TPNetwork", "_BatteryProperty", "_GasBranch", "_GasRates")}
            if networks:
                cells |= any(op.func.__name__ ==
                             "_BatteryProperty" for op in networks)
                is_heat = any(map(_is_thermal, eq.xreplace(
                    networks).atoms(AppliedUndef)))
        (thermal if is_heat else raw).append(lhs - rhs)
    restore = {eq.lhs: eq.rhs.xreplace(delay_ops) for eq in auxiliary}
    if any(re.fullmatch(r"motion[0-9]+", var.func.__name__) for var in functions):
        raise NonExplicitSystemError(tr("server.missingMechanicalReference"))
    expressions = [*raw, *thermal, *
                   restore.values(), *(expr for _, expr in delays.values())]
    laws = _diode_laws(expressions)
    brakes = brake_laws(expressions)
    meshes = gear_losses.mesh_laws(expressions)

    # Structural zeros change which equations can be solved. In particular
    # disabling transmission losses removes a nonlinear power-direction
    # switch from the balance on a massless shaft.
    bindings = values
    if symbolic:
        bindings = {p: v for p, v in values.items()
                    if v == 0 and (p.name.endswith("_losses") or laws and p.name.endswith(("_R", "_Ids")))}
        # In particular keep 1 / (Ron if closed else 1) as a single division.
        laws.update({pw: _StepCoefficient(pw) for expr in expressions
                     for pw in expr.atoms(sp.Piecewise)
                     if pw not in laws and pw.free_symbols <= values.keys()})
    laws.update(brakes)
    laws.update(meshes)

    def bind(expr):
        return expr.xreplace(laws).xreplace(bindings)

    derivatives = sorted(
        {d for r in raw + thermal for d in r.atoms(sp.Derivative)}, key=str)
    time = sp.Symbol("t", real=True)
    if any(not isinstance(d.expr, AppliedUndef) or d.variables != (time,)
           or d.expr.args != (time,) for d in derivatives):
        raise NonExplicitSystemError(tr("server.derivativeOrder"))
    states = [d.expr for d in derivatives]
    algebraic = sorted(functions.difference(states), key=str)
    # Electrical power is a one-way coupling. Resolve currents before squaring
    # them, keeping all time-dependent terms live for the integrator's stages.
    primary_vars, thermal_vars = [], []
    for var in derivatives + algebraic:
        function = var.expr if isinstance(var, sp.Derivative) else var
        (thermal_vars if _is_thermal(function) else primary_vars).append(var)
    liquid = any(map(is_liquid_pressure, functions))
    isolate = _isolate_components if motors or liquid else _isolate
    rows = [bind(r) for r in raw]
    string = None
    if cells and not (ports or motors or liquid):
        string = _cell_string(rows + [bind(r) for r in thermal], primary_vars + thermal_vars,
                              keep_network=symbolic or check_only)
    if string is not None:
        solved, network = string
    else:
        network = _switching_matrix(rows, primary_vars) if symbolic and not (
            motors or ports or brakes or meshes) else ()
        if network:
            solved = {var: _GapAt(_NETWORK, i)
                      for i, var in enumerate(primary_vars)}
        else:
            solved = isolate(rows, primary_vars, values)
        if thermal:
            solved.update(_isolate([bind(r).xreplace(solved) for r in thermal], thermal_vars, values,
                                   thermal=True))
    # Determine the contact mobility from the linear shaft balance before
    # evaluating the nonlinear mesh reaction. This retains static holding
    # when a clutch or a brake is connected through a lossy gear.
    reactions, locks, measured = {}, {}, {}
    if brakes:
        reactions, locks, measured = brake_reactions(
            brakes, bind, solved, time, ports, states)
    if meshes:
        drag = gear_losses.reactions(meshes, bind, solved, _GapAt, reactions)
        reactions = {var: expr.xreplace(drag)
                     for var, expr in reactions.items()}
        locks = {var: expr.xreplace(drag) for var, expr in locks.items()}
        solved = {var: expr.xreplace(drag) for var, expr in solved.items()}
        laws.update({op: drag[d] for op, d in meshes.items()})
    rates = [solved[d] for d in derivatives]
    outputs = {var: solved[var] for var in algebraic}
    outputs.update({var: bind(expr).xreplace(solved)
                   for var, expr in restore.items()})

    drives = {key: (spec, bind(expr).xreplace(solved))
              for key, (spec, expr) in delays.items()}
    if brakes:
        rates = hold_directions(states, [expr.xreplace(
            reactions) for expr in rates], reactions)
        outputs = {var: expr.xreplace(reactions).xreplace(
            measured) for var, expr in outputs.items()}
        drives = {key: (spec, expr.xreplace(reactions))
                  for key, (spec, expr) in drives.items()}
    allowed = {time, *delays, *ports, *_motor_inputs(motors)}
    if symbolic:
        allowed.update(values)
    if network:
        allowed.add(_NETWORK)
    for expr in (*rates, *outputs.values(), *locks.values(), *(expr for _, expr in drives.values()),
                 *(x for row in network for x in row)):
        if (expr.free_symbols - allowed
                or expr.has(sp.Derivative, sp.zoo, sp.nan, sp.oo, -sp.oo)
                or expr.atoms(AppliedUndef).difference(states)):
            raise NonExplicitSystemError(
                tr("server.expressionConversion", expr=expr))
    names = [state.func.__name__ for state in states]
    # A sampled motor on a massless mount starts with zero drive history.
    # Its corrected shaft speed therefore starts at the given relative speed.
    aliases = {name: name.removesuffix(
        "_shaftSpeed") + "_w" for name in names if name.endswith("_shaftSpeed")}
    try:
        start = np.array([initial[aliases.get(name, name)]
                         for name in names], dtype=float)
    except KeyError as exc:
        raise ValueError(tr("server.initialMissing", variable=exc)) from exc
    output_names = [var.func.__name__ for var in outputs]
    if isinstance(equations, tuple):
        missing = set(initial).difference(names, output_names)
        if missing:
            variables = ", ".join(sorted(missing))
            raise NonExplicitSystemError(
                tr("server.missingVariables", variables=variables))
    return states, rates, outputs, start, bindings, drives, network, locks


def _pulses(expressions):
    """Find the switching clocks in the standalone model's SymPy expressions."""
    return sorted({op for expr in expressions for op in expr.atoms(sp.Function)
                   if op.func.__name__ in ("_Pulse", "_Triangle", "_ComparatorInput")}, key=sp.default_sort_key)


def _thermal_liquid_args(settings):
    return settings.thermal_liquid_fluid, settings.thermal_liquid_concentration, settings.thermal_liquid_basis


def _liquid_pressures(parameters):
    """Only the isothermal ports and internal pipe pressures use this limit."""
    return tuple(f"{name}_{key}" for name, _, kind, _ in _parameter_fields(parameters)
                 for key, unit in isothermal.SIGNALS.get(kind, {}).items() if unit == "Pa")


def _battery_cells(parameters):
    return {name: data.socMin for name, _, kind, data in _parameter_fields(parameters) if kind == "BatteryCell"}


def _battery_tables(parameters):
    # Parameter fields follow the depth-first physical block order used by
    # diagram_to_sympy_physical, including separate library instances.
    return battery.table_pool(vars(data) for _, _, kind, data in _parameter_fields(parameters)
                              if kind == "BatteryCell")


def _converter_tables(parameters):
    return tuple(tuple(tuple(getattr(data, key)) for key in torque_converter.VECTORS)
                 for _, _, kind, data in _parameter_fields(parameters) if kind == "TorqueConverter")


def _engines(parameters):
    return tuple((name, asdict(data)) for name, _, kind, data in _parameter_fields(parameters)
                 if kind == "GenericEngine")


def _gears(parameters):
    return tuple((name, kind, asdict(data)) for name, _, kind, data in _parameter_fields(parameters)
                 if kind in DRIVELINE_PINS and kind != "GenericEngine")


def _mechanical_curves(parameters):
    keys = (*nonlinear_mechanics.OPTIONS, *nonlinear_mechanics.VECTORS)
    return tuple((name, {key: getattr(data, key) for key in keys})
                 for name, _, kind, data in _parameter_fields(parameters) if kind in nonlinear_mechanics.MODELS)


def _compile(equations, parameters, ports, motors, settings):
    values, initial = _parameter_values(parameters, settings)
    states, rates, outputs, start, _, drives, _, locks = _explicit(
        equations, values, initial, ports=ports, motors=motors)
    names = [state.func.__name__ for state in states]
    output_names = [var.func.__name__ for var in outputs]
    time = sp.Symbol("t", real=True)
    # Give CSE plain symbols, including where a state appears in several outputs.
    inputs = {state: sp.Dummy(real=True) for state in (
        *states, *drives, *ports, *_motor_inputs(motors))}
    modules = [{"_Pulse": pulse_level, "_Triangle": triangle_level, "_ComparatorInput": comparator_input,
                "_LoadTorque": vectorized(load_torque), "_BrakeTorque": brake_torque, "_BrakeRate": brake_rate, "_ContactSpeed": contact_speed,
                "_ClutchCapacity": clutch_capacity, "_ClutchSpeed": clutch_speed,
                "_LiquidFlow": liquid_flow, "_LiquidBalance": liquid_balance, "_LiquidAt": getitem,
                "_IGBTCurrent": igbt_current, "_SwitchingGaps": semiconductor_gaps, "_GapAt": getitem,
                "_FetCurrent": fet_current, "_GateJunction": gate_junction, "_FetGaps": fet_gaps,
                "_ZenerCurrent": zener_current,
                "_ThyristorCurrent": thyristor_current, "_ThyristorGate": thyristor_gate,
                "_ThyristorRate": thyristor_rate,
                "_LimitedExp": _limited_exp, "_InverseExp": _inverse_exp, "_DCInput": vectorized(dc_input),
                "_IdealDiodeGap": ideal_diode_gap, "_IdealDiodePair": ideal_diode_pair,
                "_RadiationTemperatures": radiation_temperatures, "_TemperatureAt": getitem}, "numpy"]

    tables, indices = _battery_tables(parameters)
    if tables:
        modules[0]["_BatteryProperty"] = battery.make_lookup(tables, indices)
    converters = _converter_tables(parameters)
    if converters:
        modules[0].update(_TorqueConverter=torque_converter.make_lookup(
            converters), _ConverterAt=getitem)
    engines = _engines(parameters)
    if engines:
        modules[0].update(_EnginePerformance=vectorized(
            generic_engine.make_lookup(engines)), _EngineAt=getitem)
    trains = _gears(parameters)
    if trains:
        table, balance = gear_losses.make_functions(trains)
        modules[0].update(_GearTable=table, _MeshBalance=vectorized(balance))
        if any(kind in ROTATIONAL_TIRES for _, kind, _ in trains):
            modules[0].update(_TireLoad=vectorized(longitudinal_load),
                              _ElasticTireLoad=vectorized(elastic_load), _TireAt=getitem)
        if any(kind == "Synchronizer" for _, kind, _ in trains):
            modules[0].update(_Synchronizer=vectorized(
                make_synchronizer(trains)), _SyncAt=getitem)
    curves = _mechanical_curves(parameters)
    if curves:
        modules[0]["_MechanicalCurve"] = nonlinear_mechanics.make_lookup(
            curves)
    pressures = _liquid_pressures(parameters)
    fluid = None
    if pressures:
        fluid, flow, balance = liquid_functions(settings.isothermal_liquid)
        modules[0].update(_LiquidBulk=fluid.bulk_modulus,
                          _LiquidFlow=flow, _LiquidBalance=balance)
    if any(kind in thermal_liquid.PORTS for _, _, kind, _ in _parameter_fields(parameters)):
        liquid = thermal_liquid.ThermalLiquidNetwork(
            *_thermal_liquid_args(settings))
        modules[0].update(_TLStreams=liquid.streams, _TLAt=getitem,
                          _TLCapacity=liquid.fluid.capacity, _TLViscosity=liquid.viscosity)
    if any(kind in gas.PORTS for _, _, kind, _ in _parameter_fields(parameters)):
        mixture = gas.GasNetwork(settings.gas, _thermal_liquid_args(settings))
        modules[0].update(_GasBranch=vectorized(mixture.branch), _GasRates=vectorized(mixture.rates),
                          _GasFuel=vectorized(mixture.fuel), _GasAt=getitem)
    if any(kind in two_phase.PORTS for _, _, kind, _ in _parameter_fields(parameters)):
        network, receiver = two_phase_functions(settings.two_phase_fluid)
        modules[0].update(_TPNetwork=network,
                          _TPReceiver=receiver, _TPAt=getitem)

    def compile_numpy(expressions, clocks=()):
        args = {**inputs, **{op: sp.Dummy(real=True) for op in clocks}}
        exprs = [expr.xreplace(args) for expr in expressions]
        return sp.lambdify((time, *args.values()), exprs, modules, cse=True, docstring_limit=0)

    delays = tuple(spec for spec, _ in drives.values())
    drive = compile_numpy(
        expr for _, expr in drives.values()) if delays else None
    clocks = _pulses(rates)
    slips, brakes = brake_inputs(states, rates)
    pulses = [tuple(map(float, op.args[1:])) for op in clocks]
    table = _interface_values(ports, outputs, parameters)
    interface = compile_numpy(table) if table else None
    coordinates = _interface_coordinates(ports, table, states, values)
    plan = _rate_plan(settings, parameters, states, rates,
                      ports, table, motors, outputs, clocks)
    grouped = [compile_numpy([rates[i] for i in group], (clocks if not plan.pulses or plan.pulses[j] else []) + slips)
               for j, group in enumerate(plan.groups)]
    evaluators = [(stride, tuple(group), compile_numpy(group.values()))
                  for (stride, _), group in _output_groups(outputs, plan, parameters).items()]
    capture = (tuple(s.func.__name__ for s in locks),
               compile_numpy(locks.values())) if locks else None
    return (names, start, compile_numpy(rates, clocks + slips), output_names, evaluators,
            delays, drive, pulses, interface, coordinates, plan, grouped, fluid, pressures, brakes, capture)


def _adaptive(settings):
    method = ADAPTIVE_SOLVERS.get(settings.solver)
    if method:
        return AdaptiveIntegrator(method, settings.max_step, settings.rtol, settings.atol)
    return None


def _integrate(time, start, rhs, method, delays, drive, pulses):
    delays = [SampledDrive(steps, tau) for steps, tau in delays]
    states = np.empty((len(start), len(time)), dtype=float)
    states[:, 0] = start
    history = np.zeros((len(delays), len(time)), dtype=float)
    if not len(start) and not delays:
        return states, history

    def rate(t, y, levels=()):
        values = (line.value(t - left) for line in delays) if delays else ()
        return np.asarray(rhs(t, *y, *values, *levels), dtype=float)

    advance = method if callable(method) else INTEGRATORS[method]
    for j in range(1, len(time)):
        left, end = time[j - 1], time[j]
        if delays:
            samples = drive(left, *states[:, j - 1], *history[:, j - 1])
            for line, sample in zip(delays, samples, strict=True):
                line.set_input(sample)
        if pulses:
            states[:, j] = advance_pulsed(
                advance, rate, left, states[:, j - 1], end, pulses)
        else:
            states[:, j] = advance(rate, left, states[:, j - 1], end)
        for k, line in enumerate(delays):
            line.advance(end - left)
            history[k, j] = line.value(0.)
    return states, history


def _solve_coupled(parameters, settings, method, ports, motors, compiled, logged, power_windows):
    """Use the same stage and sampling logic for lambdified and generated equations."""
    (names, start, rhs, outputs, evaluators, delays, drive, pulses, interface, coordinates,
     plan, grouped, fluid, pressures, brakes, capture) = compiled

    class Model(PhysicalSimulator):
        def __init__(self):
            self.state_names = tuple(names)
            self.output_names = tuple(outputs)
            self.physical_names = logged
            self._liquid = fluid
            self._liquid_pressures = pressures
            self._battery_cells = _battery_cells(parameters)
            for name, limit in self._battery_cells.items():
                setattr(self, name + "_socMin", limit)
            self.delays = delays
            self.motor_specs = motors
            self.power_windows = power_windows
            self.interface_coordinates = coordinates
            self.brake_coordinates = brakes
            if capture:
                self.clutch_states = capture[0]
            self.rate_groups = plan.groups
            if plan.dependencies:
                self._rate_dependencies = plan.dependencies
            self.rate_strides = plan.strides
            self.motion_stride = plan.motion_stride
            self._predict_shaft_reaction = plan.predict_shaft_reaction
            self.pulse_groups = plan.pulses
            self._integrate = method if callable(
                method) else INTEGRATORS[method]
            self.output_interval = settings.output_interval if callable(
                method) else None
            self._transfer = np.zeros(len(ports))
            for name, value in zip(names, start, strict=True):
                setattr(self, name, float(value))
            parts = _multibody_parts(parameters)
            for part in parts:
                for key in LOAD_FIELDS.get(part["type"], ()):
                    setattr(self, part["name"] + "_" +
                            key, part["parameters"][key])
            multibody = dict(parts=parts, gravity=settings.gravity,
                             method=method, coefficients=None) if parts else None
            super().__init__(settings.time_step, settings.end_time, multibody=multibody)

        def _args(self, t, y):
            args = (*y, *(self._delay_value(i, t)
                    for i in range(len(delays))), *self._transfer)
            if not motors:
                return args
            return (*args, *(val for i in range(len(motors))
                             for val in (self._motor_torque(i, t), self._motor_speed[i])))

        def _rates(self, t, y, levels=(), *, evaluate=rhs):
            return np.asarray(evaluate(t, *self._args(t, y), *levels), dtype=float)

        def _interface_data(self, t, y):
            return np.asarray(interface(t, *self._args(t, y)), dtype=float)

        def _pulse_values(self):
            return pulses

        def _clutch_speeds(self):
            return capture[1](self.time, *self._args(self.time, (getattr(self, key) for key in names)))

        def _delay_inputs(self):
            return drive(self.time, *self._args(self.time, (getattr(self, key) for key in names)))

        def _update_outputs(self):
            args = self._args(self.time, (getattr(self, key) for key in names))
            for stride, keys, evaluate in evaluators:
                if stride == 1 or self._output_due(stride):
                    for name, value in zip(keys, evaluate(self.time, *args), strict=True):
                        setattr(self, name, float(value))

    for i, function in enumerate(grouped):
        setattr(Model, f"_rates_{i}", partialmethod(
            Model._rates, evaluate=function))
    return record(Model())


class SympyPhiscalSolver:
    """Solve the equations returned by DiagramToSympyPhysical.generate()."""

    def solve(self, equations, settings: SimulationSettings, parameters) -> SimulationResult:
        """Return physical signal samples. Direct solves have no controller writes."""
        return self._solve(equations, settings, parameters, physical_names(_parameter_fields(parameters)))

    def _solve(self, equations, settings, parameters, logged):
        ports = _interfaces(parameters)
        motors = _motor_specs(parameters)
        frequency = _phasor_frequency(parameters)
        if frequency is not None:
            values, initial = _parameter_values(parameters, settings)
            _, _, outputs, *_ = _explicit(equations, values, initial)
            interval = settings.output_interval if settings.solver in ADAPTIVE_SOLVERS else None
            time = sample_times(0., settings.end_time,
                                settings.time_step, interval)
            peaks = _peak_values(outputs)
            if logged is not None:
                peaks = {key: peaks[key] for key in logged}
            return SimulationResult.from_phasors(time, frequency, peaks)
        compiled = _compile(equations, parameters, ports, motors, settings)
        (names, start, rhs, outputs, evaluators, delays, drive, pulses, interface, _, plan, _,
         fluid, pressures, brakes, _) = compiled
        windows = _power_windows(parameters, outputs, plan)
        method = _adaptive(settings) or settings.solver
        if settings.simulation_mode == "cpp" and isinstance(method, AdaptiveIntegrator):
            from .cpp import standalone_integrator

            method = replace(method, native=standalone_integrator())
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            if (brakes or interface or motors or windows or callable(method)
                    or settings.domain_time_steps or _battery_cells(parameters)):
                return _solve_coupled(parameters, settings, method, ports, motors, compiled, logged, windows)
            time = sample_times(0., settings.end_time, settings.time_step)
            states, history = _integrate(
                time, start, rhs, method, delays, drive, pulses)
            variables = dict(zip(names, states))
            for _, keys, evaluate in evaluators:
                for name, value in zip(keys, evaluate(time, *states, *history), strict=True):
                    variables[name] = np.broadcast_to(
                        np.asarray(value, dtype=float), time.shape).copy()
            if pressures:
                fluid.check_pressure(
                    min(np.min(variables[key]) for key in pressures))
            parts = _multibody_parts(parameters)
            if parts:
                from .multibody import MultibodySystem

                system = MultibodySystem(parts, settings.gravity)
                series = {key: np.empty_like(time)
                          for key in system.sample(names_only=True)}
                for index, t in enumerate(time):
                    if index:
                        system.step(t - time[index - 1], method, {})
                    for key, value in system.sample().items():
                        series[key][index] = value
                variables.update(series)
        if any(not np.isfinite(series).all() for series in variables.values()):
            raise FloatingPointError(tr("server.nonfiniteResult"))
        if logged is not None:
            # Passing just the DAE omits reconstruction equations for the
            # eliminated port variables.
            variables = {key: variables[key]
                         for key in logged if key in variables}
        return SimulationResult(time, variables)


def _member(name: str, members: dict) -> str:
    """Keep NumPy archive keys, including names subject to Python name mangling."""
    if name in members:
        return members[name]
    if not re.fullmatch(r"[a-zA-Z_]\w*", name, re.ASCII):
        raise ValueError(tr("server.variableName", name=name))
    return f"self.__dict__[{name!r}]" if name.startswith("__") else f"self.{name}"


def _component_keys(kind, data):
    keys = [f.name for f in fields(data) if not isinstance(
        getattr(data, f.name), (tuple, list))]
    if kind in ("Mass", "Inertia"):
        keys.append("load")  # Effort at p, distinct from the body's net load
    if kind == "DCMotor":
        keys.append("shaftSpeed")
    if kind == "GenericEngine":
        keys.extend(generic_engine.state_initials(vars(data)))
    elif kind == "ForceActuatedFrictionClutch":
        keys.append("press")
    elif kind in ROTATIONAL_TIRES:
        if getattr(data, "relaxationX", 0):
            keys.append("treadSlip")
    elif kind in DRIVELINE_PINS and kind != "Synchronizer":
        keys.append("mesh1")
        if kind == "RavigneauxGear":
            keys.append("mesh2")
    keys.extend(AC_MOTOR_MEASUREMENTS.get(kind, ()))
    keys.extend(COMPONENTS[kind].get("measurements", ()))
    if kind in power.LINES:
        keys.extend(power.line_internals(kind, data.sections))
    if kind == "Comparator":
        keys.extend(("vIn", "iDivider"))
    if kind in _HEAT_OUTPUTS:
        keys.append("filtered")
    return keys


def _component_members(parameters):
    """Use the same attribute paths in numerical equations and the symbolic model."""
    namespaces, components, members = [], [], {}
    if any(f.metadata["type"] == "Subsystem" for f in fields(parameters)):
        for name, path, kind, data in _parameter_fields(parameters):
            namespaces.append(path)
            if kind == "Subsystem":
                continue
            keys = _component_keys(kind, data)
            components.append((name, path, tuple(keys)))
            for key in keys:
                members[f"{name}_{key}"] = f"self.components.{path}.{key}"
    return namespaces, components, members


_SCALAR_FUNCTIONS = {
    sp.Abs, sp.sin, sp.cos, sp.tan, sp.asin, sp.acos, sp.atan, sp.atan2,
    sp.sinh, sp.cosh, sp.tanh, sp.sign, sp.exp, sp.log, sp.Mod, sp.floor, sp.ceiling,
    _StepCoefficient, sp.Piecewise,
}


def _scalar_expression(term, *, network=False):
    # Only _StepCoefficient prints a lazy scalar if/else. General piecewise
    # expressions use np.select, which requires array-valued conditions.
    functions = _SCALAR_FUNCTIONS | {_GapAt} if network else _SCALAR_FUNCTIONS
    if term.has(sp.Min, sp.Max) or any(f.func not in functions for f in term.atoms(sp.Function)):
        return False
    return term.atoms(sp.Piecewise) <= {c.args[0] for c in term.atoms(_StepCoefficient)}


@dataclass(frozen=True)
class _ScalarKernel:
    inputs: tuple[str, ...]
    temps: list[tuple[str, str]]
    formulas: list[str]
    stage: bool


def _varying_inputs(inputs):
    # Time itself is already a kernel argument. These inputs additionally
    # depend on the stage time through a Python drive or waveform helper.
    return any(expr.startswith(("self._motor_torque(", "self._delay_value(", "levels[")) for expr in inputs)


def _pattern(matrix):
    # Only prune entries that SymPy proves zero for all parameters and times.
    return [[entry.is_zero is not True for entry in row] for row in matrix.tolist()]


def _rate_matrix(terms):
    """Recover A @ x + b for a block of states, keeping coefficients live.

    For example a motor's rotor angle can enter sin/cos in A. The currents
    and speed can still form a linear block at each integration stage.
    """
    symbols = {
        s for term in terms for s in term.free_symbols if s.name.startswith("y[")}
    for term in terms:
        for op in term.atoms(sp.Function, sp.Pow):
            symbols.difference_update(op.free_symbols)
    # In bilinear terms take the first state factor into the vector and
    # use the remaining factors as coefficients. Traverse in expression
    # order so the generated sparsity is reproducible across processes.
    for term in terms:
        for op in sp.preorder_traversal(term):
            if op.is_Mul:
                factors = (arg.free_symbols & symbols for arg in op.args)
                first = False
                for factor in factors:
                    if first:
                        symbols.difference_update(factor)
                    elif factor:
                        first = True
    states = sorted(symbols, key=str)
    if not states:
        return None
    try:
        matrix, offset = sp.linear_eq_to_matrix(terms, states)
    except NonlinearError:
        return None
    return matrix, states, -offset


@dataclass
class _RepeatedOutputs:
    """Outputs that might change after a controller write at the current tick."""
    indices: set[int]
    temps: set[str]

    def include_dependencies(self, temps, results):
        # Trace back through the existing CSE, without factoring the equations
        # a second time or changing the rounding of the original expressions.
        needed = set().union(*(results[i].free_symbols for i in self.indices))
        for symbol, expr in reversed(temps):
            if symbol in needed:
                self.temps.add(str(symbol))
                needed.update(expr.free_symbols)


def _numpy_code(expressions, substitutions, network=(), *, kernels=None, name=None, stage=False, cpp=None,
                cpp_steps=None, group=None, repeat=None):
    """Print NumPy assignments, sharing terms within each evaluation stage."""
    functions = {
        "_LoadTorque": "load_torque", "_BrakeTorque": "brake_torque", "_BrakeRate": "brake_rate", "_ContactSpeed": "contact_speed",
        "_ClutchCapacity": "clutch_capacity", "_ClutchSpeed": "clutch_speed",
        "_EnginePerformance": "engine_performance",
        "_TorqueConverter": "converter_lookup", "_Synchronizer": "synchronizer", "_TireLoad": "longitudinal_load",
        "_ElasticTireLoad": "elastic_load",
        "_MechanicalCurve": "mechanical_lookup", "_MeshBalance": "mesh_balance", "_GearTable": "gear_table",
        "_BatteryProperty": "battery_coefficient",
        "_DCInput": "dc_input",
        "_Pulse": "pulse_level",
        "_Triangle": "triangle_level",
        "_GasBranch": "gas_network.branch", "_GasRates": "gas_network.rates", "_GasFuel": "gas_network.fuel",
        "_TPNetwork": "two_phase_network", "_TPReceiver": "two_phase_receiver",
        "_TLStreams": "thermal_liquid.streams", "_TLCapacity": "thermal_liquid.fluid.capacity",
        "_TLViscosity": "thermal_liquid.viscosity",
        "_LiquidFlow": "liquid_flow", "_LiquidBalance": "liquid_balance",
        "_LiquidBulk": "isothermal_liquid.bulk_modulus",
        "_ComparatorInput": "comparator_input",
        "_IGBTCurrent": "igbt_current", "_SwitchingGaps": "semiconductor_gaps",
        "_FetCurrent": "fet_current", "_GateJunction": "gate_junction", "_FetGaps": "fet_gaps",
        "_ZenerCurrent": "zener_current",
        "_ThyristorCurrent": "thyristor_current", "_ThyristorGate": "thyristor_gate",
        "_ThyristorRate": "thyristor_rate",
        "_LimitedExp": "limited_exp", "_InverseExp": "inverse_exp",
        "_IdealDiodeGap": "ideal_diode_gap", "_IdealDiodePair": "ideal_diode_pair",
        "_RadiationTemperatures": "radiation_temperatures",
    }
    if cpp is not None:
        functions.update(_TPNetwork="self._cpp_two_phase", _TLStreams="self._cpp_streams",
                         _LiquidBalance="self._cpp_liquid", _SwitchingGaps="self._cpp_gaps", _FetGaps="self._cpp_fets",
                         _RadiationTemperatures="self._cpp_radiation")
    printer = NumPyPrinter({"user_functions": functions})

    def code(expr):
        # A subsystem may itself be called numpy.
        return re.sub(r"(?<![\w.])numpy\.", "np.", printer.doprint(expr))

    symbols = sp.numbered_symbols("tmp")
    assignments = []
    step_network = None
    if network and any(expr.has(_NETWORK) for expr in expressions):
        # Compute the shared solve once per stage, before substituting its
        # entries into currents, derivatives and semiconductor losses.
        matrix, rhs = network
        terms = [expr.xreplace(substitutions) for expr in (*matrix, *rhs)]
        temps, entries = sp.cse(terms, symbols=symbols)
        assignments.extend((str(symbol), code(expr)) for symbol, expr in temps)
        n = len(rhs)
        b = ", ".join(map(code, entries[-n:]))
        if n == 1:
            assignments.append(("network", f"(({b}) / ({code(entries[0])}),)"))
        elif cpp is not None:
            # Same row-major traversal as _pattern. Key the cache on actual
            # values, even when a previously zero coefficient becomes active.
            slots = [code(value) for original, value in zip(matrix, entries[:-n], strict=True)
                     if original.is_zero is not True]
            if group is not None and all(map(_scalar_expression, terms)):
                from .cpp_rk4 import network_setup
                step_network = network_setup(
                    terms[:-n], temps, entries, n, slots, code)
            assignments.append(
                ("network", f"self._cpp.network(({', '.join(slots)},), [{b}])"))
        else:
            a = code(sp.ImmutableMatrix(n, n, entries[:-n]))
            assignments.append(("network", f"np.linalg.solve({a}, [{b}])"))
        substitutions = {**substitutions, _NETWORK: sp.Symbol("network")}
    terms = [expr.xreplace(substitutions) for expr in expressions]
    if cpp is not None and name.startswith("_rates") and not assignments and all(map(_scalar_expression, terms)):
        block = _rate_matrix(terms)
        if block is not None:
            matrix, states, offset = block
            operation = "affine" + name
            cpp[operation] = _pattern(matrix)
            temps, entries = sp.cse(
                [*matrix, *offset], symbols=symbols, optimizations="basic")
            if group is not None:
                from .cpp_rk4 import stage_code
                step = stage_code(cpp[operation], states,
                                  temps, entries, group)
                if step is not None:
                    cpp_steps[name] = step
            assignments.extend((str(symbol), code(expr))
                               for symbol, expr in temps)
            n = len(terms)
            a = code(sp.ImmutableMatrix(n, len(states), entries[:-n]))
            x = ", ".join(map(str, states))
            b = ", ".join(map(code, entries[-n:]))
            assignments.append(
                ("linear", f"self._cpp.module.{operation}({a}, [{x}], [{b}])"))
            return assignments, []
    # Factoring the same series current or coupled mesh balance for every
    # observed shaft before CSE defeats the benefit of sharing the solve.
    shared = any(f.func.__name__ in ("_BatteryProperty", "_MeshBalance", "_Synchronizer", "_EnginePerformance")
                 for term in terms for f in term.atoms(sp.Function))
    temps, results = sp.cse(terms, symbols=symbols,
                            optimizations=None if shared else "basic")
    if repeat is not None:
        repeat.include_dependencies(temps, results)
    if step_network and all(_scalar_expression(term, network=True) for term in terms):
        from .cpp_rk4 import network_stage
        step = network_stage(group, step_network, temps, results)
        if step is not None:
            cpp_steps[name] = step
    # Keep custom device solvers and vectorized piecewise laws in Python.
    # Extract live component fields *after* CSE so both paths share the
    # same arithmetic order, even when the controller changes a parameter.
    if kernels is not None and terms and not assignments and all(map(_scalar_expression, terms)):
        inputs = sorted({s for term in terms for s in term.free_symbols
                         if s.name.startswith(("self.", "levels["))}, key=str)
        local = {s: sp.Symbol(f"p[{i}]") for i, s in enumerate(inputs)}
        kernel = _ScalarKernel(
            tuple(s.name for s in inputs),
            [(str(key), code(expr.xreplace(local))) for key, expr in temps],
            [code(expr.xreplace(local)) for expr in results], stage)
        kernels[name] = kernel
        return kernel.temps, kernel.formulas
    assignments.extend((str(symbol), code(expr)) for symbol, expr in temps)
    return assignments, [code(expr) for expr in results]


def _motor_members(motors, time):
    expressions = (sp.Symbol(expr) for i in range(len(motors))
                   for expr in (f"self._motor_torque({i}, {time})", f"self._motor_speed[{i}]"))
    return dict(zip(_motor_inputs(motors), expressions, strict=True))


def _rate_groups(states, rates, ports, interface, motors, outputs):
    """Split off winding dynamics only if independent throughout a full stage."""
    if not motors or len(states) < 2:
        return ()
    # An instantaneous path through another component can join both sides.
    # Never dispatch a rate that writes a joint state or reads a live reaction.
    spatial = set().union(*(expr.atoms(AppliedUndef) for expr in interface))
    links = []
    for state, rate in zip(states, rates, strict=True):
        links.append({state} | rate.atoms(AppliedUndef))
        if ports and rate.has(*ports):
            spatial.add(state)
    # A winding current can be reconstructed from another series component.
    currents = set()
    for name, *_ in motors:
        current = sp.Function(
            name + "_i", real=True)(sp.Symbol("t", real=True))
        currents.update(outputs.get(current, current).atoms(AppliedUndef))
    winding = set()
    for group in _components(states, links):
        if group.isdisjoint(spatial) and not group.isdisjoint(currents):
            winding.update(group)
    if not winding or len(winding) == len(states):
        return ()
    return (tuple(i for i, state in enumerate(states) if state not in winding),
            tuple(i for i, state in enumerate(states) if state in winding))


def _network_dependencies(matrix, rhs):
    """Propagate state inputs through each connected block of A x = b."""
    n = len(rhs)
    links = []
    inputs = [set() for _ in rhs]
    for i, value in enumerate(rhs):
        row = matrix[i * n:(i + 1) * n]
        columns = [j for j, entry in enumerate(
            row) if entry.is_zero is not True]
        if columns:
            links.append(columns)
            sources = inputs[columns[0]]
            sources.update(value.atoms(AppliedUndef))
            for j in columns:
                sources.update(row[j].atoms(AppliedUndef))
    result = {}
    for block in _components(range(n), links):
        sources = set().union(*(inputs[j] for j in block))
        result.update({_GapAt(_NETWORK, j): sources for j in block})
    return result


def _rate_dependencies(states, rates, groups, network):
    """Structural Jacobian rows in the local coordinates of each Radau solve.

    The isolated expressions include every branch and algebraic intermediate,
    except for shared linear solves, which are represented by indexed reads.
    Other rate groups and sampled inputs are held fixed during trial stages.
    """
    indirect = _network_dependencies(*network) if network else {}
    result = []
    for indices in groups or (range(len(states)),):
        columns = {states[i]: j for j, i in enumerate(indices)}
        rows = []
        for i in indices:
            sources = rates[i].atoms(AppliedUndef)
            if indirect:
                for read in rates[i].atoms(_GapAt):
                    sources.update(indirect.get(read, ()))
            rows.append(tuple(sorted(columns[s]
                        for s in sources if s in columns)))
        # A shared current, for example, can couple every cell in a pack.
        # Keep the dense path without serializing n² redundant indices.
        result.append(None if rows and all(len(row) == len(rows)
                      for row in rows) else tuple(rows))
    return tuple(result)


@dataclass(frozen=True)
class _RatePlan:
    groups: tuple[tuple[int, ...], ...]
    strides: tuple[int, ...] = ()
    motion_stride: int = 1
    pulses: tuple[bool, ...] = ()
    output_strides: tuple[int, ...] = ()
    predict_shaft_reaction: bool = False
    dependencies: tuple[tuple[tuple[int, ...], ...] | None, ...] = ()


def _output_groups(outputs, plan, parameters):
    """Keep sensor expressions out of the plant's common-subexpression elimination.

    Otherwise adding a probe can change rounding in existing controller inputs.
    Sensor definitions follow the plant equations in the auxiliary list.
    """
    measured = {f"{name}_{key}" for name, _, kind, _ in _parameter_fields(parameters)
                if kind in sensors.SPECS for key in COMPONENTS[kind]["measurements"]}
    groups = {}
    for i, (var, expr) in enumerate(outputs.items()):
        stride = plan.output_strides[i] if plan.output_strides else 1
        name = var.func.__name__
        groups.setdefault((stride, name in measured), {})[name] = expr
    return groups


def _control_dependencies(controller, interface, outputs, network):
    """Writable parameters used by each observation pass at a fixed time and state."""
    targets = {f"{name}_{key}" for _, name, key in controller.targets}

    def dependencies(expressions):
        symbols = set().union(*(expr.free_symbols for expr in expressions))
        if _NETWORK in symbols:
            for entries in network:
                for term in entries:
                    symbols.update(term.free_symbols)
        return targets.intersection(symbol.name for symbol in symbols)

    # Frame loads enter the reaction and sensor calculations outside SymPy.
    loads = {f"{name}_{key}" for kind, name, key in controller.targets
             if kind in LOAD_FIELDS}
    return tuple(sorted(dependencies(interface) | loads)), tuple(sorted(dependencies(outputs)))


def _signal_domains(parameters, controller):
    """Identify scalar signal owners, bridge outputs and directly coupled domains."""
    domains, bridges, coupled, interfaces = {}, set(), set(), set()
    conductors = {"electrical": set(), "threePhase": set()}
    for name, _, kind, data in _parameter_fields(parameters):
        if kind == "Subsystem" or kind in FRAME_VARIABLES:
            continue
        pins = COMPONENTS[kind]["pinDomains"]
        domain = next(iter(pins.values()))
        signals = {
            f"{name}_{key}": domain for key in _component_keys(kind, data)}
        if kind in gas.FRAME_INPUTS:
            bridges.update(signals)
            coupled.update(pins.values())
        mechanical_bridge = kind in FLUID_MECHANICAL_BRIDGES
        if mechanical_bridge:
            for key in ("s", "v", "f", "phi", "w", "tau"):
                if f"{name}_{key}" in signals:
                    signals[f"{name}_{key}"] = pins["p"]
        heat_bridge = kind in FLUID_HEAT_PORTS and data._heat_connected
        if mechanical_bridge or heat_bridge:
            if getattr(data, "delaySteps", 0) or getattr(data, "timeConstant", 0):
                bridges.update(signals)
            else:
                coupled.update(pins.values())
        # Even a sampled bridge needs to exchange its inputs every base tick.
        motor = kind == "DCMotor" or kind in AC_MOTOR_MEASUREMENTS
        if kind in ("BatteryCell", "DCDCConverter") or (kind == "GasCombustor" and data._fuel_connected):
            coupled.update(pins.values())
        if kind in _HEAT_OUTPUTS or motor or kind in INTERFACES:
            bridges.update(signals)
        if kind in _HEAT_OUTPUTS:
            # The loss filter integrates the electrical power. With a lag or
            # delay the thermal solve can use its held output for one step.
            writable = controller and (kind, name, "tau") in controller.targets
            if not data.delaySteps and (not data.tau or writable):
                coupled.update((domain, "thermal"))
        if motor:
            if kind != "DCMotor" or not (data.delaySteps or data.timeConstant):
                coupled.update((domain, "rotational"))
            for key in ("w", "phi", "shaftSpeed", "tau"):
                signals[f"{name}_{key}"] = "rotational"
        if kind in INTERFACES:
            interfaces.add(domain)
            if not (data.delaySteps or data.timeConstant):
                coupled.update((domain, "multibody"))
        # Probes read existing signals and never couple integration clocks.
        if domain in conductors and kind not in sensors.SPECS:
            conductors[domain].update(data._electrical_nodes)
            domains.update(
                {f"u{node}": domain for node in data._electrical_nodes})
        domains.update(signals)
    # A floating/grounded star point alone does not couple the AC and scalar
    # electrical solvers. A shared live neutral or phase conductor does.
    if not conductors["electrical"].isdisjoint(conductors["threePhase"]):
        coupled.update(conductors)
    if "multibody" in coupled:
        # Mixed direct/sampled interfaces still share a single stage solve.
        coupled.update(interfaces)
    return domains, bridges, coupled


def _fast_drive_feedback(ports, interface, states, rates, steps, domains):
    """Find a DC drive whose winding dynamics and joint torque depend on each other."""
    windings = {state: rate.atoms(AppliedUndef)
                for state, rate, step in zip(states, rates, steps, strict=True)
                if step == 1 and domains[state] == "electrical"}
    width = 3 + len(ports)
    for i, (_, kind) in enumerate(ports.values()):
        if kind != "RotationalMultibodyInterface":
            continue
        speed, torque = interface[i * width + 1:i * width + 3]
        shaft = speed.atoms(AppliedUndef)
        for current in torque.atoms(AppliedUndef):
            if current in windings and not shaft.isdisjoint(windings[current]):
                return True
    return False


def _rate_plan(settings, parameters, states, rates, ports, interface, motors, outputs, clocks,
               controller=None, network=()):
    """Use the same integration groups for lambdified and generated equations."""
    def plan(indices, periods=(), **timing):
        dependencies = ()
        if states and settings.solver == "radau" and settings.simulation_mode == "cpp":
            dependencies = _rate_dependencies(states, rates, indices, network)
        return _RatePlan(indices, periods, dependencies=dependencies, **timing)

    groups = _rate_groups(states, rates, ports, interface, motors, outputs)
    strides = domain_strides(settings)
    if not any(s > 1 for s in strides.values()):
        return plan(groups)
    names, bridges, coupled = _signal_domains(parameters, controller)
    domains = {state: names.get(state.func.__name__) for state in states}
    for state, rate in zip(states, rates, strict=True):
        domain = domains[state]
        for source in rate.atoms(AppliedUndef):
            if domain == "thermal" and source.func.__name__.endswith("_filtered"):
                # The runtime averages the filter output over a thermal step.
                continue
            if domains[source] != domain:
                coupled.update((domain, domains[source]))
    for domain in coupled:
        strides.pop(domain, None)
    motion = strides.get("multibody", 1)

    def output_stride(var):
        key = var.func.__name__
        if key in bridges:
            return 1
        domain = names.get(key, "thermal" if _is_thermal(var) else None)
        return strides.get(domain, 1)

    output_steps = tuple(map(output_stride, outputs))
    steps = [strides.get(domains[state], 1) for state in states]
    # Keep the requested spatial stride. A winding with back EMF needs
    # an estimate of the shaft reaction between accepted body states.
    predict = motion > 1 and _fast_drive_feedback(
        ports, interface, states, rates, steps, domains)
    timing = dict(motion_stride=motion, output_strides=output_steps,
                  predict_shaft_reaction=predict)
    if not any(s > 1 for s in steps):
        return plan(groups, **timing)

    # Keep any independent motor winding group, splitting it only where
    # rates differ. Direct 3D interfaces always integrate group zero.
    parts = []
    if "multibody" in coupled and 1 not in steps:
        parts.append((1, ()))
    for step in sorted(set(steps)):
        for group in groups or (range(len(states)),):
            indices = tuple(i for i in group if steps[i] == step)
            if indices:
                parts.append((step, indices))
    periods, indices = zip(*parts)
    if len(parts) == 1:
        return plan((), periods, **timing)
    pulses = tuple(any(rates[i].has(*clocks, _NETWORK)
                   for i in group) for group in indices) if clocks else ()
    return plan(indices, periods, pulses=pulses, **timing)


def _required_nonzero(controller, equations, values, initial, expressions, ports, motors):
    """Catch lost constraints such as R*i = 0 simplifying to i = 0."""
    used = set().union(*(expr.free_symbols for expr in expressions))
    for _, name, key in controller.targets:
        symbol = sp.Symbol(f"{name}_{key}", real=True)
        if key not in {"R", "L", "C", "Ids"} or symbol in used or not values[symbol]:
            continue
        # Only recheck parameters that disappeared during elimination.
        try:
            _explicit(equations, {**values, symbol: sp.S.Zero},
                      initial, ports=ports, motors=motors)
        except NonExplicitSystemError:
            yield symbol.name

    # A switch can lose a voltage reference on opening, or the unique
    # current split on closing, even if only its control signal is writable.
    switches = {name for kind, name,
                _ in controller.targets if kind == "IdealClosingSwitch"}
    for name in sorted(switches):
        control = sp.Symbol(f"{name}_control", real=True)
        for state, key in ((0, "Goff"), (1, "Ron")):
            symbol = sp.Symbol(f"{name}_{key}", real=True)
            if symbol in used:
                continue
            try:
                _explicit(equations, {**values, control: sp.Integer(state), symbol: sp.S.Zero}, initial,
                          ports=ports, motors=motors)
            except NonExplicitSystemError:
                yield symbol.name


def _simulator_source(folder: Path, model, settings: SimulationSettings, signature: str,
                      controller: ControllerSpec | None = None) -> str:
    if hasattr(model, "isothermal_liquid"):
        # run.py also accepts settings edited directly in diagram.json.
        model.isothermal_liquid = settings.isothermal_liquid
    equations = model.generate()
    values, initial = _parameter_values(model.parameters, settings)
    ports = _interfaces(model.parameters)
    motors = _motor_specs(model.parameters)
    # Check rank at the actual operating parameters before symbolic elimination
    # can cancel a zero coefficient and hide an undetermined variable.
    _explicit(equations, values, initial, ports=ports,
              motors=motors, check_only=True)
    states, rates, outputs, start, fixed, drives, network, locks = _explicit(
        equations, values, initial, symbolic=True, ports=ports, motors=motors)
    if settings.domain_time_steps:
        # A constant lag cannot be bypassed. Eliminate the inactive branch
        # so it does not pull electrical states or PWM edges into thermal rates.
        switches = {sp.Symbol(name + "_tau", real=True) > 0: sp.true
                    for name, _, kind, data in _parameter_fields(model.parameters)
                    if kind in _HEAT_OUTPUTS and data.tau
                    and not (controller and (kind, name, "tau") in controller.targets)}
        rates = [rate.xreplace(switches) for rate in rates]
    time = sp.Symbol("t", real=True)
    state_names = [state.func.__name__ for state in states]
    namespaces, components, paths = _component_members(model.parameters)
    state_members = [_member(name, paths) for name in state_names]
    output_names = [var.func.__name__ for var in outputs]
    params = {key: sp.Symbol(_member(key.name, paths)) for key in values}
    params.update(
        {key: sp.Symbol(f"self._transfer[{i}]") for i, key in enumerate(ports)})

    def delay_members(time):
        return {key: sp.Symbol(f"self._delay_value({i}, {time})") for i, key in enumerate(drives)}

    stage = {**params, **_motor_members(motors, "t"), **delay_members("t"),
             **{state: sp.Symbol(f"y[{i}]") for i, state in enumerate(states)}}
    interface = _interface_values(ports, outputs, model.parameters)
    kernels = {} if settings.simulation_mode == "numba" else None
    cpp = settings.simulation_mode == "cpp"
    affine = {} if cpp else None
    interface_temps, interface_values = _numpy_code(
        interface, stage, kernels=kernels, name="_interface", stage=True, cpp=affine)
    delays = tuple(spec for spec, _ in drives.values())
    samples = [expr for _, expr in drives.values()]
    coefficients = [x for row in network for x in row]
    clocks = _pulses([*rates, *coefficients])
    output_pulses = {op.func.__name__ for op in _pulses(
        [*outputs.values(), *samples, *coefficients])}
    stage.update({op: sp.Symbol(f"levels[{i}]")
                 for i, op in enumerate(clocks)})
    slips, brakes = brake_inputs(states, rates)
    stage.update(
        {op: sp.Symbol(f"levels[{i - len(slips)}]") for i, op in enumerate(slips)})
    plan = _rate_plan(settings, model.parameters, states, rates, ports, interface, motors, outputs,
                      clocks, controller, network)
    rate_functions = []
    rate_sets = {"_rates": rates}
    rate_sets.update({f"_rates_{i}": [rates[j] for j in group]
                     for i, group in enumerate(plan.groups)})
    groups = {f"_rates_{i}": group for i, group in enumerate(plan.groups)} or {
        "_rates": ()}
    if settings.solver != "rk4":
        groups = {}
    cpp_steps = {}
    for name, equations_for_group in rate_sets.items():
        rate_functions.append((name, *_numpy_code(
            equations_for_group, stage, network, kernels=kernels, name=name, stage=True, cpp=affine,
            cpp_steps=cpp_steps, group=groups.get(name))))
    # Direct 3D coupling still calls the single-stage functions with live
    # reaction forces. Only independent scalar jobs use these RK4 entry points.
    steps = kernels if kernels is not None else cpp_steps
    rk4_groups = {name: group for name,
                  group in groups.items() if name in steps}
    varying = {name for name in rk4_groups if _varying_inputs(
        steps[name].inputs)}
    cpp_rk4 = {name: dict(n=step.size, count=len(step.inputs), varying=name in varying,
                          code=step.code, network=bool(step.setup))
               for name, step in cpp_steps.items()}
    members = {
        **params, **_motor_members(motors, "self.time"), **delay_members("self.time"), time: sp.Symbol("self.time"),
        **{state: sp.Symbol(member) for state, member in zip(states, state_members)},
    }
    frequency = _phasor_frequency(model.parameters)
    peaks = _peak_values(outputs) if frequency is not None else {}
    # A sampled motor can change its own feedback speed during the first pass.
    control_dependencies = None
    if cpp and controller and controller.targets and not motors:
        control_dependencies = _control_dependencies(
            controller, interface, outputs.values(), network)
    output_groups = []
    if not peaks:
        groups = _output_groups(outputs, plan, model.parameters)
        for (stride, measured), group in groups.items():
            kernel = f"_sensors_{stride}" if measured else f"_outputs_{stride}"
            expressions = group.values()
            if measured:
                # Reuse values just computed on this clock, including expensive
                # network results, without reading a held value from another rate.
                known = {expr: sp.Symbol(_member(name, paths))
                         for name, expr in groups.get((stride, False), {}).items() if not expr.is_number}
                expressions = [expr.xreplace(known) for expr in expressions]
            # Keep network solves and sensor groups (including moving averages)
            # intact. For pure scalar expressions, guard the invariant subset.
            repeat = None
            if control_dependencies and not network and not measured:
                commands = set(control_dependencies[1])
                indices = {i for i, expr in enumerate(expressions)
                           if not commands.isdisjoint(s.name for s in expr.free_symbols)}
                if len(indices) < len(group) and all(_scalar_expression(e.xreplace(members)) for e in expressions):
                    repeat = _RepeatedOutputs(indices, set())
            temps, formulas = _numpy_code(
                expressions, members, network, kernels=kernels, name=kernel, cpp=affine, repeat=repeat)
            targets = (_member(name, paths) for name in group)
            assignments = list(zip(targets, formulas, strict=True))
            if repeat is not None:
                # Shared temporaries must precede both sets of assignments.
                if repeat.indices:
                    output_groups.append((stride, kernel, False,
                                          [t for t in temps if t[0]
                                              in repeat.temps],
                                          [a for i, a in enumerate(assignments) if i in repeat.indices]))
                temps = [t for t in temps if t[0] not in repeat.temps]
                assignments = [a for i, a in enumerate(
                    assignments) if i not in repeat.indices]
            output_groups.append(
                (stride, kernel, repeat is not None, temps, assignments))
    delay_temps, inputs = _numpy_code(
        samples, members, network, kernels=kernels, name="_delay", cpp=affine)
    lock_temps, lock_speeds = _numpy_code(
        locks.values(), members) if locks else ([], [])
    expressions = (*rates, *outputs.values(), *samples, *coefficients)
    cpp_network, cpp_balances, cpp_response, cpp_products = [], {}, [], {}
    if cpp:
        from .cpp_networks import network_masks, network_products
        cpp_balances = network_masks((*expressions, *interface))
        cpp_products = network_products((*expressions, *interface))
        if ports:
            n = len(ports)
            cpp_response = _pattern(sp.ImmutableMatrix(
                n, 3 + n, interface[:n * (3 + n)])[:, 3:])
        if network and len(network[1]) > 1:
            matrix, rhs = network
            cpp_network = _pattern(
                sp.ImmutableMatrix(len(rhs), len(rhs), matrix))
    functions = {
        op.func.__name__ for expr in expressions for op in expr.atoms(sp.Function)}
    diode_functions = [name for func, name in ((_LimitedExp, "limited_exp"), (_InverseExp, "inverse_exp"),
                                               (_IdealDiodeGap, "ideal_diode_gap"),
                                               (_IdealDiodePair, "ideal_diode_pair"))
                       if any(expr.has(func) for expr in expressions)]
    if "_ZenerCurrent" in functions:
        diode_functions.append("zener_current")
    multibody = _multibody_parts(model.parameters)
    spatial = []
    if multibody:
        from .spatial_symbolic import equations as spatial_equations, source
        spatial = list(source(multibody, spatial_equations(multibody)))
    return render_module(
        "sympy_physical_simulator.py", folder=folder, signature=signature,
        cpp=cpp, cpp_network=cpp_network, cpp_balances=cpp_balances, cpp_affine=affine,
        cpp_response=cpp_response, cpp_products=cpp_products,
        multibody=multibody, spatial=spatial, gravity=settings.gravity,
        method=settings.solver, adaptive=_adaptive(settings),
        time_step=settings.time_step, end_time=settings.end_time, output_interval=settings.output_interval,
        controller=controller, controller_time_step=settings.controller_time_step,
        control_dependencies=control_dependencies,
        interface_temps=interface_temps, interface_values=interface_values,
        interface_coordinates=_interface_coordinates(
            ports, interface, states, values),
        brake_coordinates=brakes, load_torque="_LoadTorque" in functions,
        clutch_states=tuple(s.func.__name__ for s in locks), lock_temps=lock_temps, lock_speeds=lock_speeds,
        motor_specs=motors, plan=plan, rate_functions=rate_functions, kernels=kernels or {},
        power_windows=_power_windows(
            model.parameters, output_names, plan) if not peaks else (),
        rk4_groups=rk4_groups, steps=steps, varying=varying, cpp_rk4=cpp_rk4,
        required_nonzero=tuple(_required_nonzero(
            controller, equations, values, initial, expressions, ports, motors))
        if controller else (),
        pulse_names=tuple(tuple(arg.name if arg.is_Symbol else float(arg) for arg in op.args[1:])
                          for op in clocks),
        pulse_outputs="_Pulse" in output_pulses, comparator_input="_ComparatorInput" in output_pulses,
        triangle_outputs="_Triangle" in output_pulses,
        battery_cells=tuple(_battery_cells(model.parameters)),
        dc_input="_DCInput" in functions,
        battery_tables=_battery_tables(model.parameters),
        converter_tables=_converter_tables(model.parameters),
        engine_settings=_engines(model.parameters),
        mechanical_curves=_mechanical_curves(model.parameters),
        gear_settings=_gears(model.parameters) if {
            "_MeshBalance", "_GearTable", "_Synchronizer"} & functions else (),
        synchronizer="_Synchronizer" in functions,
        tire_load={"_TireLoad", "_ElasticTireLoad"} & functions,
        thyristor="_ThyristorRate" in functions, igbt="_IGBTCurrent" in functions,
        fet=bool({"_FetCurrent", "_GateJunction"} & functions), fet_balance="_FetGaps" in functions,
        switching="_SwitchingGaps" in functions,
        namespaces=namespaces, components=components,
        parameters=[(_member(p.name, paths), int(value) if p.name.endswith("_delaySteps") else float(value))
                    for p, value in values.items()],
        delays=delays, delay_temps=delay_temps, delay_inputs=inputs,
        radiation=any(expr.has(_RadiationTemperatures)
                      for expr in expressions),
        liquid=bool({"_LiquidFlow", "_LiquidBalance"} & functions),
        isothermal_liquid=repr(settings.isothermal_liquid),
        liquid_pressures=_liquid_pressures(model.parameters),
        gas_args=repr((settings.gas, _thermal_liquid_args(settings)))
        if {"_GasBranch", "_GasRates", "_GasFuel"} & functions else None,
        thermal_liquid_args=repr(_thermal_liquid_args(
            settings)) if "_TLStreams" in functions else None,
        two_phase_fluid=repr(
            settings.two_phase_fluid) if "_TPNetwork" in functions else None,
        fixed_zeros=tuple(p.name for p in fixed), diode_functions=diode_functions,
        states=list(zip(state_members, start.tolist())), state_names=tuple(state_names),
        output_names=tuple(output_names),
        physical_names=physical_names(_parameter_fields(model.parameters)),
        phasor_frequency=frequency, phasors=[
            (_member(name, paths), repr(value)) for name, value in peaks.items()],
        output_groups=output_groups,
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
    data = validate_diagram(load_diagram(folder))
    signature = project_signature(folder, diagram=data)
    settings = SimulationSettings(**data["settings"])
    with TemporaryDirectory(dir=folder) as staging:
        meshes = project_meshes(data, folder)
        if meshes or library_files(folder):
            # Referenced meshes and libraries may have changed since the last save.
            module = Path(staging) / module.name
            module.write_text(render_physical_module(
                data, project_name=folder.name, meshes=meshes), encoding="utf-8")
        model = runpy.run_path(str(module))["DiagramToSympyPhysical"]()
        source = _simulator_source(
            folder, model, settings, signature, controller_spec(data))
        temporary = Path(staging) / target.name
        temporary.write_bytes(source.encode("utf-8"))
        temporary.chmod(0o600)
        if signature != project_signature(folder):
            raise ValueError(tr("server.projectChanged"))
        temporary.replace(target)
    return target


def main():
    default = Path.cwd() if (
        Path.cwd() / "diagram.json").is_file() else _ROOT / "work/my_elec"
    parser = argparse.ArgumentParser(
        description=tr("server.solverDescription"))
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
