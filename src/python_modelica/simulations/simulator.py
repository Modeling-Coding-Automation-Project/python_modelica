"""Integration on the physical time grid for models of any state dimension."""

from collections import deque
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass
from functools import cache
import math
from operator import attrgetter
import os

import numpy as np

from ..blocks.multibody import QUATERNION, signal_keys
from ..i18n import tr
from .phasors import format_phasor
from .pulse import advance_pulsed
from .settings import count_steps


def euler(rate, t, y, next_time):
    return y + (next_time - t) * rate(t, y)


def rk4(rate, t, y, next_time):
    h = next_time - t
    k1 = rate(t, y)
    k2 = rate(t + h / 2, y + h * k1 / 2)
    k3 = rate(t + h / 2, y + h * k2 / 2)
    k4 = rate(next_time, y + h * k3)
    return y + h * (k1 + 2 * k2 + 2 * k3 + k4) / 6


INTEGRATORS = {"euler": euler, "rk4": rk4}


@dataclass(frozen=True)
class AdaptiveIntegrator:
    """Advance one continuous interval between base ticks or switching events."""

    method: str
    max_step: float
    rtol: float
    atol: float

    def __call__(self, rate, t, y, next_time, *, observe=None):
        from scipy.integrate import solve_ivp

        if not y.size or t == next_time:
            return y
        # The endpoint is evaluated identically with or without logging.
        # Only accepted intervals can supply interpolants to the recorder.
        result = solve_ivp(rate, (t, next_time), y, method=self.method, t_eval=[next_time],
                           dense_output=observe is not None,
                           max_step=self.max_step, rtol=self.rtol, atol=self.atol)
        if not result.success:
            raise ValueError(tr("server.integrationFailed", method=self.method, error=result.message))
        if observe is not None:
            observe(result.sol)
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


@cache
def _workers():
    # Share workers across ticks and model instances. No threads are created
    # for a sequential run or a model without a separable boundary.
    return ThreadPoolExecutor(max_workers=2, thread_name_prefix="modelica")


