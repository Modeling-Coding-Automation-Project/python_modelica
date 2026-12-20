#!/usr/bin/env python3
"""Generated project entry point. Saving replaces this file."""

import os
from pathlib import Path
import sys

PROJECT = Path(__file__).resolve().parent
ROOT = str((PROJECT / '../..').resolve())
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

if __name__ == "__main__":
    # Set the mode in this simulation process before importing the numerical kernels.
    from src.python_modelica.simulations.settings import SimulationSettings

    settings = SimulationSettings.from_json(PROJECT / "diagram.json")
    os.environ["PYTHON_MODELICA_NUMBA"] = "1" if settings.simulation_mode == "numba" else "0"

from src.python_modelica.simulations import runner


def run():
    return runner.run(PROJECT)


if __name__ == "__main__":
    runner.main(PROJECT)
