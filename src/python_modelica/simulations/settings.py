"""Saved simulation settings and fixed-step time grids."""

from dataclasses import asdict, dataclass
from fractions import Fraction
import json
import math
from pathlib import Path

from ..i18n import tr
from ..validation import check_fields, check_number

DEFAULT_SETTINGS = {"time_step": 0.001, "end_time": 1.0, "solver": "rk4"}


def controller_stride(time_step, controller_time_step):
    """Validate the decimal periods without rounding a floating-point ratio."""
    check_number(controller_time_step, tr("server.controllerStep"))
    ratio = Fraction(str(controller_time_step)) / Fraction(str(time_step))
    if ratio <= 0 or ratio.denominator != 1:
        raise ValueError(tr("server.controllerStride"))
    return ratio.numerator


def validate_settings(settings):
    check_fields(settings, set(DEFAULT_SETTINGS), tr("server.settings"),
                 optional={"controller_time_step"})
    check_number(settings["time_step"], tr("server.timeStep"))
    check_number(settings["end_time"], tr("server.endTime"))
    if settings["time_step"] <= 0:
        raise ValueError(tr("server.positiveTimeStep"))
    if settings["end_time"] < 0:
        raise ValueError(tr("server.nonnegativeEndTime"))
    if settings["solver"] not in ("rk4", "euler"):
        raise ValueError(tr("server.solverChoice"))
    if "controller_time_step" in settings:
        controller_stride(settings["time_step"], settings["controller_time_step"])


@dataclass(frozen=True)
class SimulationSettings:
    """Fixed integration step and end time in seconds."""

    time_step: float = DEFAULT_SETTINGS["time_step"]
    end_time: float = DEFAULT_SETTINGS["end_time"]
    solver: str = DEFAULT_SETTINGS["solver"]
    controller_time_step: float | None = None

    def __post_init__(self):
        values = asdict(self)
        if self.controller_time_step is None:
            del values["controller_time_step"]
        validate_settings(values)

    @classmethod
    def from_json(cls, path: str | Path):
        diagram = json.loads(Path(path).read_text(encoding="utf-8"))
        values = diagram.get("settings", DEFAULT_SETTINGS)
        validate_settings(values)
        return cls(**values)


def count_steps(start_time: float, end_time: float, time_step: float) -> int:
    """Use decimal input to avoid extra steps at e.g. 0.07 / 0.01."""
    if not math.isfinite(time_step) or time_step <= 0:
        raise ValueError(tr("server.finiteTimeStep"))
    if not math.isfinite(end_time) or end_time < start_time:
        raise ValueError(tr("server.finiteEndTime"))
    duration = Fraction(str(end_time)) - Fraction(str(start_time))
    return math.ceil(duration / Fraction(str(time_step)))
