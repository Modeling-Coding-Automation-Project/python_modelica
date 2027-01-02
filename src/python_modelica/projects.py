"""Store and execute directory-based Python Modelica projects."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, sleep
from typing import TYPE_CHECKING

from .blocks.electrical import validate_diagram, validate_subsystem
from .blocks.physical import render_physical_module
from .codegen import diagram_bytes, render_runner
from .controller_codegen import extract_controller_code, render_controller
from .i18n import language, tr
from .libraries import (
    MAX_DIAGRAM_BYTES, is_library, is_project, library_path, load_diagram, read_diagram_file,
    read_diagrams, read_library, split_diagram,
)
from .meshes import example_mesh_paths, load_mesh, mesh_blocks, mesh_file, project_meshes, viewer_vertices
from .simulations.controller import controller_spec
from .simulations.progress import PROGRESS_ENV, RESULT_ENV, RunProgress
from .validation import validate_camera, validate_waveforms

if TYPE_CHECKING:
    from flask import Blueprint
    from .editor import EditorBridge

_FILENAME = "diagram.json"
_MODULE = "diagram_to_sympy_physical.py"
_RUNNER = "run.py"
_CONTROLLER = "controller.py"
_RESULT = "result.npz"


class RevisionConflict(Exception):
    """The saved revision changed or is already running."""


class SimulationError(Exception):
    """The project's Python process failed to produce a simulation result."""


def _check_name(name: str) -> None:
    if (not isinstance(name, str) or not name or name != name.strip()
            or name in (".", "..") or any(c in "/\\:" or ord(c) < 32 for c in name)):
        raise ValueError(tr("server.folderName"))


def _is_folder(folder: Path) -> bool:
    # Resolve Windows junctions too, including on Python versions before 3.12.
    return (not folder.is_symlink() and folder.is_dir()
            and (os.name != "nt" or folder.resolve() == folder))


def _check_size(raw: bytes) -> None:
    if len(raw) > MAX_DIAGRAM_BYTES:
        raise ValueError(tr("server.diagramTooLarge"))


def _encode(diagram: dict) -> bytes:
    raw = diagram_bytes(diagram)
    _check_size(raw)
    return raw


def _snapshot(path: str, diagram: dict, packed=None) -> dict:
    # Hash the stored graph. Per-instance IDs in the editor can differ after reopening.
    root, definitions = packed if packed is not None else split_diagram(
        diagram)
    digest = hashlib.sha256(diagram_bytes(root, include_views=False))
    if definitions:
        digest.update(diagram_bytes(dict(sorted(definitions.items()))))
    return {"path": path, "diagram": diagram, "revision": digest.hexdigest()}


def _view_settings(camera, waveforms, previous=None, example_navball=None):
    """Live views override the last saved settings, even if the editor has an older copy."""
    if previous:
        if camera is None:
            camera = previous.get("camera")
        if waveforms is None:
            waveforms = previous.get("waveforms")
    views = {}
    if camera is not None:
        if example_navball is not None:
            # Opening a flight example changes the instrument, preserving any live viewpoint.
            camera = {**camera, "navball": example_navball}
        views["camera"] = validate_camera(camera)
    if waveforms is not None:
        views["waveforms"] = validate_waveforms(waveforms)
    return views


def _load(folder: Path, path: str) -> dict:
    data, root, definitions = read_diagrams(
        folder, max_bytes=MAX_DIAGRAM_BYTES)
    return _snapshot(path, validate_diagram(data), (root, definitions))


def _read_controller(folder: Path) -> str | None:
    path = folder / _CONTROLLER
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError(tr("server.controllerNotFile"))
    try:
        # Read bytes to preserve user-written line endings, including CRLF.
        return path.read_bytes().decode("utf-8")
    except FileNotFoundError:
        return None
    except UnicodeDecodeError as error:
        raise ValueError(tr("server.controllerEncoding")) from error


def _simulation_inputs(diagram: dict) -> dict:
    """Exclude editor geometry without dropping physical coordinates in parameters or initial values."""
    inputs = {k: v for k, v in diagram.items(
    ) if k not in ("camera", "waveforms")}
    blocks = []
    for block in diagram["blocks"]:
        part = {k: v for k, v in block.items()
                if k not in ("x", "y", "rotation", "flipped", "width", "height", "visible")}
        if "diagram" in part:
            part["diagram"] = _simulation_inputs(part["diagram"])
        blocks.append(part)
    inputs["blocks"] = blocks
    inputs["connections"] = [{k: v for k, v in wire.items() if k != "points"}
                             for wire in diagram["connections"]]
    return inputs


