"""Shared project execution and NPZ output for generated run.py scripts."""

from dataclasses import dataclass
from hashlib import sha256
import math
import os
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory

import numpy as np

from .. import codegen
from ..i18n import tr
from ..libraries import load_diagram
from .progress import PROGRESS_ENV, RESULT_ENV, RunProgress
from .sampling import IntervalSamples
from .settings import count_steps


def project_signature(folder: Path, *, diagram: dict | None = None) -> str:
    """Identify the saved equations and settings, independently of file timestamps."""
    digest = sha256(b"python-modelica-simulator-v4\0")
    if codegen.EMBEDDED:
        # Rebuild a simulator that still refers to a source checkout.
        digest.update(b"embedded\0")
    # Referenced subsystem definitions can change without touching the root.
    if diagram is None:
        diagram = load_diagram(folder)
    digest.update(codegen.diagram_bytes(diagram, include_camera=False))
    digest.update(b"\0")
    digest.update((folder / "diagram_to_sympy_physical.py").read_bytes())
    return digest.hexdigest()


@dataclass
class SimulationResult:
    """Physical variables and controller-written parameters sampled at time (seconds)."""

    time: np.ndarray
    variables: dict[str, np.ndarray]

    def save_npz(self, path: str | Path) -> None:
        """Publish one numeric array per variable, preserving prior results on failure."""
        path = Path(path)
        with TemporaryDirectory(dir=path.parent) as staging:
            archive = Path(staging) / "output.npz"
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
        # Up-to-date generated models do not need to import SymPy.
        from .solver import generate_simulator

        generate_simulator(folder)

    # Load this project's current file even if another project ran in this process.
    simulator_class = run_path(str(path))["SympyPhysicalSimulator"]
    return simulator_class()


def _same_time(a, b):
    # Independently computed times (e.g. three samples of h/3) can differ
    # by a few ulps. A coincident tick must include its new controller writes.
    return math.isclose(a, b, rel_tol=4 * math.ulp(1.))


def record(simulator, progress: RunProgress | None = None) -> SimulationResult:
    """Record at independent log times, including both simulation endpoints."""
    interval = simulator.output_interval or simulator.time_step
    every_step = interval == simulator.time_step
    count = count_steps(simulator.time, simulator.end_time, interval)
    time = simulator.time + np.arange(count + 1, dtype=float) * interval
    if not every_step and count > 1 and _same_time(time[-2], simulator.end_time):
        time = time[:-1]
    time[-1] = simulator.end_time
    variables = {name: np.empty_like(time) for name in simulator.variable_names}
    cursor = 0
    for index in range(simulator.step_count + 1):
        if index:
            stop = cursor
            if not every_step:
                end = simulator.next_time
                while stop < len(time) and time[stop] < end and not _same_time(time[stop], end):
                    stop += 1
            if cursor < stop:
                rows = slice(cursor, stop)
                samples = IntervalSamples(simulator, time[rows], {k: v[rows] for k, v in variables.items()})
                simulator.step(samples=samples)
                cursor = stop
            else:
                simulator.step()
        if every_step or (cursor < len(time) and _same_time(time[cursor], simulator.time)):
            time[cursor] = simulator.time
            for name, values in variables.items():
                values[cursor] = getattr(simulator, name)
            cursor += 1
        if progress is not None:
            progress.report(index, simulator.step_count)
    return SimulationResult(time, variables)


def run(project: str | Path, *, progress: RunProgress | None = None,
        output: str | Path | None = None) -> SimulationResult:
    """Simulate a project from time zero, save the samples and return them."""
    folder = Path(project).resolve()
    result = record(_load_simulator(folder), progress)
    result.save_npz(output or folder / "result.npz")
    return result


def main(project: str | Path) -> None:
    """Run a generated project's command-line entry point."""
    folder = Path(project).resolve()
    path = os.environ.pop(PROGRESS_ENV, None)
    output = os.environ.pop(RESULT_ENV, None)
    try:
        result = run(folder, progress=RunProgress(Path(path)) if path else None, output=output)
    except (ValueError, ArithmeticError, OSError) as error:
        raise SystemExit(tr("server.simulationFailed", error=error)) from error
    print(tr("server.simulationComplete", name=folder.name))
    print(tr("server.simulationStats", end=format(result.time[-1], "g"), samples=len(result.time)))
    print(tr("server.resultLocation", path=folder / "result.npz"))
    for name, values in result.variables.items():
        print(f"{name} = {values[-1]:.12g}")
