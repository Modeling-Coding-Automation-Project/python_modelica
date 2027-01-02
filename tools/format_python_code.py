"""Run autopep8 on Python sources and embedded Example and work controllers."""

import ast
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from textwrap import dedent, indent

if __package__:
    from . import _format_code as common
else:
    import _format_code as common


def autopep8_command(settings):
    if settings.get("autopep8.path"):
        return settings["autopep8.path"]
    python = settings.get("autopep8.interpreter") or [sys.executable]
    if not shutil.which(python[0]):
        python = [sys.executable]
    if settings.get("autopep8.importStrategy") == "useBundled":
        for base in (".vscode-server", ".vscode"):
            extensions = Path.home() / base / "extensions"
            versions = extensions.glob(
                "ms-python.autopep8-*/bundled/libs/autopep8.py")
            bundled = max(
                versions, key=lambda p: p.stat().st_mtime, default=None)
            if bundled:
                return [*python, str(bundled)]
        print("VS Code autopep8 bundle unavailable. Using the installed module.",
              file=sys.stderr)
    return [*python, "-m", "autopep8"]


def controller_files():
    # work is intentionally ignored by git. Only include its embedded code.
    for folder in ("src/python_modelica/examples", "work"):
        root = common.ROOT / folder
        for path in sorted(root.rglob("*.json")):
            if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
                continue
            raw = path.read_bytes()
            if b'"controller_code"' in raw:
                data = json.loads(raw)
                if (isinstance(data, dict) and isinstance(data.get("controller_code"), str)
                        and data["controller_code"].strip()):
                    yield path.relative_to(common.ROOT).as_posix()


# Match the indentation and surrounding statements of the generated method.
# This affects line wrapping and blank lines around local helper functions.
HEADER = ("class Controller:\n    def step(self, time):\n"
          "        controller = {}\n        # >>> 制御処理\n")
FOOTER = "        # <<< 制御処理\n        return controller\n"


def wrap_controller(code):
    body = dedent(code.replace("\r\n", "\n").replace("\r", "\n"))
    return HEADER + indent(body.removesuffix("\n"), "        ") + "\n" + FOOTER


def update_controller(path, original, formatted):
    diagram = json.loads(original)
    code = diagram["controller_code"]
    if not formatted.startswith(HEADER) or not formatted.endswith(FOOTER):
        raise ValueError(f"Unexpected controller layout in {path}")
    body = dedent(formatted[len(HEADER):-len(FOOTER)])
    if not code.endswith(("\r", "\n")):
        body = body.removesuffix("\n")
    if body == code:
        return False
    before = ast.parse(wrap_controller(code), filename=str(path))
    after = ast.parse(wrap_controller(body), filename=str(path))
    if ast.dump(before) != ast.dump(after):
        raise ValueError(
            f"Formatting changed the controller syntax tree in {path}")

    # Replace only the string token. Examples use several different JSON layouts.
    text = original.decode("utf-8")
    start = re.search(r'"controller_code"\s*:\s*', text).end()
    _, end = json.JSONDecoder().raw_decode(text, start)
    value = json.dumps(body, ensure_ascii=False)
    updated = (text[:start] + value + text[end:]).encode()
    diagram["controller_code"] = body
    if json.loads(updated) != diagram:
        raise ValueError(f"Ambiguous controller_code in {path}")
    if path.read_bytes() != original:
        raise ValueError(f"File changed during formatting: {path}")
    path.write_bytes(updated)
    return True


def format_python(settings, files):
    """Format Python sources and embedded controllers with the workspace autopep8 settings."""
    with TemporaryDirectory() as directory:
        sources = []
        controllers = []
        for name in files:
            if not name.endswith(".json"):
                sources.append(name)
                continue
            path = common.ROOT / name
            original = path.read_bytes()
            code = json.loads(original)["controller_code"]
            script = Path(directory) / f"controller_{len(controllers)}.py"
            script.write_text(wrap_controller(code), encoding="utf-8")
            sources.append(str(script))
            controllers.append((path, original, script))

        command = autopep8_command(settings)
        subprocess.run([*command, *settings.get("autopep8.args", []), "--in-place",
                        "--jobs", str(common.JOBS), "--", *sources],
                       cwd=common.ROOT, check=True)
        if controllers:
            changed = sum(update_controller(path, original, script.read_text(encoding="utf-8"))
                          for path, original, script in controllers)
            print(
                f"Updated {changed} of {len(controllers)} embedded controllers")


if __name__ == "__main__":
    common.main(format_python, {".py", ".pyi", ".pyw"},
                controller_files=controller_files)
