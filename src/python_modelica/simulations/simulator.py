"""Integration on the physical time grid for models of any state dimension."""

from collections import deque
from concurrent.futures import ThreadPoolExecutor, wait
from copy import copy, deepcopy
from dataclasses import dataclass, replace
from functools import cache
import math
from operator import attrgetter
import os

import numpy as np

from ..blocks.multibody import LOAD_FIELDS, QUATERNION, signal_keys
from ..i18n import tr
from .brakes import advance_braked
from .phasors import format_phasor
from .pulse import advance_pulsed, pulse_intervals
from .sampling import MovingAverage
from .settings import count_steps


def euler(rate, t, y, next_time):
    return y + (next_time - t) * rate(t, y)


def rk4(rate, t, y, next_time, start_args=(), mid_args=(), end_args=()):
    """Classical RK4 with optional stage inputs for generated numerical kernels."""
    h = next_time - t
    k1 = rate(t, y, *start_args)
    k2 = rate(t + h / 2, y + h * k1 / 2, *mid_args)
    k3 = rate(t + h / 2, y + h * k2 / 2, *mid_args)
    k4 = rate(next_time, y + h * k3, *end_args)
    return y + h * (k1 + 2 * k2 + 2 * k3 + k4) / 6


INTEGRATORS = {"euler": euler, "rk4": rk4}


@dataclass(frozen=True)
class AdaptiveIntegrator:
    """Advance one continuous interval between base ticks or switching events."""

    method: str
    max_step: float
    rtol: float
    atol: float
    native: object = None
    plan: object = None

    def with_dependencies(self, rows, gates=()):
        """Prepare once per integrated state layout, across ticks and events."""
        if not rows or (not gates and all(len(row) == len(rows) for row in rows)):
            return self
        return replace(self, plan=self.native.RadauPlan(tuple(map(tuple, rows)), gates))

    def __call__(self, rate, t, y, next_time, *, times=None, observe=None):
        if not y.size or t == next_time:
            return y
        if self.native is not None:
            try:
                state, values = self.native.integrate(self.method, rate, t, y, next_time,
                                                      self.max_step, self.rtol, self.atol, times, self.plan)
            except self.native.IntegrationError as error:
                raise ValueError(
                    tr("server.integrationFailed", method=self.method, error=str(error))) from error
            if observe is not None:
                observe(values)
            return state
        from scipy.integrate import solve_ivp

        # The endpoint is evaluated identically with or without logging.
        # Only accepted intervals can supply interpolants to the recorder.
        result = solve_ivp(rate, (t, next_time), y, method=self.method, t_eval=[next_time],
                           dense_output=observe is not None,
                           max_step=self.max_step, rtol=self.rtol, atol=self.atol)
        if not result.success:
            raise ValueError(tr("server.integrationFailed",
                             method=self.method, error=result.message))
        if observe is not None:
            observe(result.sol(times).T)
        return result.y[:, -1]


class StepDelay:
    """A sampled delay with zero prehistory, advanced once per base interval."""

    def __init__(self, steps: int):
        self.steps = steps
        self.history = deque()
        self.value = 0.0

    def advance(self, sample):
        # Grow lazily even for a delay longer than the entire simulation.
        if not math.isfinite(sample):
            raise FloatingPointError(tr("server.nonfiniteResult"))
        self.history.append(float(sample))
        if len(self.history) >= self.steps:
            self.value = self.history.popleft()


class SampledDrive:
    """Delay the accepted input, then solve the first-order lag for a held input."""

    def __init__(self, steps, time_constant):
        self.delay = StepDelay(steps) if steps else None
        self.tau = time_constant
        self.initial = self.target = self.sample = 0.

    def set_input(self, value):
        # Re-evaluating a controller at the same timestamp never consumes a tick.
        self.sample = float(value)
        if self.delay is None:
            self.target = self.sample

    def value(self, dt):
        if not self.tau:
            return self.target
        return self.initial + (self.initial - self.target) * math.expm1(-dt / self.tau)

    def motion(self, dt):
        """Exact displacement, speed and acceleration for a prescribed drive."""
        speed = self.value(dt)
        distance = self.target * dt + self.tau * (self.initial - speed)
        return distance, speed, (self.target - speed) / self.tau if self.tau else 0.

    def advance(self, dt):
        self.initial = self.value(dt)
        if self.delay is not None:
            self.delay.advance(self.sample)
            self.target = self.delay.value


