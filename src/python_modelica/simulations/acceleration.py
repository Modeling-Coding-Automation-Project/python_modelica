"""Optional JIT compilation for numerical simulation kernels."""

import os

import numpy as np  # Global referenced by cached kernels.

from ..i18n import tr


# Keep the default simulator and viewer independent of the optional JIT.
NUMBA_ENABLED = os.environ.get("PYTHON_MODELICA_NUMBA") == "1"
if NUMBA_ENABLED:
    try:
        from numba import njit
    except ImportError as error:
        raise ValueError(tr("server.numbaMissing")) from error

    _kernel = njit(cache=True, nogil=True)
else:
    def _kernel(function):
        return function


def generated_kernel(function):
    """Cache a generated numerical function independently of the model loader."""
    if NUMBA_ENABLED:
        # run_path has no importable module when Numba restores the cache.
        function.__module__ = __name__
    return _kernel(function)
