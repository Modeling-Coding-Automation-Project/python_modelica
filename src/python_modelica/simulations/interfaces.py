"""Continuous and sampled coupling of mechanical and gas networks to a 3D mechanism."""

from bisect import bisect_left
from copy import copy

import numpy as np

from ..i18n import tr
from .brakes import advance_braked
from .contact import step_limit
from .pulse import advance_pulsed
from .simulator import INTEGRATORS


class CoupledMotion:
    """Synchronize joint motion and gas inputs at every solver stage."""

    separate = False

    def __init__(self, system, names):
        self.system = system
        axes = {j.name: j for j in system.order if j.interface}
        for name in names:
            if name not in axes:
                raise ValueError(tr("server.interfaceLoop", name=name))
        self.names = names
        self.q = [axes[name].coordinates.start for name in names]
        self.u = [axes[name].speeds.start for name in names]
        self.mapping = system.identity[self.u]
        # Do not integrate copies of the 1D state: they are reconstructed
        # directly from the current trial stage, even for prescribed speeds.
        keep = np.ones(len(system.state.y), dtype=bool)
        keep[self.q] = False
        keep[system.state.split + np.array(self.u, dtype=int)] = False
        self.keep = keep

    def _table(self, simulator, time, state):
        table, self.system.gas_inputs = simulator._spatial_inputs(time, state, len(self.names))
        return table

    @staticmethod
    def _commands(simulator):
        return {key: getattr(simulator, key) for key in simulator._loads}

    def _assemble(self, simulator, time, state, motion):
        table = self._table(simulator, time, state)
        motion[self.q] = table[:, 0]
        motion[self.system.state.split:][self.u] = table[:, 1]
        return table[:, 2], table[:, 3:]

    def _solve(self, dynamics, dt, effort, response, *, measure=False):
        # SymPy eliminates the 1D network in terms of a free port variable L.
        # In SI units F = effort + response @ L and a_1D = F - L.
        # With B mapping speeds to joint rates, impose B a_3D = a_1D
        # and apply B.T F to the bodies. The unit inertia cancels exactly.
        system, B = self.system, self.mapping
        mass, rhs, jac, target, *sticking = dynamics
        if not self.names:
            # Pure gas-to-body coupling introduces no 1D transfer unknowns.
            solution = system._solve(*dynamics, reactions=True)
            if measure:
                self.reactions = solution[system.n:]
            return solution[:system.n], effort
        identity = np.eye(len(effort))
        if system.cpp is None:
            upper, lower, forces = B.T @ response, identity - response, rhs + B.T @ effort
        else:
            upper, lower, forces = system.cpp.interface(B, response, identity, effort, rhs)
        matrix = np.block([[mass, -upper], [B, lower]])
        vector = np.concatenate((forces, effort))
        if jac is not None and len(jac):
            extended = np.pad(jac, ((0, 0), (0, len(effort))))
            matrix = np.block([[matrix, -extended.T],
                               [extended, np.zeros((len(jac), len(jac)))]])
            vector = np.concatenate((vector, target))
        try:
            solve = system.cpp.coupled if system.cpp is not None else np.linalg.solve
            solution = sticking[0].solve(matrix, vector, solve) if sticking else solve(matrix, vector)
        except np.linalg.LinAlgError as error:
            raise ValueError(tr("server.interfaceLoop", name=", ".join(self.names))) from error
        if measure:
            self.reactions = solution[system.n + len(effort):]
        return solution[:system.n], solution[system.n:system.n + len(effort)]

    def sample(self, simulator, *, at=None, previous=None):
        time = simulator.time if at is None else at
        dt = time - simulator.time
        motion = self.system.state.y
        if self.separate and at is not None:
            self.prescribe(motion, dt)
            self.return_motion(simulator, time)
        state = [getattr(simulator, key) for key in simulator.state_names]
        speeds = motion[self.system.state.split:]
        old_speeds = speeds[self.u]
        terms = self._assemble(simulator, time, state, motion)
        self.projected = bool(self.system.cuts) and not np.allclose(old_speeds, speeds[self.u],
                                                                   rtol=1e-12, atol=1e-13)
        if self.projected:
            self.system._project(motion)
            self.system._observe_cuts(motion, 0.)
        sample = self.system.sample_dynamics(self._commands(simulator), dt, previous)
        self.acceleration, simulator._transfer = self._solve(
            sample.equations, dt, *terms, measure=bool(self.system.sensors))
        return sample

    def step(self, simulator, end, samples=None):
        system = self.system
        time = simulator.time
        loads = system.loads(self._commands(simulator))
        method = simulator._motion_method
        integrate = method if callable(method) else INTEGRATORS[method]
        scalar = np.array([getattr(simulator, key) for key in simulator.state_names], dtype=float)
        if simulator.rate_groups:
            indices = list(simulator.rate_groups[0])
            evaluate = simulator._rates_0
        else:
            indices = slice(None)
            evaluate = simulator._rates if scalar.size else None
        n = len(scalar[indices])
        if samples is not None:
            integrate = samples.coupled(integrate, indices, n, self.keep)
        motion = system.state.y.copy()
        state = np.concatenate((scalar[indices], motion[self.keep]))
        pulses = simulator._pulse_values() if not simulator.pulse_groups or simulator.pulse_groups[0] else ()

        def rate(t, stage, levels=()):
            motion[self.keep] = stage[n:]
            scalar[indices] = stage[:n]
            terms = self._assemble(simulator, t, scalar, motion)
            dy = system.state.derivative(motion, motion[system.state.split:])
            dynamics = system.dynamics(motion, loads, t - time, rates=dy)
            acceleration, simulator._transfer = self._solve(dynamics, t - time, *terms)
            dy[system.state.split:] = acceleration
            rates = evaluate(t, scalar, levels) if n else ()
            return np.concatenate((rates, dy[self.keep]))

        with np.errstate(over="raise", invalid="raise", divide="raise"):
            t = time
            while t < end and state.size:
                stop = end
                if system.contacts and callable(method):
                    limit = step_limit(system.contacts, system.motions(motion),
                                       motion[system.state.split:], end - t)
                    stop = min(t + limit, end)
                    if not stop > t:
                        raise ValueError(tr("server.nonfiniteResult"))
                if simulator.brake_coordinates:
                    group = indices if simulator.rate_groups else None
                    state = advance_braked(integrate, rate, t, state, stop, pulses, simulator, group)
                else:
                    state = (advance_pulsed(integrate, rate, t, state, stop, pulses) if pulses
                             else integrate(rate, t, state, stop))
                if not np.isfinite(state).all():
                    raise ValueError(tr("server.nonfiniteResult"))
                motion[self.keep] = state[n:]
                scalar[indices] = state[:n]
                self._assemble(simulator, stop, scalar, motion)
                system.state.normalize(motion)
                if system.cuts:
                    system._project(motion)
                state[n:] = motion[self.keep]
                t = stop
        if system.cuts:
            system._observe_cuts(motion, end - time)
        system.state.y = motion
        keys = (simulator.state_names[i] for i in indices) if simulator.rate_groups else simulator.state_names
        for name, value in zip(keys, state[:n], strict=True):
            setattr(simulator, name, float(value))


