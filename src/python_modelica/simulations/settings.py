"""Saved simulation settings and the output time grid shared by all solvers."""

from dataclasses import asdict, dataclass, field
from fractions import Fraction
import json
import math
from pathlib import Path

from ..blocks import gas_properties, isothermal_liquid_properties, thermal_liquid_properties
from ..blocks.refrigerants import validate_fluid
from ..i18n import tr
from ..validation import check_fields, check_number

DEFAULT_SETTINGS = {"time_step": 0.001, "end_time": 1.0,
                    "solver": "rk4", "simulation_mode": "normal"}
ADAPTIVE_SOLVERS = {"rk45": "RK45", "radau": "Radau"}
DEFAULT_GRAVITY = 9.80665
DOMAINS = {"electrical", "threePhase", "thermal", "translational", "rotational", "multibody",
           "isothermalLiquid", "thermalLiquid", "twoPhaseFluid", "gas"}


def _stride(base, period, error):
    ratio = Fraction(str(period)) / Fraction(str(base))
    if ratio <= 0 or ratio.denominator != 1:
        raise ValueError(tr(error))
    return ratio.numerator


def controller_stride(time_step, controller_time_step):
    """Validate the decimal periods without rounding a floating-point ratio."""
    check_number(controller_time_step, tr("server.controllerStep"))
    return _stride(time_step, controller_time_step, "server.controllerStride")


def _domain_strides(base, periods):
    if not isinstance(periods, dict) or not periods.keys() <= DOMAINS:
        raise ValueError(tr("server.domainChoice"))
    strides = {}
    for domain, period in periods.items():
        check_number(period, domain)
        strides[domain] = _stride(base, period, "server.domainStride")
    return strides


def domain_strides(settings):
    """Unspecified domains use the base clock."""
    return _domain_strides(settings.time_step, settings.domain_time_steps or {})


def validate_settings(settings):
    check_fields(settings, {"time_step", "end_time", "solver"}, tr("server.settings"),
                 optional={"simulation_mode", "controller_time_step", "gravity", "max_step", "rtol", "atol",
                           "output_interval", "domain_time_steps", "two_phase_fluid", "isothermal_liquid",
                           "thermal_liquid_fluid", "thermal_liquid_concentration", "thermal_liquid_basis", "gas"})
    if "gas" in settings:
        gas_properties.get_fluid(settings["gas"])
    if "isothermal_liquid" in settings:
        isothermal_liquid_properties.get_fluid(settings["isothermal_liquid"])
    if "thermal_liquid_concentration" in settings:
        check_number(settings["thermal_liquid_concentration"], tr(
            "server.thermalLiquidFraction"))
    thermal_liquid_properties.validate_fluid(
        settings.get("thermal_liquid_fluid", "ConstantWater"),
        settings.get("thermal_liquid_concentration"), settings.get("thermal_liquid_basis", "mass"))
    if "two_phase_fluid" in settings:
        validate_fluid(settings["two_phase_fluid"])
    if "simulation_mode" in settings and settings["simulation_mode"] not in ("normal", "numba", "cpp"):
        raise ValueError(tr("server.simulationModeChoice"))
    if "gravity" in settings:
        check_number(settings["gravity"], tr("server.gravity"))
        if settings["gravity"] < 0:
            raise ValueError(tr("server.negativeGravity"))
    check_number(settings["time_step"], tr("server.timeStep"))
    check_number(settings["end_time"], tr("server.endTime"))
    if settings["time_step"] <= 0:
        raise ValueError(tr("server.positiveTimeStep"))
    if settings["end_time"] < 0:
        raise ValueError(tr("server.nonnegativeEndTime"))
    if settings["solver"] not in ("rk4", "euler", *ADAPTIVE_SOLVERS):
        raise ValueError(tr("server.solverChoice"))
    for key in ("max_step", "rtol", "atol", "output_interval"):
        if key in settings:
            check_number(settings[key], key)
            if settings[key] <= 0:
                raise ValueError(tr("server.positiveSolverOption", key=key))
    if "controller_time_step" in settings:
        controller_stride(settings["time_step"],
                          settings["controller_time_step"])
    if "domain_time_steps" in settings:
        _domain_strides(settings["time_step"], settings["domain_time_steps"])


@dataclass(frozen=True)
class SimulationSettings:
    """Fixed solvers log every time_step. Adaptive solvers can log independently."""

    time_step: float = DEFAULT_SETTINGS["time_step"]
    end_time: float = DEFAULT_SETTINGS["end_time"]
    solver: str = DEFAULT_SETTINGS["solver"]
    controller_time_step: float | None = None
    gravity: float = DEFAULT_GRAVITY
    max_step: float | None = None
    rtol: float = 1e-6
    atol: float = 1e-9
    simulation_mode: str = DEFAULT_SETTINGS["simulation_mode"]
    output_interval: float | None = None
    domain_time_steps: dict[str, float] | None = None
    two_phase_fluid: str = "Water"
    isothermal_liquid: dict = field(default_factory=lambda: {"fluid": "Water"})
    thermal_liquid_fluid: str = "ConstantWater"
    thermal_liquid_concentration: float | None = None
    thermal_liquid_basis: str = "mass"
    gas: dict = field(default_factory=gas_properties.defaults)

    def __post_init__(self):
        if self.max_step is None:
            object.__setattr__(self, "max_step", self.time_step)
        values = asdict(self)
        for key in ("controller_time_step", "output_interval", "domain_time_steps",
                    "thermal_liquid_concentration"):
            if values[key] is None:
                del values[key]
        validate_settings(values)

    @classmethod
    def from_json(cls, path: str | Path):
        diagram = json.loads(Path(path).read_text(encoding="utf-8"))
        values = diagram.get("settings")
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