def _stage_file(target: Path, raw: bytes, preserve_time: Path | None = None) -> None:
    target.write_bytes(raw)
    target.chmod(0o700 if target.name == _RUNNER else 0o600)
    if preserve_time is not None:
        # The result viewer uses the diagram timestamp to detect model edits.
        info = preserve_time.stat()
        os.utime(target, ns=(info.st_atime_ns, info.st_mtime_ns))


def _publish_diagram(staged: Path, target: Path) -> None:
    # On Windows a preview poll can briefly prevent replacing an open diagram.
    # Retry only the atomic rename, keeping the old file intact throughout.
    for delay in (0.005, 0.01, 0.02, 0.04, 0.08):
        try:
            os.replace(staged, target)
            return
        except PermissionError as error:
            # Access denied or sharing violation.
            if getattr(error, "winerror", None) not in (5, 32):
                raise
            sleep(delay)
    os.replace(staged, target)


def _write(folder: Path, diagram: dict, source_folder: Path | None = None, *,
           asset_source=None, view_only=False, source_json: bytes | None = None) -> None:
    for name in (_MODULE, _RUNNER):
        path = folder / name
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(tr("server.targetNotFile", name=name))
    copies = {}
    meshes = project_meshes(
        diagram, folder, source=asset_source, copies=copies)
    # Generate from the same bounded JSON representation that will be persisted.
    diagram = json.loads(_encode(diagram))
    root, definitions = split_diagram(diagram)
    spec = controller_spec(diagram, include_empty=source_json is not None)
    original = _read_controller(folder) if spec is not None else None
    if (source_folder is not None or source_json is not None) and original is not None:
        raise FileExistsError(folder / _CONTROLLER)
    try:
        generated = {
            _MODULE: render_physical_module(diagram, project_name=folder.name, meshes=meshes),
            _RUNNER: render_runner(folder),
        }
        if spec is not None:
            previous = _read_controller(
                source_folder) if source_folder else original
            updated = render_controller(spec, previous)
            if updated != original:
                generated[_CONTROLLER] = updated
    except SyntaxError as error:
        raise ValueError(tr("server.generationFailed")) from error

    # Publish the JSON revision last. Until then, roll back all scripts on failure.
    with TemporaryDirectory(dir=folder) as staging:
        stage = Path(staging)
        previous = stage / "previous"
        previous.mkdir()
        staged_diagram = stage / _FILENAME
        # Preserve the supplied file verbatim unless packing libraries or updating mesh dimensions changed it.
        raw = source_json if source_json is not None and json.loads(
            source_json) == root else _encode(root)
        _stage_file(staged_diagram, raw, folder /
                    _FILENAME if view_only else None)
        if not view_only and (folder / _RESULT).is_file():
            # Windows can give consecutive writes the same timestamp. A model
            # edit must follow the old result by at least one NTFS tick (100 ns).
            result_time = (folder / _RESULT).lstat().st_mtime_ns
            info = staged_diagram.stat()
            if info.st_mtime_ns <= result_time:
                os.utime(staged_diagram, ns=(
                    info.st_atime_ns, result_time + 100))
        files = {Path(name): source.encode("utf-8")
                 for name, source in generated.items()}
        for name, definition in definitions.items():
            target = library_path(folder, name)
            content = _encode(definition)
            if target.exists():
                # Never replace a nested project or an unrelated JSON document.
                current, _ = read_library(folder, name)
                if diagram_bytes(current) == content:
                    continue
                if source_json is not None:
                    raise FileExistsError(target)
            files[target.relative_to(folder)] = content
        pending = stage / "pending"
        pending.mkdir()
        for relative, source in copies.items():
            temporary = pending / relative
            temporary.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, temporary)
        for relative, content in files.items():
            temporary = pending / relative
            temporary.parent.mkdir(parents=True, exist_ok=True)
            # Result freshness includes every referenced library, not just the root.
            preserve = view_only and relative.name == _FILENAME
            _stage_file(temporary, content, folder /
                        relative if preserve else None)
            if (folder / relative).exists():
                (previous / relative).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(folder / relative, previous /
                             relative, follow_symlinks=False)
        replaced, created = [], []
        try:
            for relative in (*files, *copies):
                if relative == Path(_CONTROLLER) and _read_controller(folder) != original:
                    raise RevisionConflict(tr("server.controllerModified"))
                target = folder / relative
                if relative in copies and target.exists():
                    raise FileExistsError(target)
                directory = folder
                for part in relative.parts[:-1]:
                    directory /= part
                    if not directory.exists():
                        directory.mkdir()
                        created.append(directory)
                os.replace(pending / relative, target)
                replaced.append(relative)
            _publish_diagram(staged_diagram, folder / _FILENAME)
        except (OSError, RevisionConflict, ValueError):
            for relative in reversed(replaced):
                if (previous / relative).exists():
                    os.replace(previous / relative, folder / relative)
                else:
                    (folder / relative).unlink()
            for directory in reversed(created):
                directory.rmdir()
            raise


