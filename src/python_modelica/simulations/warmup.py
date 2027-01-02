"""Populate the Numba disk cache without integrating a simulation interval."""

from copy import copy
from functools import partial

from .pulse import pulse_intervals
from .simulator import AdaptiveIntegrator


def _prepare(kernel, inputs, *, strided, delay=False, step=None, grouped=False, varying=False):
    from numba import typeof, types

    parameters = typeof(inputs)
    if delay:
        kernel.compile((parameters,))
        return

    real = types.float64
    state = real[::1]
    # Grouped RK4 passes its full state explicitly. Direct Python calls to
    # the same derivative leave the optional full argument at its default.
    signature = (real, state, parameters)
    if grouped:
        signature += (types.Omitted(None),)
    kernel.compile(signature)
    if strided:
        kernel.compile((real, real[:], parameters))
    if step is not None:
        full = state if grouped else types.none
        stages = (parameters,) * (3 if varying else 1)
        step.compile((real, state, real, full, *stages))


def warmup_numba(simulator):
    """Compile the remaining kernels on a freshly initialized simulator."""
    # Radau also evaluates the RHS on strided columns of a Jacobian probe.
    method = getattr(simulator, "_integrate", None)
    radau = isinstance(method, AdaptiveIntegrator) and method.method == "Radau"
    if hasattr(simulator, "_warmup_numba"):
        # Some waveforms produce zero-dimensional arrays.
        # Use the same input types even for a project with a zero end time.
        time = simulator.time
        _, _, levels_at = next(pulse_intervals(
            time, time + simulator.time_step, simulator._pulse_values()))
        strided = radau and not simulator.rate_groups and len(
            simulator.state_names) > 1
        simulator._warmup_numba(
            partial(_prepare, strided=strided), time, levels_at(time))

    system = simulator._mechanism
    if system is None or not system.n:
        return
    if system.contacts:
        # The contact Jacobian is first needed when separated bodies touch.
        from numba import types
        from .spatial import _skew

        _skew.compile((types.float64[::1],))

    # Frame observations alone omit quaternion derivatives and inertia
    # loads. A coupled model already assembled dynamics during sampling.
    system = copy(system)
    state = system.state.y.copy()
    states = (state, state.repeat(2)[::2]) if radau else (state,)
    for y in states:
        system.state.derivative(y, y[system.state.split:])
        if simulator._coupling is None:
            inputs = {key: getattr(simulator, key) for key in simulator._loads}
            system.dynamics(y, system.loads(inputs))