class PhysicalSimulator:
    """Map named model attributes to an ordered vector for the integration stages."""

    state_names: tuple[str, ...] = ()
    output_names: tuple[str, ...] = ()
    # (frequency,) for triangles, (frequency, duty) for pulses,
    # (frequency, amplitude, reference) for comparators.
    # The slope of a triangle has a fixed duty of 0.5.
    pulse_names: tuple[tuple[str] | tuple[str, str | float] | tuple[str, str, str], ...] = ()
    fixed_zeros: tuple[str, ...] = ()
    delays: tuple[tuple[str, int], ...] = ()
    motor_specs: tuple[tuple[str, int, float, float], ...] = ()
    rate_groups: tuple[tuple[int, ...], ...] = ()
    output_interval: float | None = None
    phasor_frequency: float | None = None
    _mechanism = None
    _coupling = None

    def _init_multibody(self, parts, *, gravity, method, coefficients):
        from .multibody import MultibodySystem

        interfaces = [p for p in parts if p.get("interface")]
        if interfaces:
            # Assemble loops and contacts at the actual 1D initial conditions.
            # An attached drive may prescribe both position and speed.
            state = [getattr(self, key) for key in self.state_names]
            table = self._interface_data(0., state).reshape(len(interfaces), -1)
            drives = {}
            for i, part in enumerate(interfaces):
                row = table[i]
                speed = row[1]
                p = part["parameters"]
                steps, tau = p.get("delaySteps", 0), p.get("timeConstant", 0.)
                if steps or tau:
                    drives[part["name"]] = SampledDrive(steps, tau)
                    if row[3 + i] == 1:  # Prescribed drive, zero input history.
                        speed = 0.
                part["initial"] = dict(zip(part["initial"], (row[0], speed), strict=True))
        self._mechanism = MultibodySystem(parts, gravity, coefficients)
        self._motion_method = method
        if interfaces:
            from .interfaces import CoupledMotion, SampledMotion
            names = [p["name"] for p in interfaces]
            self._coupling = (SampledMotion(self._mechanism, names, drives, self, table)
                              if drives else CoupledMotion(self._mechanism, names))
        self._loads = tuple(f"{p['name']}_{key}" for p in parts
                            if p["type"] in ("WorldForce", "WorldTorque") for key in p["parameters"])
        for part in parts:
            if QUATERNION[0] in part["initial"] and not hasattr(type(self), part["name"] + "_qw"):
                self._bind_quaternion(part["name"])
        self.output_names += tuple(self._mechanism.sample())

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
        for key in signal_keys(keys):
            def write(simulator, value, field=key):
                setattr(component(simulator), field, value)

            read = attrgetter(f"components.{path}.{key}")
            setattr(cls, f"{name}_{key}", property(read, write))

    def __init__(self, time_step: float, end_time: float, *, controller=None, multibody=None):
        self.time_step = float(time_step)
        self.end_time = float(end_time)
        self.time = 0.0
        self._controller = controller
        self._motor_drives = [SampledDrive(steps, tau) for _, steps, tau, _ in self.motor_specs]
        self._motor_speed = [0.] * len(self.motor_specs)
        self._delays = [(target, StepDelay(steps)) for target, steps in self.delays]
        for target, delay in self._delays:
            setattr(self, target, delay.value)
        if multibody is not None:
            self._init_multibody(**multibody)
        self._groups = tuple(self._independent_groups())
        # Run one solve on the caller thread. Additional groups can use workers.
        jobs = len(self._groups) + int(self._coupling is not None)
        self._parallel = jobs > 1 and os.environ.get("PYTHON_MODELICA_PARALLEL") == "1"
        self.variable_names = self.state_names + self.output_names
        if controller is not None:
            # The runner samples these live values after each control update.
            self.variable_names += controller.write_names
        self._set_grid()
        self._sample()

    def _motor_torque(self, index, t):
        return self._motor_drives[index].value(t - self.time)

    def _set_grid(self):
        self.step_count = count_steps(self.time, self.end_time, self.time_step)
        self._grid = self.time_step, self.end_time
        self._start = self.time
        self._index = 0
        if self._controller is not None:
            self._controller.set_grid(self._start, self.time_step, self.end_time)

    def _update_outputs(self):
        """Generated models with dependent variables override this method."""

    def _pulse_values(self):
        return [tuple(getattr(self, key) if isinstance(key, str) else key for key in names)
                for names in self.pulse_names]

    def _refresh(self):
        if self.phasor_frequency is not None:
            # Immutable phasors have already been assigned by the generated model.
            if self._index == 0 and not all(math.isfinite(abs(getattr(self, name))) for name in self.output_names):
                raise FloatingPointError(tr("server.nonfiniteResult"))
            return
        if self._coupling:
            self._coupling.sample(self)
        if self._mechanism is not None:
            for name, value in self._mechanism.observations().items():
                setattr(self, name, value)
        self._update_outputs()
        if self.motor_specs:
            speeds = [getattr(self, name + "_w") for name, *_ in self.motor_specs]
            if speeds != self._motor_speed:
                self._motor_speed = speeds
                self._update_outputs()
        if not all(math.isfinite(getattr(self, name)) for name in self.variable_names):
            raise FloatingPointError(tr("server.nonfiniteResult"))

    def _sample(self):
        self._refresh()
        if self._controller is not None and self._controller.apply(self, self._index):
            # Record the algebraic response to the new inputs at this same time.
            self._refresh()
        for (name, _, _, k), drive in zip(self.motor_specs, self._motor_drives, strict=True):
            drive.set_input(getattr(self, name + "_k", k) * getattr(self, name + "_i"))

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
        delay_inputs = self._delay_inputs() if self._delays else ()
        self._advance(next_time, samples)
        if samples is not None:
            samples.record()
        for drive in self._motor_drives:
            drive.advance(next_time - self.time)
        # Hold the old output throughout all integration stages. The input was
        # sampled at the start of the interval, after the controller's writes.
        for (target, delay), sample in zip(self._delays, delay_inputs, strict=True):
            delay.advance(sample)
            setattr(self, target, delay.value)
        self.time = next_time
        self._index += 1
        self._sample()
        return True

    def _independent_groups(self):
        coupling = self._coupling
        groups = self.rate_groups or (tuple(range(len(self.state_names))),)
        for i, indices in enumerate(groups):
            if coupling and not coupling.separate and i == 0:
                continue  # Integrated with the direct interfaces.
            if not indices or (coupling and coupling.separate and coupling.returned.issuperset(indices)):
                continue
            keys = tuple(self.state_names[j] for j in indices)
            yield (keys, list(indices) if self.rate_groups else None, i)

    def _scalar_step(self, y, end, group, samples):
        _, indices, i = group
        if indices is None:
            rate = self._rates
        else:
            evaluate = getattr(self, f"_rates_{i}")
            full = y.copy()

            def rate(t, stage, levels=()):
                full[indices] = stage
                return evaluate(t, full, levels)

            y = y[indices]
        integrate = self._integrate
        if samples is not None:
            integrate = samples.scalar(integrate, indices)
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            pulses = self._pulse_values()
            if pulses:
                return advance_pulsed(integrate, rate, self.time, y, end, pulses)
            return integrate(rate, self.time, y, end)

    def _advance(self, end, samples):
        # Each job reads the same start-of-step state. No controller writes
        # or delay updates may race with a trial stage, even on solver failure.
        if self._groups:
            y = np.array([getattr(self, key) for key in self.state_names], dtype=float)
        jobs = []
        if self._parallel:
            background = self._groups if self._coupling else self._groups[:-1]
            jobs = [_workers().submit(self._scalar_step, y, end, group, samples) for group in background]
        try:
            if self._coupling:
                self._coupling.step(self, end, samples)
            elif self._mechanism is not None:
                loads = {key: getattr(self, key) for key in self._loads}
                method = self._motion_method if samples is None else samples.spatial(self._motion_method)
                self._mechanism.step(end - self.time, method, loads)
            results = [self._scalar_step(y, end, group, samples) for group in self._groups[len(jobs):]]
        finally:
            if jobs:
                wait(jobs)
        values = [job.result() for job in jobs] + results
        for (keys, _, _), group in zip(self._groups, values, strict=True):
            for key, value in zip(keys, group, strict=True):
                setattr(self, key, float(value))
        if self._coupling and self._coupling.separate:
            self._coupling.return_motion(self, end)


def show_final(simulator: PhysicalSimulator) -> None:
    """Run a numerical model directly without writing an archive."""
    while simulator.step():
        pass
    print(f"time = {simulator.time:g} s")
    for name in simulator.variable_names:
        value = getattr(simulator, name)
        text = format_phasor(value) if simulator.phasor_frequency is not None else f"{value:.12g}"
        print(f"{name} = {text}")