class SampledMotion(CoupledMotion):
    """Condense 1D inertia into the spatial problem and exchange sampled drives."""

    def __init__(self, system, names, drives, simulator, table):
        super().__init__(system, names)
        self.separate = not system.gas_mounts and len(drives) == len(names)
        self.drives = {i: drives[name] for i, name in enumerate(names) if name in drives}
        # A row with unit response prescribes velocity; applying an independent
        # force to it as well would overconstrain the joint.
        self.velocity = {i for i in self.drives if table[i, 3 + i] == 1}
        self.origin = table[:, 0].copy()
        self.response = None
        self.predict_reaction = simulator._predict_shaft_reaction
        # Shared shafts add constraint rows beyond prescribed velocities.
        # Their count is needed before the first C++ solve is generated.
        if simulator._cpp is not None:
            self._condense(table[:, 3:])
        if self.separate:
            # The mechanical spanning tree may store a flange coordinate on
            # a mass, a motor or the interface itself. Only restore free motion.
            coordinates = np.asarray(simulator.interface_coordinates, dtype=float)
            self.free = [i for i in self.drives if i not in self.velocity]
            rows = [j for i in self.free for j in (2*i, 2*i + 1)]
            self.feedback = np.linalg.pinv(coordinates)[:, rows]
            # A state reconstructed entirely from spatial motion needs no
            # duplicate 1D integration when its whole group can be omitted.
            self.returned = set(np.flatnonzero(np.isclose(
                np.einsum("ij,ji->i", self.feedback, coordinates[rows]), 1., rtol=0, atol=1e-13)))
            # Only velocity coordinates need acceleration from the spatial
            # solve. Keep integrating displacement from the predicted speed.
            self.returned_speeds = {i for i in self.returned if np.any(coordinates[rows[1::2], i])}
            self.impulse = np.zeros(len(self.names))
            self.trajectories = {i: _PrescribedMotion() for i in self.velocity}

    def _condense(self, response):
        # a = e0 - (I-C) lambda. In the free subspace, with H=(I-C)^+,
        # the 1D effort is H e0 - (H-I) a. Reflect the passive inertia
        # exactly, even for a heavy rotor, and delay only the applied drive.
        # Null directions are prescribed speeds or shared shaft constraints.
        if np.array_equal(self.response, response):
            return
        self.response = response.copy()
        values, axes = np.linalg.eigh(np.eye(len(response)) - response)
        free = values > np.finfo(float).eps * len(values) * max(1., max(values))
        basis = axes[:, free]
        self.inverse = (basis / values[free]) @ basis.T
        self.projector = basis @ basis.T
        self.constraint = axes[:, ~free].T
        self.rows = self.constraint @ self.mapping
        self.inertia = self.mapping.T @ (self.inverse - self.projector) @ self.mapping

    def prescribe(self, motion, dt):
        for i in self.velocity:
            distance, speed, _ = self.drives[i].motion(dt)
            motion[self.q[i]] = self.origin[i] + distance
            motion[self.system.state.split + self.u[i]] = speed

    def _drive(self, matrix, vector):
        if self.system.cpp is not None:
            return self.system.cpp.drive(matrix, vector)
        return matrix @ vector

    def _sample_drives(self, table):
        self._condense(table[:, 3:])
        drive = self._drive(self.inverse, table[:, 2])
        for i, line in self.drives.items():
            line.set_input(table[i, 1] if i in self.velocity else drive[i])
        return drive

    def sample_inputs(self, simulator):
        """Sample only the fast side, leaving the last accepted 3D state intact."""
        state = [getattr(simulator, key) for key in simulator.state_names]
        table = self._table(simulator, simulator.time, state)
        drive = self._sample_drives(table)
        if self.predict_reaction:
            # The delay lines already advanced to this tick. Reuse the last
            # spatial equations with the new torques for the winding solve.
            _, simulator._transfer = self._apply_drives(self._held_dynamics, 0., drive)

    def _assemble(self, simulator, time, state, motion):
        table = self._table(simulator, time, state)
        drive = self._sample_drives(table) if time == simulator.time else self._drive(self.inverse, table[:, 2])
        motion[self.q] = table[:, 0]
        motion[self.system.state.split:][self.u] = table[:, 1]
        self.prescribe(motion, time - simulator.time)
        return (drive,)

    def _solve(self, dynamics, dt, drive=None, *, measure=False):
        if self.predict_reaction and drive is not None:
            # Only accepted samples have a drive vector. RK stages use the
            # interval's mean efforts and must not replace the held equations.
            self._held_dynamics = dynamics
        return self._apply_drives(dynamics, dt, drive, measure=measure)

    def _apply_drives(self, dynamics, dt, drive, *, measure=False):
        system = self.system
        mass, rhs, jac, target, *sticking = dynamics
        if drive is not None:
            rhs = rhs.copy()  # The accepted spatial equations may serve multiple drive estimates.
        applied = np.zeros(len(self.names)) if drive is None else drive.copy()
        for i, line in self.drives.items():
            if i not in self.velocity:
                applied[i] = line.value(dt)
        rhs[self.u] += self._drive(self.projector, applied)
        if len(self.rows):
            commanded = np.zeros(len(self.names))
            for i in self.velocity:
                commanded[i] = self.drives[i].motion(dt)[2]
            acceleration = self.constraint @ commanded
            if jac is None:
                jac, target = self.rows, acceleration
            else:
                jac = np.vstack((self.rows, jac))
                target = np.concatenate((acceleration, target))
        mass = mass + self.inertia if system.cpp is None else system.cpp.add_inertia(mass, self.inertia)
        solution = system._solve(mass, rhs, jac, target, *sticking, reactions=True)
        if measure:
            self.reactions = solution[system.n + len(self.rows):]
        if drive is None:
            return solution[:system.n], None
        # The scalar equations report effort on the input side of the delay.
        transfer = drive - self._drive(self.inverse, solution[self.u])
        if len(self.rows):
            transfer += self.constraint.T @ solution[system.n:system.n + len(self.rows)]
        return solution[:system.n], transfer

    def rates(self, motion, loads, dt):
        if self.velocity:
            motion = motion.copy()
            self.prescribe(motion, dt)
        split = self.system.state.split
        rates = self.system.state.derivative(motion, motion[split:])
        rates[split:], _ = self._solve(self.system.dynamics(motion, loads, dt, rates=rates), dt)
        return rates

    def step(self, simulator, end, samples=None):
        dt = end - simulator.time
        if self.separate:
            loads = self._commands(simulator)
            method = simulator._motion_method if samples is None else samples.spatial(simulator._motion_method)
            self.system.step(dt, method, loads, boundary=self)
        else:
            # A remaining direct path needs live stage values on both sides.
            super().step(simulator, end, samples)
        for i, line in self.drives.items():
            if i in self.velocity:
                self.origin[i] += line.motion(dt)[0]
            line.advance(dt)

    def accumulate(self, dt, duration, method, loads):
        """Advance delays at base rate and solve one spatial interval when due."""
        for i, line in self.drives.items():
            if i in self.velocity:
                self.trajectories[i].append(line, dt)
            else:
                # Integral of the actual delayed/filtered effort over this tick.
                self.impulse[i] += line.motion(dt)[0]
            line.advance(dt)
        if duration is None:
            return

        # Trial stages see the interval mean force and the prescribed speed
        # history. They never consume a delay tick or change its queued input.
        boundary = copy(self)
        boundary.drives = dict(self.trajectories)
        for i in self.free:
            boundary.drives[i] = _MeanEffort(self.impulse[i] / duration)
        self.system.step(duration, method, loads, boundary=boundary)
        self.impulse.fill(0.)
        for i, trajectory in self.trajectories.items():
            self.origin[i] += trajectory.distance
            self.trajectories[i] = _PrescribedMotion()

    def return_motion(self, simulator, end):
        """Synchronize the flange coordinates once after both solves finish."""
        if not self.free:
            return
        state = np.array([getattr(simulator, key) for key in simulator.state_names])
        table = self._table(simulator, end, state)
        motion = self.system.state.y
        actual = np.column_stack((motion[self.q], motion[self.system.state.split:][self.u]))
        state += self.feedback @ (actual - table[:, :2])[self.free].ravel()
        for key, value in zip(simulator.state_names, state, strict=True):
            setattr(simulator, key, float(value))


class _MeanEffort:
    def __init__(self, effort):
        self.effort = effort

    def value(self, dt):
        return self.effort


class _PrescribedMotion:
    """Piecewise exact speed and displacement across the slow solver interval."""

    def __init__(self):
        self.ends = []
        self.segments = []
        self.distance = 0.

    def append(self, line, dt):
        start = self.ends[-1] if self.ends else 0.
        self.segments.append((start, self.distance, copy(line)))
        self.ends.append(start + dt)
        self.distance += line.motion(dt)[0]

    def motion(self, dt):
        i = min(bisect_left(self.ends, dt), len(self.ends) - 1)
        start, origin, line = self.segments[i]
        distance, speed, acceleration = line.motion(dt - start)
        return origin + distance, speed, acceleration
