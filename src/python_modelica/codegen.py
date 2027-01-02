"""Render and syntax-check Python files for a saved project."""

import json
from importlib.util import MAGIC_NUMBER, cache_from_source, module_from_spec, spec_from_file_location
import os
from pathlib import Path
from runpy import run_path
import sys

from jinja2 import Environment, FileSystemLoader, StrictUndefined

_ROOT = Path(__file__).resolve().parents[2]
EMBEDDED = _ROOT == Path(sys.executable).resolve().parent
_TEMPLATES = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "templates"),
    undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True, keep_trailing_newline=True,
)


def diagram_bytes(diagram: dict, *, include_views: bool = True) -> bytes:
    """Only model changes affect edit conflicts and generated simulator reuse."""
    if not include_views:
        diagram = {key: value for key, value in diagram.items(
        ) if key not in ("camera", "waveforms")}
    return (json.dumps(diagram, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def render_module(filename: str, *, folder: Path | None = None, **context) -> str:
    if folder is not None:
        # The embedded interpreter already lists its own package directory in
        # python313._pth. Never pin projects to an extracted version of the EXE.
        if EMBEDDED:
            context["root"] = None
        else:
            root = os.path.relpath(_ROOT, folder) if folder.is_relative_to(
                _ROOT) else str(_ROOT)
            context["root"] = repr(root)
    source = _TEMPLATES.get_template(filename + ".jinja").render(**context)
    compile(source, filename, "exec")
    return source


def render_runner(folder: Path) -> str:
    return render_module("run.py", folder=folder)


def load_script(path: Path) -> dict:
    """Load a fresh project namespace, reusing Compile's checked bytecode."""
    cache = Path(cache_from_source(str(path)))
    # A timestamp-based cache from a regular import could miss same-size
    # edits within a second. Only opt in for checked-hash .pyc files.
    checked = False
    if not cache.is_symlink() and not cache.parent.is_symlink() and cache.is_file():
        try:
            with cache.open("rb") as stream:
                checked = stream.read(8) == MAGIC_NUMBER + \
                    (3).to_bytes(4, "little")
        except OSError:
            pass
    if not checked:
        return run_path(str(path))
    # Unlike run_path on a .py file, the source loader validates the cached
    # hash and reads the bytecode even when the runner was started with -B.
    spec = spec_from_file_location(f"_pm_{path.stem}_{id(path)}", path)
    module = module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
        return vars(module)
    finally:
        sys.modules.pop(spec.name, None)