@dataclass
class _ActiveRun:
    run_id: str | None
    progress: RunProgress
    compile_only: bool = False
    on_progress: Callable[[dict], None] | None = None
    process: subprocess.Popen | None = None
    cancelled: bool = False

    def communicate(self):
        """Drain both pipes while sampling the editor's per-run progress file."""
        process = self.process
        assert process is not None
        try:
            if self.on_progress is None:
                return process.communicate()
            previous = None
            while True:
                try:
                    output = process.communicate(timeout=0.2)
                except subprocess.TimeoutExpired:
                    output = None
                # Read once more on exit, even for runs shorter than one poll.
                current = self.progress.read()
                if current is not None and current != previous:
                    self.on_progress(current)
                    previous = current
                if output is not None:
                    return output
        except BaseException:
            # Ctrl+C in the terminal may not reach the child on Windows.
            if process.returncode is None:
                process.kill()
                process.communicate()
            raise


class ProjectStore:
    """Paths are slash-separated and relative to the configured projects root."""

    def __init__(self, root: Path, *, root_is_project: bool = False):
        directory = Path(root).resolve()
        if root_is_project and not directory.name:
            raise ValueError(tr("server.chooseProject"))
        # A project opened outside the workspace needs a nonempty path for
        # saves, runs and viewer links, without granting access to siblings.
        self.root = directory.parent if root_is_project else directory
        self.home = directory.name if root_is_project else ""
        if not root_is_project:
            directory.mkdir(parents=True, exist_ok=True)
        self._init_session()

    def _init_session(self, *, debug: bool = False):
        self._runner_log = logging.getLogger(
            "python_modelica.desktop") if debug else None
        self._lock = threading.RLock()
        self._running: dict[Path, _ActiveRun] = {}

    def _directory(self, path: str) -> Path:
        if not isinstance(path, str):
            raise ValueError(tr("server.chooseFolder"))
        if self.home and path.partition("/")[0] != self.home:
            raise PermissionError
        folder = self.root
        if path:
            for name in path.split("/"):
                _check_name(name)
                folder /= name
                if not _is_folder(folder):
                    raise FileNotFoundError(folder)
        return folder

    def folders(self, path: str = "") -> dict:
        if path == "":
            path = self.home
        current = self._directory(path)
        with self._lock:
            active = self._running.get(current)
            staging = active.progress.path.parent if active else None
        folders = []
        for folder in sorted(current.iterdir()):
            if folder == staging or not _is_folder(folder):
                continue
            folders.append(
                {"name": folder.name, "project": is_project(folder)})
        return {"path": path, "root": str(self.root), "project": bool(path) and is_project(current),
                "folders": folders}

    def result_folders(self):
        return self._project_folders(_RESULT)

    def diagram_folders(self):
        return ((path, folder) for path, folder in self._project_folders(_FILENAME) if not is_library(folder))

    def _project_folders(self, filename):
        for entry in self._directory(self.home).rglob(filename):
            if entry.parent != self.root:
                yield entry.parent.relative_to(self.root).as_posix(), entry.parent

    def _destination(self, parent: str, name: str) -> Path:
        return self._directory(parent) / name

    def _created_path(self, folder: Path) -> str:
        return folder.relative_to(self.root).as_posix()

    def delete(self, parent: str, name: str) -> None:
        _check_name(name)
        with self._lock:
            self._delete_folder(self._destination(parent, name))

    def _delete_folder(self, folder: Path) -> None:
        """Recheck the selected project under the same lock as saves and run registration."""
        if not _is_folder(folder) or folder.resolve(strict=True) != folder or not is_project(folder):
            raise FileNotFoundError(folder)
        if any(active.is_relative_to(folder) for active in self._running):
            raise RevisionConflict(tr("server.deleteRunning"))
        self._remove_project(folder)

    def _remove_project(self, folder: Path) -> None:
        shutil.rmtree(folder)

    def create(self, parent: str, name: str, diagram: dict, *, source_path: str | None = None,
               camera: dict | None = None, waveforms: dict | None = None,
               example_navball: bool | None = None) -> dict:
        _check_name(name)
        folder = self._destination(parent, name)
        diagram = validate_diagram(diagram)
        with self._lock:
            source = {}
            source_folder = None
            asset_source = None
            if source_path is not None:
                if not source_path:
                    raise ValueError(tr("server.chooseSource"))
                source = self.load(source_path)["diagram"]
                asset_source = self._directory(source_path)
                # A replacement example supplies its own program. Save As
                # leaves any conflicting local edits in the original project.
                if source.get("controller_code") == diagram.get("controller_code"):
                    source_folder = asset_source
            diagram = {
                **diagram, **_view_settings(camera, waveforms, source, example_navball)}
            folder.mkdir()
            try:
                _write(folder, diagram, source_folder,
                       asset_source=asset_source)
            except Exception:
                folder.rmdir()
                raise
            return _snapshot(self._created_path(folder), diagram)

    def load(self, path: str) -> dict:
        with self._lock:
            return _load(self._directory(path), path)

    def library_names(self, path: str) -> list[str]:
        with self._lock:
            folder = self._directory(path)
            return sorted(f.parent.relative_to(folder).as_posix() for f in folder.rglob(_FILENAME)
                          if f.parent != folder and is_library(f.parent))

    def load_library(self, path: str, name: str) -> dict | None:
        with self._lock:
            folder = self._directory(path)
            self.load(path)
            if not library_path(folder, name).exists():
                return None
            return validate_subsystem(load_diagram(folder, library=name))

    def save(self, path: str, diagram: dict, revision: str, *, camera: dict | None = None,
             waveforms: dict | None = None, example_navball: bool | None = None) -> dict:
        folder = self._directory(path)
        diagram = validate_diagram(diagram)
        # A viewer can save while the editor has unsaved model changes. Keep
        # the latest saved view unless the open viewer supplied a live one.
        with self._lock:
            previous = self._check_revision(folder, revision)
            diagram = {
                **diagram, **_view_settings(camera, waveforms, previous, example_navball)}
            # Keep layout edits in the editor revision for conflict detection.
            # Compare packed graphs so repeated library instances use file-local IDs.
            view_only = split_diagram(_simulation_inputs(
                previous)) == split_diagram(_simulation_inputs(diagram))
            _write(folder, diagram, view_only=view_only)
            return _snapshot(path, diagram)

    def save_camera(self, path: str, camera: dict) -> None:
        self.save_views(path, camera=validate_camera(camera))

    def save_views(self, path: str, *, camera: dict | None = None, waveforms: dict | None = None) -> None:
        """Merge viewer state in one atomic write without rewriting model scripts."""
        views = _view_settings(camera, waveforms)
        if not path:
            raise ValueError(tr("server.chooseProject"))
        folder = self._directory(path)
        with self._lock:
            data, root, _ = read_diagrams(folder, max_bytes=MAX_DIAGRAM_BYTES)
            validate_diagram(data)
            if all(root.get(name) == value for name, value in views.items()):
                return
            if data is not root:
                # Check the expanded size limit while preserving file-local IDs on disk.
                _encode({**data, **views})
            raw = _encode({**root, **views})
            with TemporaryDirectory(dir=folder) as staging:
                stage = Path(staging)
                _stage_file(stage / _FILENAME, raw, folder / _FILENAME)
                _publish_diagram(stage / _FILENAME, folder / _FILENAME)

    def _check_revision(self, folder: Path, revision: str) -> dict:
        if folder in self._running:
            raise RevisionConflict(tr("server.alreadyRunning"))
        current = _load(folder, "")
        if current["revision"] != revision:
            raise RevisionConflict(tr("server.revisionConflict"))
        return current["diagram"]

    def progress(self, path: str) -> dict | None:
        folder = self._directory(path)
        with self._lock:
            active = self._running.get(folder)
            return active.progress.read() if active else None

    def cancel(self, path: str, run_id: str) -> bool:
        """Stop only the requested invocation, even if the project was restarted."""
        if not path or not isinstance(run_id, str) or not run_id:
            raise ValueError(tr("server.cancelBody"))
        folder = self._directory(path)
        with self._lock:
            active = self._running.get(folder)
            if not active or active.run_id != run_id:
                return False
            if active.cancelled:
                return True
            if active.process is not None:
                if active.process.poll() is not None:
                    return False
                active.process.kill()
            active.cancelled = True
            return True

    def run(self, path: str, revision: str, run_id: str | None = None, *, compile_only=False,
            on_progress: Callable[[dict], None] | None = None) -> dict:
        """Execute the saved project's runner without blocking other projects."""
        if not path:
            raise ValueError(tr("server.chooseRunProject"))
        if run_id is not None and (not isinstance(run_id, str) or not run_id):
            raise ValueError(tr("server.runBody"))
        folder = self._directory(path)
        # Stage on the project's filesystem so publication is a single rename.
        with TemporaryDirectory(dir=folder, prefix=".pm-run-") as directory:
            active = _ActiveRun(run_id, RunProgress(
                Path(directory) / "progress.json"), compile_only, on_progress)
            with self._lock:
                self._check_revision(folder, revision)
                for name in (_RUNNER, _MODULE):
                    script = folder / name
                    if script.is_symlink() or not script.is_file():
                        raise ValueError(tr("server.scriptMissing", name=name))
                # Older runners ignore command-line arguments and would run
                # the entire simulation. Compile only through the current entry point.
                if compile_only and (folder / _RUNNER).read_bytes() != render_runner(folder).encode():
                    raise ValueError(tr("server.compileRunner"))
                self._running[folder] = active
            try:
                # Include runner startup, code generation, compilation and result publication.
                started = perf_counter()
                output = self._execute(folder, active)
                if "result" in output or "compiled" in output:
                    output["elapsedSeconds"] = perf_counter() - started
                return output
            finally:
                with self._lock:
                    del self._running[folder]

    def _execute(self, folder: Path, active: _ActiveRun) -> dict:
        staged = active.progress.path.with_name("output.npz")
        log = self._runner_log
        args = [sys.executable, "-I", "-B", "-X", "utf8"]
        with self._lock:
            if active.cancelled:
                return {"cancelled": True}
            if log:
                args.extend(["-u", "-X", "faulthandler"])
                log.info("Starting %s for %s", _RUNNER,
                         "compilation" if active.compile_only else "simulation")
            args.append(_RUNNER)
            if active.compile_only:
                args.append("--compile")
            # Older project scripts can import NumPy before setting a BLAS default.
            process = active.process = subprocess.Popen(
                args, cwd=folder,
                env={"OPENBLAS_NUM_THREADS": "1", **os.environ, PROGRESS_ENV: str(active.progress.path),
                     RESULT_ENV: str(staged), "PYTHON_MODELICA_LANG": language()},
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                encoding="utf-8", errors="replace",
            )
        # The cancel endpoint must be able to acquire the lock while we wait.
        with process:
            if log:
                log.info("%s started pid=%d", _RUNNER, process.pid)
            stdout, stderr = active.communicate()
        with self._lock:
            if log:
                log.info("%s pid=%d returncode=%d (0x%08X) cancelled=%s", _RUNNER, process.pid,
                         process.returncode, process.returncode & 0xFFFFFFFF, active.cancelled)
            if active.cancelled:
                return {"cancelled": True}
            if process.returncode:
                if log and stderr:
                    log.error("%s pid=%d stderr:\n%s", _RUNNER,
                              process.pid, stderr.rstrip())
                message = stderr.strip() or stdout.strip()
                raise SimulationError(message or tr(
                    "server.exitCode", code=process.returncode))
            if active.compile_only:
                return {"compiled": True}
            if staged.is_symlink() or not staged.is_file():
                raise SimulationError(tr("server.resultMissing", file=_RESULT))
            staged.replace(folder / _RESULT)
            # Report a model warning without forwarding arbitrary controller output.
            progress = active.progress.read()
            if isinstance(progress, dict) and isinstance(progress.get("warning"), str):
                return {"result": _RESULT, "warning": progress["warning"]}
            return {"result": _RESULT}


