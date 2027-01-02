"""Shared project execution and NPZ output for generated run.py scripts."""

from collections import ChainMap
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from .. import codegen
from ..i18n import tr
from ..libraries import load_diagram
from ..meshes import mesh_blocks, mesh_file
from .phasors import Waveforms, format_phasor
from .progress import PROGRESS_ENV, RESULT_ENV, RunProgress
from .sampling import IntervalSamples
from .settings import count_steps


def project_signature(folder: Path, *, diagram: dict | None = None) -> str:
    """Identify the saved equations and settings, independently of file timestamps."""
    digest = sha256(b"python-modelica-simulator-v17\0")
    if codegen.EMBEDDED:
        # Rebuild a simulator that still refers to a source checkout.
        digest.update(b"embedded\0")
    # Referenced subsystem definitions can change without touching the root.
    if diagram is None:
        diagram = load_diagram(folder)
    digest.update(codegen.diagram_bytes(diagram, include_views=False))
    for name in sorted({b["mesh"] for b in mesh_blocks(diagram)}):
        digest.update(sha256(mesh_file(folder, name).read_bytes()).digest())
    digest.update(b"\0")
    digest.update((folder / "diagram_to_sympy_physical.py").read_bytes())
    return digest.hexdigest()


@dataclass
class SimulationResult:
    """Sampled variables or peak phasors with on-demand instantaneous waveforms."""

    time: np.ndarray
    variables: Mapping[str, np.ndarray]
    frequency: float | None = None
    phasors: dict[str, complex | float] | None = None

    @classmethod
    def from_phasors(cls, time, frequency, phasors, sampled=None):
        if not all(math.isfinite(abs(value)) for value in phasors.values()):
            raise FloatingPointError(tr("server.nonfiniteResult"))
        waves = Waveforms(time, frequency, phasors)
        return cls(time, ChainMap(sampled, waves) if sampled else waves, frequency, phasors)

    def save_npz(self, path: str | Path, *, model_mtime_ns: int = 0) -> None:
        """Publish one numeric array per variable, preserving prior results on failure."""
        path = Path(path)
        with TemporaryDirectory(dir=path.parent) as staging:
            archive = Path(staging) / "output.npz"
            if self.phasors is None:
                np.savez_compressed(archive, time=self.time, **self.variables)
            else:
                # Only controller channels are time series in a phasor archive.
                sampled = {k: self.variables[k]
                           for k in self.variables if k not in self.phasors}
                np.savez_compressed(
                    archive, time=self.time, frequency=self.frequency, **self.phasors, **sampled)
            archive.chmod(0o600)
            # A rerun in the same clock tick must catch up with a model save
            # whose timestamp was advanced to invalidate the previous run.
            info = archive.stat()
            if info.st_mtime_ns < model_mtime_ns:
                os.utime(archive, ns=(info.st_atime_ns, model_mtime_ns))
            archive.replace(path)


def _simulator_path(folder: Path) -> Path:
    """Use the current numerical model, regenerating it if its inputs changed."""
    path = folder / "sympy_physical_simulator.py"
    if path.is_symlink():
        raise ValueError(tr("server.targetNotFile", name=path.name))
    current = path.is_file()
    if current and (folder / "diagram.json").is_file():
        with path.open(encoding="utf-8") as source:
            current = source.readline().strip(
            ) == f"# Model SHA-256: {project_signature(folder)}"
    if not current:
        # Up-to-date generated models do not need to import SymPy.
        from .solver import generate_simulator

        generate_simulator(folder)

    return path


def _load_simulator(folder: Path):
    return codegen.load_script(_simulator_path(folder))["SympyPhysicalSimulator"]()


def compile_project(folder: Path) -> None:
    """Prepare caches in the runner process without stepping or recording."""
    import py_compile

    def cache(path):
        if path.is_symlink() or not path.is_file():
            raise ValueError(tr("server.regularFile", name=path.name))
        # A project can change twice in one second without changing file size.
        try:
            py_compile.compile(str(
                path), doraise=True, invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)
        except py_compile.PyCompileError as error:
            raise ValueError(str(error)) from error

    directory = folder / "__pycache__"
    if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
        raise ValueError(tr("server.regularFolder"))
    path = _simulator_path(folder)
    for script in (folder / "run.py", folder / "diagram_to_sympy_physical.py", path):
        cache(script)
    cls = codegen.load_script(path)["SympyPhysicalSimulator"]
    if getattr(cls, "has_controller", False):
        cache(folder / "controller.py")
    # Initialization also builds and loads the native module in C++ mode.
    simulator = cls(compile_only=True)
    if os.environ.get("PYTHON_MODELICA_NUMBA") == "1":
        from .warmup import warmup_numba
        warmup_numba(simulator)


def _same_time(a, b):
    # Independently computed times (e.g. three samples of h/3) can differ
    # by a few ulps. A coincident tick must include its new controller writes.
    return math.isclose(a, b, rel_tol=4 * math.ulp(1.))


