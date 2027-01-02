"""Map diagram signals to a project's discrete-time Python controller."""

from dataclasses import dataclass
from fractions import Fraction
from numbers import Real

import numpy as np

from ..blocks import generic_engine, liquid, magnetics, tire
from ..blocks.electrical import (
    HARD_STOPS, ZENER_LIMIT_KEYS, block_parameters, controller_body, electrical_model, physical_blocks, python_paths,
    validate_clutch, validate_comparator_voltages, validate_dc_losses, validate_gate_voltages, validate_parameter,
    validate_stop_bounds, validate_voltage_limits, validate_zener, write_parameter,
)
from ..codegen import load_script
from ..i18n import tr
from .controller_log import ControllerLog
from .pulse import PulsePattern
from .settings import controller_stride


@dataclass(frozen=True)
class ControllerSpec:
    reads: tuple[str, ...]
    writes: tuple[str, ...]
    defaults: tuple[float, ...]
    targets: tuple[tuple[str, str, str], ...]
    paths: dict[str, str]
    code: str = ""


def controller_spec(diagram: dict, *, include_empty=False) -> ControllerSpec | None:
    """Use the same argument and return order for generation and execution."""
    reads, writes, defaults, targets = [], [], [], []
    paths = {}
    attributes = python_paths(diagram)
    for block in physical_blocks(diagram):
        signals = block.get("controller", {})
        name, kind = block["name"], block["type"]
        path = attributes[name]
        for keys in signals.values():
            for key in keys:
                paths[f"{name}_{key}"] = f"{path}.{key}"
        reads.extend(f"{name}_{key}" for key in signals.get("read", []))
        if not signals.get("write"):
            continue
        parameters = block_parameters(block)
        for key in signals["write"]:
            writes.append(f"{name}_{key}")
            parameter = write_parameter(kind, key)
            defaults.append(float(parameters[parameter]))
            targets.append((kind, name, parameter))
    if not reads and not writes and not include_empty:
        return None
    # Only root signals are bare Python identifiers inside Controller.
    signals = {name for name in paths if "." not in name}
    for signal in signals:
        if signal.startswith("__") and "_Controller" + signal in signals:
            raise ValueError(tr("server.signalCollision", signal=signal))
    return ControllerSpec(tuple(reads), tuple(writes), tuple(defaults), tuple(targets), paths,
                          controller_body(diagram))


