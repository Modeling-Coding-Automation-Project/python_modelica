"""Generate the numerical simulator for a project from the command line."""

from pathlib import Path
import sys

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.python_modelica.simulations.solver import main

if __name__ == "__main__":
    main()
