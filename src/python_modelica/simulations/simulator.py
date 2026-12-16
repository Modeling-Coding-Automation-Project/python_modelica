"""Fixed-step integration shared by models of any state dimension."""

from collections import deque
import math

import numpy as np

from ..i18n import tr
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


class PhysicalSimulator:
    """Map named model attributes to an ordered vector for the integration stages."""

    state_names: tuple[str, ...] = ()
    output_names: tuple[str, ...] = ()
    fixed_zeros: tuple[str, ...] = ()
    delays: tuple[tuple[str, int], ...] = ()

    def __init__(self, time_step: float, end_time: float, *, controller=None):
        self.variable_names = self.state_names + self.output_names
        self.time_step = float(time_step)
        self.end_time = float(end_time)
        self.time = 0.0
        self._controller = controller
        self._delays = [(target, StepDelay(steps)) for target, steps in self.delays]
        for target, delay in self._delays:
            setattr(self, target, delay.value)
        self._set_grid()
        self._sample()

    def _set_grid(self):
        self.step_count = count_steps(self.time, self.end_time, self.time_step)
        self._grid = self.time_step, self.end_time
        self._start = self.time
        self._index = 0
        if self._controller is not None:
            self._controller.set_grid(self._start, self.time_step, self.end_time)

    def _update_outputs(self):
        """Generated models with dependent variables override this method."""

    def _refresh(self):
        self._update_outputs()
        if not all(math.isfinite(getattr(self, name)) for name in self.variable_names):
            raise FloatingPointError(tr("server.nonfiniteResult"))

    def _sample(self):
        self._refresh()
        if self._controller is not None and self._controller.apply(self, self._index):
            # Record the algebraic response to the new inputs at this same time.
            self._refresh()

    def step(self) -> bool:
        """Advance one interval, including any final partial step, or return False."""
        if self._grid != (self.time_step, self.end_time):
            self._set_grid()
        if self._index >= self.step_count:
            return False
        if any(getattr(self, name) != 0 for name in self.fixed_zeros):
            raise ValueError(tr("server.regenerate"))
        index = self._index + 1
        next_time = self.end_time if index == self.step_count else self._start + index * self.time_step
        samples = self._delay_inputs() if self._delays else ()
        if self.state_names:
            y = np.array([getattr(self, name) for name in self.state_names], dtype=float)
            with np.errstate(over="raise", invalid="raise", divide="raise"):
                y = self._integrate(self._rates, self.time, y, next_time)
            for name, value in zip(self.state_names, y, strict=True):
                setattr(self, name, float(value))
        # Hold the old output throughout all integration stages. The input was
        # sampled at the start of the interval, after the controller's writes.
        for (target, delay), sample in zip(self._delays, samples, strict=True):
            delay.advance(sample)
            setattr(self, target, delay.value)
        self.time = next_time
        self._index = index
        self._sample()
        return True


def show_final(simulator: PhysicalSimulator) -> None:
    """Run a numerical model directly without writing an archive."""
    while simulator.step():
        pass
    print(f"time = {simulator.time:g} s")
    for name in simulator.variable_names:
        print(f"{name} = {getattr(simulator, name):.12g}")
