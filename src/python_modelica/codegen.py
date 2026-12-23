"""Render and syntax-check Python files for a saved project."""

import json
import os
from pathlib import Path
import sys

from jinja2 import Environment, FileSystemLoader, StrictUndefined

_ROOT = Path(__file__).resolve().parents[2]
EMBEDDED = _ROOT == Path(sys.executable).resolve().parent
_TEMPLATES = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "templates"),
    undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True, keep_trailing_newline=True,
)


def diagram_bytes(diagram: dict, *, include_camera: bool = True) -> bytes:
    """Only model changes affect edit conflicts and generated simulator reuse."""
    if not include_camera and "camera" in diagram:
        diagram = {key: value for key, value in diagram.items() if key != "camera"}
    return (json.dumps(diagram, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def render_module(filename: str, *, folder: Path | None = None, **context) -> str:
    if folder is not None:
        # The embedded interpreter already lists its own package directory in
        # python313._pth. Never pin projects to an extracted version of the EXE.
        if EMBEDDED:
            context["root"] = None
        else:
            root = os.path.relpath(_ROOT, folder) if folder.is_relative_to(_ROOT) else str(_ROOT)
            context["root"] = repr(root)
    source = _TEMPLATES.get_template(filename + ".jinja").render(**context)
    compile(source, filename, "exec")
    return source


def render_runner(folder: Path) -> str:
    return render_module("run.py", folder=folder)
