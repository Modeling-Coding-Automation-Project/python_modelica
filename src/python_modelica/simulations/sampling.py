"""Sampled measurements and read-only observations inside physical steps."""

from collections import deque
from copy import copy, deepcopy

import numpy as np

from ..i18n import tr


class MovingAverage:
    """Trailing mean of sampled values, weighted by the duration of each tick.

    Each sample covers the interval ending at its timestamp. Count the initial
    sample as one tick so a window of N ticks averages the last N values,
    including the current one. Clip the oldest interval for fractional windows.
    """

    def __init__(self, duration, period):
        self.duration = duration
        self.start = -period
        self.history = deque()
        self.integral = 0.

    def sample(self, time, value, *, commit):
        history = self.history
        start = max(self.start, time - self.duration)
        previous = history[-1][0] if history else self.start
        if previous <= start:
            # No overlap, including windows shorter than one sample.
            if commit:
                history.clear()
                history.append((time, value))
                self.start = start
                self.integral = (time - start) * value
            return value

        area = self.integral
        if previous == time:
            # The controller changed the instantaneous response at this tick.
            last_start = history[-2][0] if len(history) > 1 else self.start
            area += (time - last_start) * (value - history[-1][1])
            if commit:
                history[-1] = (time, value)
        else:
            cursor = self.start
            expired = 0
            for end, old in history:
                if cursor >= start:
                    break
                area -= (min(start, end) - cursor) * old
                if end <= start:
                    expired += 1
                cursor = end
            area += (time - previous) * value
            if commit:
                for _ in range(expired):
                    history.popleft()
                history.append((time, value))
        if commit:
            self.start = start
            self.integral = area
        return area / (time - start)


class IntervalSamples:
    """Collect scalar and spatial solutions on the same interior logging grid.

    Integrators may split at different pulse edges, contact limits, or run in
    parallel. Each writes only its own state columns. No interpolated point
    becomes an integration boundary or a controller/drive update.
    """

    def __init__(self, simulator, times, variables):
        self.times = times
        self.variables = variables
        self.start = simulator.time
        self.view = view = copy(simulator)
        # Generated attribute setters also write into the subsystem tree.
        if hasattr(view, "components"):
            view.components = deepcopy(simulator.components)
        if view.motor_specs:
            # Filter time is relative to the real left boundary, even when
            # the output equations evaluate a different observation time.
            view._motor_torque = simulator._motor_torque
        if view.delays:
            view._delay_value = simulator._delay_value
        initial = [getattr(view, name) for name in view.state_names]
        self.states = np.tile(np.asarray(
            initial, dtype=float), (len(times), 1))
        if view._mechanism is not None:
            system = view._mechanism = copy(simulator._mechanism)
            system.state = copy(system.state)
            self.motions = np.tile(system.state.y, (len(times), 1))
            self.cuts = [copy(joint) for joint in system.cuts]
        if view._coupling is not None:
            boundary = view._coupling = copy(simulator._coupling)
            boundary.system = view._mechanism
            if hasattr(boundary, "drives"):
                boundary.origin = boundary.origin.copy()
                boundary.drives = {i: copy(line)
                                   for i, line in boundary.drives.items()}

    @staticmethod
    def _collect(method, times, store):
        def advance(rate, start, state, end):
            lo, hi = times.searchsorted([start, end], side="right")
            if lo == hi:
                return method(rate, start, state, end)

            def observe(values):
                store(slice(lo, hi), values)

            return method(rate, start, state, end, times=times[lo:hi], observe=observe)

        return advance

    def scalar(self, method, indices):
        def store(rows, values):
            self.states[rows, slice(
                None) if indices is None else indices] = values

        return self._collect(method, self.times, store)

    def spatial(self, method):
        # The standalone multibody integrator uses local interval time.
        def store(rows, values):
            self.motions[rows] = values

        return self._collect(method, self.times - self.start, store)

    def coupled(self, method, indices, n, keep):
        def store(rows, values):
            self.states[rows, indices] = values[:, :n]
            self.motions[rows, keep] = values[:, n:]

        return self._collect(method, self.times, store)

    def record(self):
        """Reconstruct observables with the commands held during this step."""
        view = self.view
        system = view._mechanism
        for i, time in enumerate(self.times):
            view.time = self.start
            for name, value in zip(view.state_names, self.states[i], strict=True):
                setattr(view, name, float(value))
            if system is not None and view.motion_stride == 1:
                system.state.y = self.motions[i]
                system.state.normalize(system.state.y)
                system.cuts = [copy(joint) for joint in self.cuts]
                sample = view._coupling.sample(
                    view, at=time) if view._coupling is not None else None
                if system.cuts:
                    system._observe_cuts(system.state.y, time - self.start)
                for key, value in system.observations(view, sample=sample).items():
                    setattr(view, key, value)
            view.time = time
            view._update_outputs()
            view._average_powers(commit=False)
            for name, values in self.variables.items():
                values[i] = getattr(view, name)
        if any(not np.isfinite(values).all() for values in self.variables.values()):
            raise FloatingPointError(tr("server.nonfiniteResult"))
