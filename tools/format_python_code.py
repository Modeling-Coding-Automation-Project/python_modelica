"""Run autopep8 on the repository's Python sources."""

from pathlib import Path
import shutil
import subprocess
import sys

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


def format_python(settings, files):
    """Format Python sources in place with the workspace autopep8 settings."""
    command = autopep8_command(settings)
    subprocess.run([*command, *settings.get("autopep8.args", []), "--in-place",
                    "--jobs", str(common.JOBS), "--", *files],
                   cwd=common.ROOT, check=True)


if __name__ == "__main__":
    common.main(format_python, {".py", ".pyi", ".pyw"})
