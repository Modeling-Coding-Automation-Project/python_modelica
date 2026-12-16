"""Command-line generator and compatibility imports for the numerical solver."""

from pathlib import Path
import sys

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.python_modelica.simulations.solver import (
    NonExplicitSystemError, SimulationResult, SimulationSettings,
    SympyPhiscalSolver, generate_simulator, main,
)

__all__ = ["NonExplicitSystemError", "SimulationResult", "SimulationSettings",
           "SympyPhiscalSolver", "generate_simulator", "main"]

if __name__ == "__main__":
    main()