class _RateWindow:
    """Inputs seen by a slow scalar solve over a number of base ticks."""

    def __init__(self, simulator, state):
        # Capture controller parameters at the left endpoint. A write at a
        # later tick must not act retroactively over the whole slow interval.
        self.view = copy(simulator)
        if simulator._controller and hasattr(simulator, "components"):
            self.view.components = deepcopy(simulator.components)
        self.initial = state
        self.state_sum = np.zeros_like(
            state) if simulator.rate_groups else None
        self.delayed = np.zeros(len(simulator._delays))
        self.impulse = np.zeros(len(simulator._motor_drives))
        self.speed = np.zeros_like(self.impulse)

    def add(self, simulator, state, dt):
        if self.state_sum is not None:
            self.state_sum += state * dt
        for i, line in enumerate(simulator._delays):
            self.delayed[i] += line.motion(dt)[0]
        for i, line in enumerate(simulator._motor_drives):
            self.impulse[i] += line.motion(dt)[0]
            self.speed[i] += simulator._motor_speed[i] * dt

    def inputs(self, end, indices):
        # External states (e.g. filtered heating power) are sampled and
        # averaged. The integrated group's own states start at their exact
        # accepted values, including any corrections from the spatial solve.
        duration = end - self.view.time
        state = self.initial
        if indices is not None:
            state = self.state_sum / duration
            state[indices] = self.initial[indices]
        if self.delayed.size:
            self.view._mean_delays = self.delayed / duration
        if self.impulse.size:
            self.view._motor_speed = self.speed / duration
            self.view._mean_torques = self.impulse / duration
        return self.view, state


@cache
def _workers():
    # Share workers across ticks and model instances. No threads are created
    # for a sequential run or a model without a separable boundary.
    return ThreadPoolExecutor(max_workers=8, thread_name_prefix="modelica")


