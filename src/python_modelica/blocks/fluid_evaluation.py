"""Adapters for scalar fluid laws in generated and direct SymPy models."""

import numpy as np


def vectorized(function):
    # The generated integrator uses scalar stages. The direct SymPy path can
    # reconstruct a whole vector of observations in a single call.
    def evaluate(*args, **kwargs):
        if not any(np.ndim(x) for x in args):
            return function(*args, **kwargs)
        return np.asarray([function(*row, **kwargs) for row in zip(*np.broadcast_arrays(*args))]).T
    return evaluate