def _open_project(project: str | Path) -> tuple[ProjectStore, dict]:
    if not project:
        raise ValueError(tr("server.chooseRunProject"))
    store = ProjectStore(Path(project).expanduser(), root_is_project=True)
    return store, store.load(store.home)


def export_controller(project: str | Path, json_file: str | Path | None = None) -> Path:
    """Write the editable section of controller.py into a diagram and return its path."""
    if not project:
        raise ValueError(tr("server.chooseFolder"))
    source = Path(project).expanduser()
    if source.name == _CONTROLLER and not source.is_dir():
        source = source.parent
    folder = source.resolve()
    controller = _read_controller(folder)
    if controller is None:
        raise FileNotFoundError(folder / _CONTROLLER)
    code = extract_controller_code(controller)
    target = Path(json_file).expanduser(
    ) if json_file is not None else folder / _FILENAME
    target = target.parent.resolve() / target.name
    if target.suffix.lower() != ".json" or target.is_symlink():
        raise ValueError(tr("server.diagramTarget"))
    # Keep file-local IDs when updating a project. A new export carries all the
    # subsystem definitions, just like a JSON download from the editor.
    existing = target.exists()
    diagram, root, original = read_diagram_file(
        target if existing else folder / _FILENAME)
    diagram["controller_code"] = root["controller_code"] = code
    validate_diagram(diagram)
    raw = _encode(root if existing else diagram)
    if existing and raw == original:
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as staging:
        staged = Path(staging) / _FILENAME
        _stage_file(staged, raw)
        if existing and target.read_bytes() != original:
            raise RevisionConflict(tr("server.revisionConflict"))
        if not existing and target.exists():
            raise FileExistsError(target)
        _publish_diagram(staged, target)
    return target