def sample_times(start, end, time_step, output_interval=None):
    """Use the same observation grid for numerical results and phasor waveforms."""
    interval = output_interval or time_step
    count = count_steps(start, end, interval)
    time = start + np.arange(count + 1, dtype=float) * interval
    if interval != time_step and count > 1 and _same_time(time[-2], end):
        time = time[:-1]
    time[-1] = end
    return time


def record(simulator, progress: RunProgress | None = None) -> SimulationResult:
    """Record at independent log times, including both simulation endpoints."""
    return _sample(simulator, simulator.variable_names, progress)


def _sample(simulator, names, progress=None):
    # A controller can already have stopped the run during initialization.
    end_time = simulator.end_time if simulator.step_count else simulator.time
    time = sample_times(simulator.time, end_time,
                        simulator.time_step, simulator.output_interval)
    controller = getattr(simulator, "_controller", None)
    frequency = getattr(simulator, "phasor_frequency", None)
    if frequency is not None:
        # Only controller reads need discrete ticks. Keep physical phasors lazy.
        peaks = {name: getattr(simulator, name) for name in names}
        if controller is None:
            if progress is not None:
                progress.report(simulator.step_count, simulator.step_count)
            return SimulationResult.from_phasors(time, frequency, peaks)
        names = ()
    # The simulator has already executed the time-zero control tick. Keep
    # these optional observations out of the physical and compiled outputs.
    held = controller.log.values if controller is not None else {}
    logged = {name: np.empty_like(time) for name in held}
    every_step = simulator.output_interval in (None, simulator.time_step)
    variables = {name: np.empty_like(time) for name in names}
    collect = simulator._prepare_outputs(
        variables, variables) if variables and getattr(simulator, "_cpp", None) else None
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
                # Interior samples precede the next call to Controller.step.
                for name, value in held.items():
                    logged[name][rows] = value
                samples = (IntervalSamples(simulator, time[rows], {k: v[rows] for k, v in variables.items()})
                           if variables else None)
                simulator.step(samples=samples)
                cursor = stop
            else:
                simulator.step()
        final = index == simulator.step_count
        if every_step or final or (cursor < len(time) and _same_time(time[cursor], simulator.time)):
            time[cursor] = simulator.time
            if held:
                for name, value in held.items():
                    logged[name][cursor] = value
            if collect is not None:
                collect(simulator, cursor)
            else:
                for name, values in variables.items():
                    values[cursor] = getattr(simulator, name)
            cursor += 1
        if progress is not None:
            if final and simulator._simulation_warning:
                progress.report(index, simulator.step_count,
                                warning=simulator._simulation_warning)
            else:
                progress.report(index, simulator.step_count)
        if final:
            # The model can stop between log times, even in the final interval.
            if cursor < len(time):
                time = time[:cursor]
                variables = {k: v[:cursor] for k, v in variables.items()}
            break
    # A later invalid value removes its whole channel, including earlier rows.
    variables.update((name, logged[name][:cursor]) for name in held)
    if frequency is not None:
        return SimulationResult.from_phasors(time, frequency, peaks, variables)
    return SimulationResult(time, variables)


def run(project: str | Path, *, progress: RunProgress | None = None,
        output: str | Path | None = None) -> SimulationResult:
    """Simulate a project from time zero, save the samples and return them."""
    folder = Path(project).resolve()
    diagram = folder / "diagram.json"
    model_mtime_ns = diagram.stat().st_mtime_ns if diagram.is_file() else 0
    result = record(_load_simulator(folder), progress)
    result.save_npz(output or folder / "result.npz",
                    model_mtime_ns=model_mtime_ns)
    return result


def main(project: str | Path, *, compile_only=False) -> None:
    """Run a generated project's command-line entry point."""
    folder = Path(project).resolve()
    path = os.environ.pop(PROGRESS_ENV, None)
    output = os.environ.pop(RESULT_ENV, None)
    try:
        if compile_only:
            compile_project(folder)
            return
        result = run(folder, progress=RunProgress(
            Path(path)) if path else None, output=output)
    except (ValueError, ArithmeticError, OSError) as error:
        raise SystemExit(
            tr("server.compileFailed" if compile_only else "server.simulationFailed", error=error)) from error
    print(tr("server.simulationComplete", name=folder.name))
    print(tr("server.simulationStats", end=format(
        result.time[-1], "g"), samples=len(result.time)))
    print(tr("server.resultLocation", path=folder / "result.npz"))
    if result.phasors is None:
        for name, values in result.variables.items():
            print(f"{name} = {values[-1]:.12g}")
    else:
        for name, peak in result.phasors.items():
            print(f"{name} = {format_phasor(peak)}")
        for name in result.variables:
            if name not in result.phasors:
                print(f"{name} = {result.variables[name][-1]:.12g}")
