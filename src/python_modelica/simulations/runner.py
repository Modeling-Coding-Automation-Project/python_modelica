"""Shared project execution and NPZ output for generated run.py scripts."""

from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory

import numpy as np

from .. import codegen
from ..i18n import tr
from .progress import PROGRESS_ENV, RunProgress
from .settings import DEFAULT_SETTINGS


def project_signature(folder: Path) -> str:
    """Identify the saved equations and settings, independently of file timestamps."""
    # Invalidate simulators that embedded their own numerical runtime.
    digest = sha256(b"python-modelica-simulator-v2\0")
    if codegen.EMBEDDED:
        # Rebuild a simulator that still refers to a source checkout.
        digest.update(b"embedded\0")
    raw = (folder / "diagram.json").read_bytes()
    digest.update(raw)
    diagram = json.loads(raw)
    if isinstance(diagram, dict) and "settings" not in diagram:
        # Legacy diagrams embed the current defaults when generating a simulator.
        digest.update(b"\0" + json.dumps(DEFAULT_SETTINGS, sort_keys=True).encode())
    digest.update(b"\0")
    digest.update((folder / "diagram_to_sympy_physical.py").read_bytes())
    return digest.hexdigest()


@dataclass
class SimulationResult:
    """One array per physical variable, sampled at time (seconds)."""

    time: np.ndarray
    variables: dict[str, np.ndarray]

    def save_npz(self, path: str | Path) -> None:
        """Publish one numeric array per variable, preserving prior results on failure."""
        path = Path(path)
        with TemporaryDirectory(dir=path.parent) as staging:
            archive = Path(staging) / "result.npz"
            np.savez_compressed(archive, time=self.time, **self.variables)
            archive.chmod(0o600)
            archive.replace(path)


def _load_simulator(folder: Path):
    """Use the current numerical model, regenerating it if its inputs changed."""
    path = folder / "sympy_physical_simulator.py"
    if path.is_symlink():
        raise ValueError(tr("server.targetNotFile", name=path.name))
    current = path.is_file()
    if current and (folder / "diagram.json").is_file():
        with path.open(encoding="utf-8") as source:
            current = source.readline().strip() == f"# Model SHA-256: {project_signature(folder)}"
    if not current:
        # Keep SymPy and SciPy out of runs using an up-to-date model.
        from .solver import generate_simulator

        generate_simulator(folder)

    # Load this project's current file even if another project ran in this process.
    simulator_class = run_path(str(path))["SympyPhysicalSimulator"]
    return simulator_class()


def run(project: str | Path, *, progress: RunProgress | None = None) -> SimulationResult:
    """Simulate a project from time zero, publish result.npz and return its samples."""
    folder = Path(project).resolve()
    simulator = _load_simulator(folder)
    time = np.empty(simulator.step_count + 1)
    variables = {name: np.empty_like(time) for name in simulator.variable_names}
    for index in range(len(time)):
        if index:
            simulator.step()
        time[index] = simulator.time
        for name, values in variables.items():
            values[index] = getattr(simulator, name)
        if progress is not None:
            progress.report(index, simulator.step_count)
    result = SimulationResult(time, variables)
    result.save_npz(folder / "result.npz")
    return result


def main(project: str | Path) -> None:
    """Run a generated project's command-line entry point."""
    folder = Path(project).resolve()
    path = os.environ.pop(PROGRESS_ENV, None)
    try:
        result = run(folder, progress=RunProgress(Path(path)) if path else None)
    except (ValueError, ArithmeticError, OSError) as error:
        raise SystemExit(tr("server.simulationFailed", error=error)) from error
    print(tr("server.simulationComplete", name=folder.name))
    print(tr("server.simulationStats", end=format(result.time[-1], "g"), samples=len(result.time)))
    print(tr("server.resultLocation", path=folder / "result.npz"))
    for name, values in result.variables.items():
        print(f"{name} = {values[-1]:.12g}")