def create_project_from_json(json_file: str | Path, project: str | Path) -> Path:
    """Copy a diagram and generate a runnable project using its embedded controller."""
    if not project:
        raise ValueError(tr("server.chooseFolder"))
    source = Path(json_file).expanduser()
    source = source.parent.resolve() / source.name
    diagram, _, raw = read_diagram_file(source)
    validate_diagram(diagram)
    folder = Path(project).expanduser().resolve()
    for name in (_FILENAME, _CONTROLLER, _RUNNER, _MODULE):
        target = folder / name
        if name == _FILENAME and target == source:
            continue
        if target.exists() or target.is_symlink():
            raise FileExistsError(target)
    created = not folder.exists()
    folder.mkdir(parents=True, exist_ok=True)
    try:
        _write(folder, diagram, asset_source=source.parent, source_json=raw)
    except Exception:
        if created and not any(folder.iterdir()):
            folder.rmdir()
        raise
    return folder


def compile_project(project: str | Path) -> dict:
    """Regenerate and compile a saved project as in the editor, keeping its last result."""
    print(tr("editor.compiling"), tr("editor.preparing"), flush=True)
    store, saved = _open_project(project)
    saved = store.save(**saved)
    output = store.run(saved["path"], saved["revision"], compile_only=True)
    print(tr("editor.file.compiled"), flush=True)
    return output


