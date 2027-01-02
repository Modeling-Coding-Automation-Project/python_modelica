"""Shared workspace settings and source selection for the formatters."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
JOBS = 8


def workspace_settings():
    text = (ROOT / ".vscode/settings.json").read_text(encoding="utf-8-sig")
    # VS Code accepts comments and trailing commas. Leave quoted strings intact.
    string = r'"(?:\\.|[^"\\])*"'
    text = re.sub(f"({string})|//[^\\n]*|/\\*.*?\\*/",
                  r"\1", text, flags=re.DOTALL)
    return json.loads(re.sub(r",\s*(?=[}\]])", "", text))


def sources(suffixes):
    # Include new files, excluding ignored projects, build products and submodules.
    data = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT)
    for name in sorted(set(os.fsdecode(data).split("\0"))):
        path = ROOT / name
        if (path.suffix.lower() in suffixes and not path.is_symlink()
                and path.is_file() and path.resolve().is_relative_to(ROOT)):
            yield name


def main(formatter, suffixes, *, controller_files=None):
    parser = argparse.ArgumentParser(description=formatter.__doc__)
    parser.add_argument("--list-files", action="store_true",
                        help="List selected files without modifying them.")
    if controller_files:
        parser.add_argument("--controllers-only", action="store_true",
                            help="Only format controller_code in Example and work JSON files.")
    args = parser.parse_args()
    try:
        files = [] if controller_files and args.controllers_only else list(
            sources(suffixes))
        if controller_files:
            files.extend(controller_files())
        if args.list_files:
            for name in files:
                print(name)
        elif files:
            print(
                f"Formatting {len(files)} files with {JOBS} workers", flush=True)
            formatter(workspace_settings(), files)
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
    except (OSError, ValueError) as error:
        sys.exit(str(error))