class ControllerRuntime:
    """Sample once per control tick, including time zero, outside integration stages."""

    def __init__(self, project, *, reads, targets, period, required_nonzero=(), two_phase_fluid="Water"):
        path = project / "controller.py"
        if path.is_symlink() or not path.is_file():
            raise ValueError(tr("server.controllerMissing"))
        controller = load_script(path).get("Controller")
        if not isinstance(controller, type) or not callable(getattr(controller, "step", None)):
            raise ValueError(tr("server.controllerClass"))
        self._step = controller().step
        self.log = ControllerLog()
        self.end_flag = False
        self._reads = reads
        self._targets = targets
        # Record the parameter actually written, including DC setpoints V and I.
        self.write_names = tuple(f"{name}_{key}" for _, name, key in targets)
        self._stop_bounds = {name for kind, name, key in targets
                             if kind in HARD_STOPS and key in ("lower", "upper")}
        self._clutches = {name for kind, name,
                          _ in targets if kind == "FrictionClutch"}
        self._tire_friction = {name for kind, name, key in targets
                               if kind in tire.ROTATIONAL and key in ("muStatic", "muSliding")}
        self._engines = {name for kind, name, key in targets
                         if kind == "GenericEngine" and key in ("idleSpeed", "redlineSpeed")}
        self._liquid_bounds = {(kind, name) for kind, name, key in targets
                               if key in liquid.BOUNDS.get(kind, ())}
        self._triangles = {name for kind, name, key in targets
                           if kind == "TriangleGenerator" and key in ("Vmin", "Vmax")}
        self._comparators = {name for kind, name, key in targets
                             if kind == "Comparator" and key in ("Vns", "Vref", "Vps")}
        self._dc_converters = {
            name for kind, name, key in targets if kind == "DCDCConverter" and key != "Vout"}
        self._thyristors = {name for kind, name, key in targets
                            if electrical_model(kind) == "Thyristor" and key in ("vRef", "VGT")}
        self._zeners = {name for kind, name, key in targets
                        if electrical_model(kind) == "ZenerDiode" and key in ZENER_LIMIT_KEYS}
        self._two_phase_fluid = two_phase_fluid
        self._cores = {name for kind, name, key in targets
                       if kind in magnetics.MODELS and key in ("L", "Lsat")}
        self._period = period
        self._required_nonzero = required_nonzero
        self._patterns = ()

    def set_grid(self, start, time_step, end_time):
        period = self._period if self._period is not None else time_step
        self._stride = controller_stride(time_step, period)
        duration = Fraction(str(end_time)) - Fraction(str(start))
        self._partial = bool(duration % Fraction(str(time_step)))

    def apply(self, simulator, index) -> bool:
        """Validate all writes before changing any parameter. Report whether outputs need updating."""
        self.changed = ()
        if index % self._stride or (self._partial and index == simulator.step_count):
            # Between control ticks only the carrier advances. No reads or step() calls.
            if not self._patterns:
                return False
            writes = self._patterns
        else:
            result = self._step(
                simulator.time, *(getattr(simulator, key) for key in self._reads))
            # Older and handwritten controllers may still return just the writes.
            values = result if isinstance(result, (tuple, list)) else (result,)
            if values and isinstance(values[0], dict):
                controller = values[0]
                # Older projects returned the log itself as the first value.
                if "log" in controller and "simulation" in controller:
                    log, simulation = controller["log"], controller["simulation"]
                    if not isinstance(log, dict) or not isinstance(simulation, dict):
                        raise ValueError(tr("server.controllerSections"))
                    flag = simulation.get("end_flag", False)
                    if not isinstance(flag, (bool, np.bool_)):
                        raise ValueError(tr("server.controllerEndFlag"))
                    self.end_flag = bool(flag)
                    self.log.update(log)
                else:
                    self.log.update(controller)
                values = values[1:]
            else:
                self.log.update(None)
                if not self._targets and result is None:
                    return False
            if len(values) != len(self._targets):
                raise ValueError(
                    tr("server.controllerOutputs", count=len(self._targets)))
            writes = tuple(
                zip(self._targets, self.write_names, values, strict=True))
            self._patterns = tuple(
                write for write in writes if isinstance(write[2], PulsePattern))
        updates = {}
        for (kind, name, key), member, value in writes:
            if isinstance(value, PulsePattern):
                value = value.value_at(simulator.time)
            if key == "control" and isinstance(value, (bool, np.bool_)):
                value = int(value)
            if isinstance(value, bool) or not isinstance(value, Real):
                raise ValueError(
                    tr("server.controllerValue", name=name, field=key))
            value = float(value)
            validate_parameter(kind, name, key, value,
                               two_phase_fluid=self._two_phase_fluid)
            if value != 0 and member in simulator.fixed_zeros:
                raise ValueError(
                    tr("server.controllerFixedZero", name=name, field=key))
            if getattr(simulator, member) != value:
                updates[member] = value
        # Validate the simultaneous command, including the switch's new
        # position when control and Ron or Goff change on the same tick.
        for name in self._stop_bounds:
            lower, upper = f"{name}_lower", f"{name}_upper"
            validate_stop_bounds(name, updates.get(lower, getattr(simulator, lower)),
                                 updates.get(upper, getattr(simulator, upper)))
        for name in self._clutches:
            members = (f"{name}_{key}" for key in (
                "tK", "tP", "tM", "unidirectional"))
            validate_clutch(
                name, *(updates.get(k, getattr(simulator, k)) for k in members))
        for name in self._tire_friction:
            members = (f"{name}_{key}" for key in ("muStatic", "muSliding"))
            tire.validate_friction(
                name, *(updates.get(k, getattr(simulator, k)) for k in members))
        for name in self._engines:
            if getattr(simulator, f"{name}_idleEnabled") and getattr(simulator, f"{name}_redlineEnabled"):
                members = (f"{name}_{key}" for key in (
                    "idleSpeed", "redlineSpeed"))
                generic_engine.validate_control(
                    name, *(updates.get(k, getattr(simulator, k)) for k in members))
        for kind, name in self._liquid_bounds:
            keys = (f"{name}_{key}" for key in liquid.BOUNDS[kind])
            liquid.validate_bounds(
                kind, name, *(updates.get(k, getattr(simulator, k)) for k in keys))
        for name in self._triangles:
            lower, upper = f"{name}_Vmin", f"{name}_Vmax"
            validate_voltage_limits(name, updates.get(lower, getattr(simulator, lower)),
                                    updates.get(upper, getattr(simulator, upper)))
        for name in self._comparators:
            voltages = (f"{name}_{key}" for key in ("Vns", "Vref", "Vps"))
            validate_comparator_voltages(
                name, *(updates.get(k, getattr(simulator, k)) for k in voltages))
        for name in self._dc_converters:
            keys = (f"{name}_{key}" for key in (
                "ratedPower", "efficiency", "fixedLoss"))
            validate_dc_losses(
                name, *(updates.get(k, getattr(simulator, k)) for k in keys))
        for name in self._zeners:
            members = (f"{name}_{key}" for key in ZENER_LIMIT_KEYS)
            validate_zener(name, *(updates.get(k, getattr(simulator, k))
                           for k in members))
        for name in self._thyristors:
            voltages = (f"{name}_{key}" for key in ("vRef", "VGT"))
            validate_gate_voltages(
                name, *(updates.get(k, getattr(simulator, k)) for k in voltages))
        for name in self._cores:
            fields = (f"{name}_{key}" for key in ("L", "Lsat"))
            magnetics.check_inductances(
                name, *(updates.get(k, getattr(simulator, k)) for k in fields))
        for member in self._required_nonzero:
            if updates.get(member, getattr(simulator, member)) != 0:
                continue
            name, key = member.rsplit("_", 1)
            if key in ("Ron", "Goff"):
                control = f"{name}_control"
                closed = updates.get(control, getattr(simulator, control)) == 1
                if closed != (key == "Ron"):
                    continue
            raise ValueError(
                tr("server.controllerSingular", name=name, field=key))
        for member, value in updates.items():
            setattr(simulator, member, value)
        self.changed = tuple(updates)
        return bool(updates)