class _ProgressBar:
    def __init__(self):
        self.interactive = getattr(sys.stdout, "isatty", lambda: False)()
        self.width = max(1, min(32, shutil.get_terminal_size().columns - 10))
        self.pending = False

    def __call__(self, snapshot: dict) -> None:
        # A custom runner's incomplete progress report must not abort a calculation.
        if not isinstance(snapshot, dict):
            return
        completed, total = snapshot.get("completed"), snapshot.get("total")
        if type(completed) is not int or type(total) is not int or not 0 <= completed <= total:
            return
        # Truncate to tenths like the editor. A zero-step run is already complete.
        done = completed == total
        filled = self.width if done else self.width * completed // total
        percent = 100 if done else (1000 * completed // total) / 10
        bar = "#" * filled + "-" * (self.width - filled)
        prefix = "\r" if self.pending else ""
        suffix = " " + tr("editor.savingResults") if done else ""
        self.pending = self.interactive and not done
        print(f"{prefix}[{bar}] {percent:5g}%{suffix}",
              end="" if self.pending else "\n", flush=True)

    def finish(self) -> None:
        if self.pending:
            print(flush=True)


def run_simulation(project: str | Path) -> dict:
    """Run the saved scripts in a child process and print the editor's progress."""
    print(tr("editor.running"), tr("editor.preparing"), flush=True)
    store, saved = _open_project(project)
    progress = _ProgressBar()
    try:
        output = store.run(
            saved["path"], saved["revision"], on_progress=progress)
    finally:
        progress.finish()
    seconds = output["elapsedSeconds"]
    duration = tr("editor.lastRunShort") if seconds <= 1 else tr(
        "editor.lastRun", seconds=f"{seconds:.2f}")
    print(tr("editor.completed"), duration, flush=True)
    message = tr("editor.file.results", path=output["result"])
    if output.get("warning"):
        message += " " + output["warning"]
    print(message, flush=True)
    return output


class DesktopProjectStore(ProjectStore):
    """A native picker grants access to individual folders for one session."""

    def __init__(self, pick_folder: Callable[[str], Path | None], *,
                 move_to_trash: Callable[[Path], bool] | None = None, debug: bool = False):
        self._init_session(debug=debug)
        self._pick_folder = pick_folder
        self._move_to_trash = move_to_trash
        self._parents: dict[str, Path] = {}
        self._projects: dict[str, Path] = {}

    def pick(self, mode: str) -> str | None:
        if mode not in ("open", "parent"):
            raise ValueError(tr("server.pickerMode"))
        selected = self._pick_folder(mode)
        if selected is None:
            return None
        if not selected.is_absolute() or not selected.is_dir() or selected.is_symlink():
            raise ValueError(tr("server.regularFolder"))
        folder = selected.resolve(strict=True)
        path = folder.as_posix()
        if mode == "open":
            _load(folder, path)
        with self._lock:
            allowed = self._projects if mode == "open" else self._parents
            allowed[path] = folder
        return path

    def _registered(self, path: str, allowed: dict[str, Path]) -> Path:
        # Do not normalize, stat or even construct a filesystem path from API input.
        with self._lock:
            folder = allowed.get(path) if isinstance(path, str) else None
        if folder is None:
            raise PermissionError
        # A symlink or Windows junction may have replaced a selected directory.
        if not folder.is_dir() or folder.resolve(strict=True) != folder:
            raise FileNotFoundError(folder)
        return folder

    def _directory(self, path: str) -> Path:
        return self._registered(path, self._projects)

    def _destination(self, parent: str, name: str) -> Path:
        # Windows reserves device names even when followed by an extension.
        device = name.split(".", 1)[0].rstrip().upper()
        if (name.endswith(".") or any(c in '<>"|?*' for c in name)
                or re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]", device)):
            raise ValueError(tr("server.windowsName"))
        return self._registered(parent, self._parents) / name

    def _created_path(self, folder: Path) -> str:
        path = folder.as_posix()
        self._projects[path] = folder
        return path

    def folders(self, path: str = "") -> dict:
        raise PermissionError

    def project_names(self, parent: str) -> list[str]:
        """List only immediate projects, without granting access to open them."""
        directory = self._registered(parent, self._parents)
        return sorted(child.name for child in directory.iterdir() if _is_folder(child) and is_project(child))

    def delete_picked(self, path: str) -> None:
        """The Open picker grants access to one project without granting its parent."""
        with self._lock:
            folder = self._directory(path)
            _check_name(folder.name)
            self._delete_folder(folder)

    def _remove_project(self, folder: Path) -> None:
        if self._move_to_trash is None or not self._move_to_trash(folder):
            raise ValueError(tr("server.trashFailed"))
        # A replacement at the same path must not inherit an old picker grant.
        for allowed in (self._projects, self._parents):
            for path, registered in tuple(allowed.items()):
                if registered.is_relative_to(folder):
                    del allowed[path]

    def _project_folders(self, filename):
        with self._lock:
            paths = tuple(self._projects)
        for path in paths:
            try:
                yield path, self._directory(path)
            except OSError:
                continue


def save_view(store: ProjectStore, bridge: EditorBridge | None, path: str, **submitted) -> None:
    views = bridge.views(path, **submitted) if bridge else submitted
    store.save_views(path, **views)
    if bridge:
        for name, value in views.items():
            bridge.broadcast({"action": name, "path": path, name: value})


def create_projects_blueprint(root: Path | ProjectStore, *,
                              bridge: EditorBridge | None = None) -> Blueprint:
    from flask import Blueprint, Response, jsonify, request

    store = root if isinstance(root, ProjectStore) else ProjectStore(root)
    api = Blueprint("projects", __name__, url_prefix="/api")
    # The editor and mechanism viewer share the process-local mesh cache.
    # Never start a worker for projects without imported geometry.
    worker = ThreadPoolExecutor(
        max_workers=1, thread_name_prefix="mesh-preview")
    pending = None
    preload_lock = threading.Lock()

    def prepare(path, names, bundled):
        try:
            folder = None if bundled and not path else store._directory(path)
        except (ValueError, OSError):
            return  # The project may have moved since the editor opened it.
        for name in names:
            try:
                file = mesh_file(folder, name, bundled=bundled)
                if file is not None:
                    viewer_vertices(file, compress=True)
            except (ValueError, OSError):
                # An incomplete import must still open for editing. The viewer
                # checks the file again and reports errors in its own request.
                continue

    def preload(path, names, *, bundled=False):
        nonlocal pending
        unique = tuple(dict.fromkeys(names))
        with preload_lock:
            if pending is not None:
                pending.cancel()  # Supersede queued work on rapid saves.
            if unique:
                pending = worker.submit(prepare, path, unique, bundled)

    def opened(snapshot):
        preload(snapshot["path"], (b["mesh"]
                for b in mesh_blocks(snapshot["diagram"])))
        return snapshot

    if isinstance(store, DesktopProjectStore):
        @api.get("/desktop/projects")
        def desktop_projects():
            return {"projects": store.project_names(request.args.get("parent"))}, 200, {"Cache-Control": "no-store"}

        @api.post("/desktop/pick")
        def pick():
            body = request.get_json(silent=True)
            if not isinstance(body, dict) or body.keys() != {"mode"}:
                raise ValueError(tr("server.pickerRequest"))
            return {"path": store.pick(body["mode"])}

    @api.get("/folders")
    def folders():
        return store.folders(request.args.get("path", "")), 200, {"Cache-Control": "no-store"}

    @api.get("/projects/library")
    def library():
        diagram = store.load_library(request.args.get(
            "path"), request.args.get("name", ""))
        return {"diagram": diagram}, 200, {"Cache-Control": "no-store"}

    @api.get("/projects/example-meshes")
    def example_meshes():
        path = request.args.get("path")
        paths = example_mesh_paths(None if path == "" else store._directory(
            path), request.args.get("example"))
        preload(path, paths.values(), bundled=True)
        return paths, 200, {"Cache-Control": "no-store"}

    @api.get("/projects/mesh")
    def mesh():
        path = request.args.get("path")
        folder = store._directory(path) if path else None
        file = mesh_file(folder, request.args.get("file"), bundled=True)
        if file is None:
            return jsonify(None)
        model = load_mesh(file)
        if request.args.get("vertices") == "1":
            return Response(model.vertices, mimetype="application/octet-stream", headers={"Cache-Control": "no-store"})
        return model.metadata(), 200, {"Cache-Control": "no-store"}

    @api.get("/projects")
    def load():
        return opened(store.load(request.args.get("path")))

    @api.delete("/projects")
    def delete():
        body = request.get_json(silent=True)
        if isinstance(body, dict) and body.keys() == {"parent", "name"}:
            store.delete(body["parent"], body["name"])
        elif isinstance(store, DesktopProjectStore) and isinstance(body, dict) and body.keys() == {"path"}:
            store.delete_picked(body["path"])
        else:
            raise ValueError(tr("server.projectBody"))
        return {"deleted": True}

    @api.route("/projects", methods=["POST", "PUT"])
    def write():
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            raise ValueError(tr("server.projectBody"))
        path = body.get("sourcePath" if request.method == "POST" else "path")
        views = bridge.views(path, include_waveforms=not body.get(
            "beforeRun")) if bridge else {}
        views["example_navball"] = body.get("exampleNavball")
        if request.method == "POST":
            created = store.create(body.get("parent"), body.get("name"), body.get("diagram"),
                                   source_path=path, **views)
            return opened(created), 201
        return opened(store.save(path, body.get("diagram"), body.get("revision"), **views))

    @api.get("/projects/progress")
    def progress():
        snapshot = store.progress(request.args.get("path"))
        return {"progress": snapshot}, 200, {"Cache-Control": "no-store"}

    @api.post("/projects/cancel")
    def cancel():
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            raise ValueError(tr("server.cancelBody"))
        return {"cancelled": store.cancel(body.get("path"), body.get("runId"))}

    @api.post("/projects/compile", defaults={"compile_only": True})
    @api.post("/projects/run", defaults={"compile_only": False})
    def run(compile_only):
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            raise ValueError(tr("server.runBody"))
        path = body.get("path")
        output = store.run(path, body.get("revision"), body.get(
            "runId"), compile_only=compile_only)
        if bridge is not None and "result" in output:
            bridge.waveforms.simulation_complete(path)
        return output

    @api.errorhandler(SimulationError)
    def simulation_error(error):
        return {"error": str(error)}, 422

    @api.errorhandler(ValueError)
    def invalid(error):
        return {"error": str(error)}, 400

    @api.errorhandler(RevisionConflict)
    def conflict(error):
        return {"error": str(error)}, 409

    @api.errorhandler(OSError)
    def file_error(error):
        if isinstance(error, FileExistsError):
            return {"error": tr("server.nameExists")}, 409
        if isinstance(error, FileNotFoundError):
            return {"error": tr("server.folderMissing")}, 404
        if isinstance(error, PermissionError):
            return {"error": tr("server.accessDenied")}, 403
        return {"error": tr("server.fileError")}, 500

    return api
