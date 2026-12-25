"""Exchange a small, per-run progress snapshot between Flask and run.py."""

import json
from pathlib import Path
from time import monotonic

PROGRESS_ENV = "PYTHON_MODELICA_PROGRESS"
RESULT_ENV = "PYTHON_MODELICA_STAGED_RESULT"


class RunProgress:
    """Keep progress separate from the project's outputs and the controller's stdout."""

    def __init__(self, path: Path):
        self.path = path
        self._next = 0.0

    def report(self, completed: int, total: int, *, warning: str | None = None) -> None:
        now = monotonic()
        if completed != total and now < self._next:
            return
        # Sample more often than the one-second UI timer so it gets a fresh count.
        self._next = now + 0.2
        temporary = self.path.with_suffix(".tmp")
        snapshot = {"completed": completed, "total": total}
        if warning:
            snapshot["warning"] = warning
        try:
            temporary.write_text(json.dumps(snapshot), encoding="ascii")
            temporary.replace(self.path)
        except OSError:
            # A progress update must never interrupt the simulation.
            pass

    def read(self) -> dict | None:
        try:
            return json.loads(self.path.read_text(encoding="ascii"))
        except (OSError, ValueError):
            return None