class PhysicalSimulator:
    """Map named model attributes to an ordered vector for the integration stages."""

    state_names: tuple[str, ...] = ()
    output_names: tuple[str, ...] = ()
    physical_names: tuple[str, ...] | None = None
    # (frequency,) for triangles, (frequency, duty) for pulses,
    # (frequency, amplitude, reference) for comparators.
    # The slope of a triangle has a fixed duty of 0.5.
    pulse_names: tuple[tuple[str] | tuple[str, str | float]
                       | tuple[str, str, str], ...] = ()
    fixed_zeros: tuple[str, ...] = ()
    # (base steps, time constant in seconds)
    delays: tuple[tuple[int, float], ...] = ()
    brake_coordinates = ()
    clutch_states = ()
    motor_specs: tuple[tuple[str, int, float, float], ...] = ()
    power_windows: tuple[tuple[str, float, int], ...] = ()
    rate_groups: tuple[tuple[int, ...], ...] = ()
    _rate_dependencies = ()
    _group_integrators = None
    # Generated whole-step functions, or None per unsupported group.
    _rk4_steps = ()
    rate_strides: tuple[int, ...] = ()
    pulse_groups: tuple[bool, ...] = ()
    motion_stride: int = 1
    _predict_shaft_reaction = False
    _mean_torques = None
    _mean_delays = None
    output_interval: float | None = None
    phasor_frequency: float | None = None
    _mechanism = None
    _coupling = None
    _cpp = None
    _liquid_pressures = ()
    _battery_cells = ()
    _simulation_warning = None
    _signal_paths = None
    _control_dependencies = None

    def _spatial_inputs(self, time, state, count):
        """Split the joint table and gas inputs evaluated together."""
        values = self._interface_data(time, state)
        end = count * (3 + count)
        return values[:end].reshape(count, 3 + count), values[end:]

    def _init_multibody(self, parts, *, gravity, method, coefficients):
        from .multibody import MultibodySystem

        interfaces = [p for p in parts if p.get("interface")]
        drives = {}
        if interfaces:
            # Assemble loops and contacts at the actual 1D initial conditions.
            # An attached drive may prescribe both position and speed.
            state = [getattr(self, key) for key in self.state_names]
            table, _ = self._spatial_inputs(0., state, len(interfaces))
            for i, part in enumerate(interfaces):
                row = table[i]
                speed = row[1]
                p = part["parameters"]
                steps, tau = p.get("delaySteps", 0), p.get("timeConstant", 0.)
                if steps or tau:
                    drives[part["name"]] = SampledDrive(steps, tau)
                    # Prescribed drive, zero input history.
                    if row[3 + i] == 1:
                        speed = 0.
                part["initial"] = dict(
                    zip(part["initial"], (row[0], speed), strict=True))
        self._mechanism = MultibodySystem(parts, gravity, coefficients)
        self._mechanism.friction_step = self.time_step * self.motion_stride
        self._motion_method = method
        if interfaces or self._mechanism.gas_mounts:
            from .interfaces import CoupledMotion, SampledMotion
            names = [p["name"] for p in interfaces]
            self._coupling = (SampledMotion(self._mechanism, names, drives, self, table)
                              if drives else CoupledMotion(self._mechanism, names))
        self._loads = tuple(f"{p['name']}_{key}" for p in parts
                            for key in LOAD_FIELDS.get(p["type"], ()))
        for part in parts:
            if QUATERNION[0] in part["initial"] and not hasattr(type(self), part["name"] + "_qw"):
                self._bind_quaternion(part["name"])
        self.output_names += tuple(self._mechanism.sample(names_only=True))

    @classmethod
    def _bind_quaternion(cls, name):
        """Expose scalar recorder fields as views of the same live q value."""
        key = name + "_q"
        for index, field in enumerate(QUATERNION):
            def read(simulator, i=index):
                return getattr(simulator, key)[i]

            setattr(cls, f"{name}_{field}", property(read))

    @classmethod
    def _bind_component(cls, name, path, keys):
        """Let getattr/setattr use result keys without copying or synchronizing values."""
        component = attrgetter("components." + path)
        if "_signal_paths" not in vars(cls):
            cls._signal_paths = {}
        owner = ("components", *path.split("."))
        for key in signal_keys(keys):
            def write(simulator, value, field=key):
                setattr(component(simulator), field, value)

            read = attrgetter(f"components.{path}.{key}")
            setattr(cls, f"{name}_{key}", property(read, write))
            cls._signal_paths[f"{name}_{key}"] = owner, key

    def _prepare_outputs(self, names, columns=None):
        """Group public signal keys by owner, keeping synthetic properties live."""
        if self._cpp is None or self._cpp.module is None:
            return None
        layout = {}
        paths = self._signal_paths or {}
        for name in names:
            # A dot in a public key is not necessarily an attribute separator.
            owner, field = paths.get(name, ((), name))
            layout.setdefault(owner, {})[name] = field
        return self._cpp.module.prepare_outputs(layout, columns)

    def __init__(self, time_step: float, end_time: float, *, controller=None, multibody=None):
        self.time_step = float(time_step)
        self.end_time = float(end_time)
        self.time = 0.0
        self._controller = controller
        self._power_averages = [(key, stride, MovingAverage(duration, self.time_step * stride))
                                for key, duration, stride in self.power_windows]
        self._motor_drives = [SampledDrive(steps, tau)
                              for _, steps, tau, _ in self.motor_specs]
        self._motor_speed = [0.] * len(self.motor_specs)
        self._delays = [SampledDrive(steps, tau) for steps, tau in self.delays]
        if multibody is not None:
            self._init_multibody(**multibody)
        if self._cpp is not None:
            adaptive = isinstance(
                getattr(self, "_integrate", None), AdaptiveIntegrator)
            self._cpp.compile(
                self._mechanism, self._coupling, adaptive=adaptive)
            if not adaptive and self._coupling and not self._coupling.separate and self._mechanism.cpp:
                self._coupling.bind_integrator(self)
            if adaptive:
                # The generated class shares settings, never a project's native module.
                self._integrate = replace(
                    self._integrate, native=self._cpp.module)
                if self._mechanism is not None:
                    self._motion_method = self._integrate
        self._groups = tuple(self._independent_groups())
        method = getattr(self, "_integrate", None)
        if isinstance(method, AdaptiveIntegrator) and method.native is not None and method.method == "Radau":
            self._prepare_radau(method)
        # Run one solve on the caller thread. Additional groups can use workers.
        jobs = len(self._groups) + int(self._mechanism is not None)
        self._parallel = jobs > 1 and os.environ.get(
            "PYTHON_MODELICA_PARALLEL") == "1"
        # Internal states and Read-only measurements remain live for the
        # controller and numerical checks without allocating log columns.
        writes = controller.write_names if controller is not None else ()
        self._computed_names = self.state_names + self.output_names + writes
        self._check_outputs = self._prepare_outputs(self._computed_names)
        if self.physical_names is None:
            self.variable_names = self._computed_names
        else:
            # Direct DAE solves may omit reconstructed port variables.
            available = set(self.state_names + self.output_names)
            self.variable_names = tuple(
                key for key in self.physical_names if key in available) + writes
        self._set_grid()
        self._sample()

    def _motor_torque(self, index, t):
        if self._mean_torques is not None:
            return self._mean_torques[index]
        return self._motor_drives[index].value(t - self.time)

    def _delay_value(self, index, t):
        if self._mean_delays is not None:
            return self._mean_delays[index]
        return self._delays[index].value(t - self.time)

    def _set_grid(self):
        self.step_count = count_steps(self.time, self.end_time, self.time_step)
        self._grid = self.time_step, self.end_time
        self._start = self.time
        self._index = 0
        self._windows = {}
        self._motion_time = self.time
        self._load_integrals = {}
        if self._controller is not None:
            self._controller.set_grid(
                self._start, self.time_step, self.end_time)

    def _update_outputs(self, *, repeat=False):
        """Generated models with dependent variables override this method."""

    def _average_powers(self, *, commit):
        for key, stride, average in self._power_averages:
            if self._output_due(stride):
                setattr(self, key, average.sample(
                    self.time, getattr(self, key), commit=commit))

    def _pulse_values(self):
        return [tuple(getattr(self, key) if isinstance(key, str) else key for key in names)
                for names in self.pulse_names]

    def _refresh(self, *, control=False, previous=None):
        if self.phasor_frequency is not None:
            # Immutable phasors have already been assigned by the generated model.
            if self._index == 0 and not all(math.isfinite(abs(getattr(self, name))) for name in self.output_names):
                raise FloatingPointError(tr("server.nonfiniteResult"))
            return
        motion = self._mechanism is not None and self._motion_time == self.time
        predict = self._predict_shaft_reaction and not motion
        repeat = False
        if control and self._control_dependencies is not None:
            ports, outputs = self._control_dependencies
            changed = self._controller.changed
            # A projection can alter joint velocities even with identical inputs.
            # A new coupling solution can change any transfer-dependent output.
            if ports.isdisjoint(changed):
                motion = motion and bool(
                    self._coupling and self._coupling.projected)
                predict = False
            if not (motion or predict) and outputs.isdisjoint(changed):
                # Controller writes were validated before being committed.
                return
            repeat = not (motion or predict)
        sample = None
        if motion:
            if self._coupling:
                sample = self._coupling.sample(self, previous=previous)
            # Sensors also use the newly solved accelerations and reactions.
            if sample is None or sample is not previous or self._mechanism.sensors:
                for name, value in self._mechanism.observations(self, sample=sample).items():
                    setattr(self, name, value)
        elif predict:
            # The controller and the fast-side torque outputs must see the
            # same predicted reaction as the next winding integration.
            self._coupling.sample_inputs(self)
        if repeat:
            self._update_outputs(repeat=True)
        else:
            self._update_outputs()
        if self._liquid_pressures and self._simulation_warning is None:
            # Check converged pressures, never the trial values visited by
            # the nonlinear solver or an interpolated logging sample.
            lowest = min(getattr(self, key) for key in self._liquid_pressures)
            self._simulation_warning = self._liquid.check_pressure(lowest)
        if self.motor_specs:
            speeds = [getattr(self, name + "_w")
                      for name, *_ in self.motor_specs]
            if speeds != self._motor_speed:
                self._motor_speed = speeds
                self._update_outputs()
        self._average_powers(commit=True)
        finite = (self._check_outputs(self) if self._check_outputs is not None
                  else all(math.isfinite(getattr(self, name)) for name in self._computed_names))
        if not finite:
            raise FloatingPointError(tr("server.nonfiniteResult"))
        return sample

    def _sample(self):
        sample = self._refresh()
        if self._controller is not None and self._controller.apply(self, self._index):
            # Record the algebraic response to the new inputs at this same time.
            self._refresh(control=True, previous=sample)
        if self.clutch_states:
            # Use the new clutch commands before capturing a small residual
            # slip. Update both shafts from the same pre-engagement velocities.
            changed = False
            for name, speed in zip(self.clutch_states, self._clutch_speeds(), strict=True):
                if getattr(self, name) != speed:
                    setattr(self, name, float(speed))
                    changed = True
            if changed:
                self._refresh()
        # Check only accepted simulation ticks. An RK stage or an interpolated
        # waveform sample must never terminate the simulation.
        if self._controller is not None and self._controller.end_flag:
            # Keep the final writes and log even when this tick is off the output grid.
            self.step_count = self._index
        for name in self._battery_cells:
            if (getattr(self, name + "_soc") <= getattr(self, name + "_socMin")
                    and getattr(self, name + "_i", 0) < 0):
                self.step_count = self._index
                self._simulation_warning = tr("server.batteryCutoff")
                break
        if self._coupling and self._motion_time != self.time and not self._predict_shaft_reaction:
            self._coupling.sample_inputs(self)
        for (name, _, _, k), drive in zip(self.motor_specs, self._motor_drives, strict=True):
            drive.set_input(getattr(self, name + "_k", k)
                            * getattr(self, name + "_i"))

    @property
    def next_time(self):
        index = self._index + 1
        return self.end_time if index >= self.step_count else self._start + index * self.time_step

    def step(self, *, samples=None) -> bool:
        """Advance one interval, including any final partial step, or return False."""
        if self._grid != (self.time_step, self.end_time):
            self._set_grid()
        if self._index >= self.step_count:
            return False
        if any(getattr(self, name) != 0 for name in self.fixed_zeros):
            raise ValueError(tr("server.regenerate"))
        next_time = self.next_time
        if self._delays:
            for line, sample in zip(self._delays, self._delay_inputs(), strict=True):
                line.set_input(sample)
        self._advance(next_time, samples)
        if samples is not None:
            samples.record()
        for drive in self._motor_drives:
            drive.advance(next_time - self.time)
        # Commit history once, regardless of how many trial stages were used.
        for line in self._delays:
            line.advance(next_time - self.time)
        self.time = next_time
        self._index += 1
        self._sample()
        return True

    def _prepare_radau(self, method):
        if self._rate_dependencies:
            self._group_integrators = {
                i: method.with_dependencies(self._rate_dependencies[i]) for _, _, i, _ in self._groups
            }
        if self._mechanism is not None:
            from .motion_sparsity import motion_dependencies

            # Direct interfaces advance group 0 and the independent spatial
            # coordinates together. Sampled drives advance motion separately.
            count = 0
            if self._coupling and not self._coupling.separate:
                count = len(
                    self.rate_groups[0] if self.rate_groups else self.state_names)
            gates = []
            rows = motion_dependencies(
                self._mechanism, self._coupling, count, gates=gates)
            self._motion_method = method.with_dependencies(rows, gates)

    def _independent_groups(self):
        coupling = self._coupling
        groups = self.rate_groups or (tuple(range(len(self.state_names))),)
        for i, indices in enumerate(groups):
            if coupling and not coupling.separate and i == 0:
                continue  # Integrated with the direct interfaces.
            if not indices or (coupling and coupling.separate and coupling.returned.issuperset(indices)):
                continue
            keys = tuple(self.state_names[j] for j in indices)
            stride = self.rate_strides[i] if self.rate_strides else 1
            speeds = []
            if coupling and coupling.separate and (
                    stride == self.motion_stride or (stride == 1 and self._predict_shaft_reaction)):
                speeds = [k for k, j in enumerate(
                    indices) if j in coupling.returned_speeds]
            yield (keys, list(indices) if self.rate_groups else None, i, speeds)

    def _scalar_step(self, y, end, group, samples):
        _, indices, i, speeds = group
        pulses = self._pulse_values(
        ) if not self.pulse_groups or self.pulse_groups[i] else ()
        # Each group owns its trial state. Never write into another job's snapshot.
        full = None
        if indices is not None:
            full, y = y.copy(), y[indices]
        if not speeds and samples is None and self._rk4_steps and (step := self._rk4_steps[i]):
            with np.errstate(over="raise", invalid="raise", divide="raise"):
                if not pulses:
                    return step(self, self.time, y, end, full)
                for start, stop, levels_at in pulse_intervals(self.time, end, pulses):
                    y = step(self, start, y, stop, full, levels_at)
                return y
        if indices is None and not speeds:
            rate = self._rates
        else:
            evaluate = self._rates if indices is None else getattr(
                self, f"_rates_{i}")
            acceleration = None

            def rate(t, stage, levels=()):
                nonlocal acceleration
                if indices is not None:
                    full[indices] = stage
                    stage = full
                result = evaluate(t, stage, levels)
                if speeds:
                    # The measured or predicted shaft reaction applies at
                    # the start of this scalar step. Hold that acceleration
                    # through its stages until the next feedback sample.
                    if acceleration is None:
                        acceleration = result[speeds]
                    else:
                        result[speeds] = acceleration
                return result

        integrate = self._group_integrators[i] if self._group_integrators else self._integrate
        if samples is not None:
            integrate = samples.scalar(integrate, indices)
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            if self.brake_coordinates:
                return advance_braked(integrate, rate, self.time, y, end, pulses, self, indices)
            if pulses:
                return advance_pulsed(integrate, rate, self.time, y, end, pulses)
            return integrate(rate, self.time, y, end)

    def _due(self, stride):
        return (self._index + 1) % stride == 0 or self._index + 1 == self.step_count

    def _output_due(self, stride):
        """Only refresh slow outputs at accepted ticks, never on a logging view."""
        return (stride == 1 or self._index == self.step_count
                or (self._index % stride == 0 and self.time == self._start + self._index * self.time_step))

    def _scalar_jobs(self, end, samples):
        if not self._groups:
            return []
        state = np.array([getattr(self, key)
                         for key in self.state_names], dtype=float)
        jobs = []
        for group in self._groups:
            _, indices, i, _ = group
            stride = self.rate_strides[i] if self.rate_strides else 1
            if stride == 1:
                jobs.append((self, state, group, samples))
                continue
            if i not in self._windows:
                self._windows[i] = _RateWindow(self, state)
            window = self._windows[i]
            window.add(self, state, end - self.time)
            if self._due(stride):
                del self._windows[i]
                view, initial = window.inputs(end, indices)
                jobs.append((view, initial, group, None))
        return jobs

    def _advance_motion(self, end, samples, due):
        if self.motion_stride == 1:
            if self._coupling:
                self._coupling.step(self, end, samples)
            else:
                loads = {key: getattr(self, key) for key in self._loads}
                method = self._motion_method if samples is None else samples.spatial(
                    self._motion_method)
                self._mechanism.step(end - self.time, method, loads)
        else:
            dt = end - self.time
            for key in self._loads:
                self._load_integrals[key] = self._load_integrals.get(
                    key, 0.) + getattr(self, key) * dt
            duration = end - self._motion_time if due else None
            loads = {key: value / duration for key,
                     value in self._load_integrals.items()} if duration else {}
            if self._coupling:
                self._coupling.accumulate(
                    dt, duration, self._motion_method, loads)
            elif duration:
                self._mechanism.step(duration, self._motion_method, loads)
            if duration is None:
                return
            self._load_integrals.clear()
        self._motion_time = end

    def _advance(self, end, samples):
        # Each job reads the same start-of-step state. No controller writes
        # or delay updates may race with a trial stage, even on solver failure.
        active = self._scalar_jobs(end, samples)
        motion_due = self._mechanism is not None and self._due(
            self.motion_stride)
        jobs = []
        try:
            if self._parallel:
                # Between spatial solves the caller only accumulates inputs
                # and advances delays, so keep one scalar solve here as well.
                background = active if motion_due else active[:-1]
                for view, y, group, log in background:
                    jobs.append(_workers().submit(
                        view._scalar_step, y, end, group, log))
            if self._mechanism is not None:
                self._advance_motion(end, samples, motion_due)
            results = [view._scalar_step(y, end, group, log)
                       for view, y, group, log in active[len(jobs):]]
        finally:
            if jobs:
                wait(jobs)
        values = [job.result() for job in jobs] + results
        for (_, _, group, _), result in zip(active, values, strict=True):
            keys, _, _, _ = group
            for key, value in zip(keys, result, strict=True):
                setattr(self, key, float(value))
        if self._coupling and self._coupling.separate and self._motion_time == end:
            self._coupling.return_motion(self, end)


def show_final(simulator: PhysicalSimulator) -> None:
    """Run a numerical model directly without writing an archive."""
    while simulator.step():
        pass
    print(f"time = {simulator.time:g} s")
    for name in simulator.variable_names:
        value = getattr(simulator, name)
        text = format_phasor(
            value) if simulator.phasor_frequency is not None else f"{value:.12g}"
        print(f"{name} = {text}")
