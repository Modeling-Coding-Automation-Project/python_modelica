"""Isothermal liquid properties in SI units, including entrained air.

The editor uses absolute pressures. The network methods accept gauge pressures.
"""

from dataclasses import dataclass
import math
import warnings

import numpy as np

from ..i18n import tr
from ..validation import check_number
from . import thermal_liquid_properties


_WATER = dict(density=998.21, bulk_modulus=2.1791e9,
              kinematic_viscosity=1.0034e-6)
_COMMON = dict(bulk_model="constant", bulk_gain=6, atmospheric_pressure=101325,
               minimum_pressure=1, pressure_check="error", air_fraction=.005,
               polytropic_index=1, air_density=1.225, dissolution=False, critical_pressure=3e6)


def _options():
    yield dict(id="Water", source="", temperature=False, defaults=_COMMON)
    yield dict(id="HydraulicOil", source="", temperature=True,
               defaults=dict(_COMMON, temperature=293.15))
    for info in thermal_liquid_properties.fluid_options():
        if info["id"] == "ConstantWater":
            continue
        if info["id"] == "Water":
            info["id"] = "WaterTemperature"
        defaults = dict(_COMMON, temperature=293.15)
        if "defaultFraction" in info:
            defaults.update(
                concentration=info["defaultFraction"], basis="mass")
        yield dict(info, temperature=True, defaults=defaults)
    yield dict(id="Custom", source="", temperature=False, defaults=_COMMON | _WATER)


_OPTIONS = {info["id"]: info for info in _options()}


def fluid_options():
    return [dict(info, defaults=info["defaults"].copy()) for info in _OPTIONS.values()]


def _reference(name, values):
    """Return air-free density, modulus and kinematic viscosity at the operating temperature."""
    if name in ("Water", "Custom"):
        data = _WATER if name == "Water" else values
        return data["density"], data["bulk_modulus"], data["kinematic_viscosity"], None, None
    t = values["temperature"]
    if name == "HydraulicOil":
        # Tait density and Walther viscosity.
        low, high = 253.15, 373.15
        if not low <= t <= high:
            raise ValueError(tr("server.thermalLiquidTemperature", fluid=name, temperature=t,
                                low=low, high=high))
        p = values["atmospheric_pressure"]
        k = 8.4e9 * math.exp(-.0058 * t)
        factor = 1 - math.log1p(11.9 * p / k) / 11.9
        if factor <= 0:
            raise ValueError(tr("server.isothermalLiquidSettings"))
        rho = 870 / ((1 + .00077 * (t - 273.15)) * factor)
        bulk = (k + 11.9 * p) * factor  # rho / (d rho / dp)
        nu = (10**(10**(9.32 - 3.65 * math.log10(t))) - .7) * 1e-6
        return rho, bulk, nu, low, high
    fluid = thermal_liquid_properties.get_fluid(
        "Water" if name == "WaterTemperature" else name,
        values.get("concentration"), values.get("basis", "mass"))
    props = fluid.properties(t)
    return props["density"], props["bulk_modulus"], props["kinematic_viscosity"], fluid.minT, fluid.maxT


def get_fluid(config):
    """Validate the project settings and resolve the reference properties once."""
    invalid = tr("server.isothermalLiquidSettings")
    if not isinstance(config, dict) or not isinstance(config.get("fluid"), str) or config["fluid"] not in _OPTIONS:
        raise ValueError(invalid)
    name = config["fluid"]
    defaults = _OPTIONS[name]["defaults"]
    if not config.keys() <= defaults.keys() | {"fluid"}:
        raise ValueError(invalid)
    values = defaults | config
    for key, default in defaults.items():
        if type(default) in (int, float):
            check_number(values[key], tr(
                "server.isothermalLiquidFraction") if key == "concentration" else key)
            values[key] = float(values[key])
            if key not in ("air_fraction", "concentration") and values[key] <= 0:
                raise ValueError(
                    tr("server.isothermalLiquidPositive", key=key))
    if (values["bulk_model"] not in ("constant", "linear")
            or values["pressure_check"] not in ("error", "warning", "none")
            or type(values["dissolution"]) is not bool):
        raise ValueError(invalid)
    p0, p_min = values["atmospheric_pressure"], values["minimum_pressure"]
    fraction = values["air_fraction"]
    if not 0 <= fraction <= 1 or (values["dissolution"] and (fraction == 1 or values["critical_pressure"] <= p0)):
        raise ValueError(tr("server.isothermalLiquidAir"))
    rho, bulk, nu, low, high = _reference(name, values)
    if not all(math.isfinite(x) and x > 0 for x in (rho, bulk, nu, rho * nu)):
        raise ValueError(invalid)
    gain = values["bulk_gain"] if values["bulk_model"] == "linear" else 0
    if p_min > p0 or bulk + gain * (p_min - p0) <= 0:
        raise ValueError(tr("server.isothermalLiquidMinimum"))
    return IsothermalLiquid(rho, bulk, nu, low, high, p0, p_min, values["pressure_check"], gain,
                            fraction, values["polytropic_index"], values["air_density"],
                            values["critical_pressure"] if values["dissolution"] else None)


@dataclass(frozen=True)
class IsothermalLiquid:
    reference_density: float
    reference_bulk_modulus: float
    kinematic_viscosity: float
    minT: float | None
    maxT: float | None
    atmospheric_pressure: float
    minimum_pressure: float
    pressure_check: str
    bulk_gain: float
    air_fraction: float
    polytropic_index: float
    air_density: float
    critical_pressure: float | None

    def check_pressure(self, gauge_pressure):
        # During a nonlinear junction solve trial pressures may be out of
        # range. Only check actual pressures, not each trial evaluation.
        if self.pressure_check == "none":
            return
        low = gauge_pressure if np.isscalar(
            gauge_pressure) else np.min(gauge_pressure)
        if low < self.minimum_pressure - self.atmospheric_pressure:
            if self.pressure_check == "error":
                raise ValueError(tr("server.isothermalLiquidPressure", pressure=self.atmospheric_pressure + low,
                                    low=self.minimum_pressure))
            message = tr("server.isothermalLiquidWarning",
                         low=self.minimum_pressure)
            warnings.warn(message, RuntimeWarning, stacklevel=2)
            return message

    def _properties(self, gauge_pressure):
        # Avoid NumPy dispatch at each scalar RK stage, but support
        # vectorized measurements on a complete pressure history.
        if np.isscalar(gauge_pressure):
            lib, lower, upper = math, min, max
            gauge_pressure = float(gauge_pressure)
        else:
            lib, lower, upper = np, np.minimum, np.maximum
            gauge_pressure = np.asarray(gauge_pressure)
        p0 = self.atmospheric_pressure
        p = upper(p0 + gauge_pressure, self.minimum_pressure)
        dp = p - p0
        k0, gain = self.reference_bulk_modulus, self.bulk_gain
        # Integrate d(log rho_L)/dp = 1 / (k0 + gain * dp).
        log_ratio = lib.log1p(gain * dp / k0) / gain if gain else dp / k0
        liquid_bulk = k0 + gain * dp
        a = self.air_fraction
        if not a:
            return self.reference_density * lib.exp(log_ratio), liquid_bulk

        # Start with one cubic metre of mixture at p0. Dissolved air
        # contributes mass but no separate gas volume.
        liquid = (1 - a) * lib.exp(-log_ratio)
        air = a * (p0 / p)**(1 / self.polytropic_index)
        theta, slope = 1, 0
        if self.critical_pressure is not None:
            # Smoothly decrease the free gas fraction from 1 to 0, with
            # zero derivative at both endpoints.
            span = self.critical_pressure - p0
            s = lower(1, upper(0, dp / span))
            theta = (1 - s)**2 * (1 + 2 * s)
            slope = -6 * s * (1 - s) / span
        volume = liquid + air * theta
        mass = (1 - a) * self.reference_density + a * self.air_density
        # Effective modulus = -V / (dV/dp), including gas dissolution.
        compliance = liquid / liquid_bulk + air * \
            (theta / (self.polytropic_index * p) - slope)
        return mass / volume, volume / compliance

    def density(self, gauge_pressure):
        return self._properties(gauge_pressure)[0]

    def bulk_modulus(self, gauge_pressure):
        return self._properties(gauge_pressure)[1]

    def preview(self, absolute_pressure):
        check_number(absolute_pressure, "p")
        gauge = absolute_pressure - self.atmospheric_pressure
        self.check_pressure(gauge)
        try:
            rho, bulk = self._properties(gauge)
            viscosity = rho * self.kinematic_viscosity
        except ArithmeticError:
            raise ValueError(tr("server.isothermalLiquidSettings")) from None
        if not all(math.isfinite(x) and x > 0 for x in (rho, bulk, viscosity)):
            raise ValueError(tr("server.isothermalLiquidSettings"))
        return dict(density=rho, viscosity=viscosity,
                    kinematic_viscosity=self.kinematic_viscosity, bulk_modulus=bulk,
                    reference_density=self.reference_density, reference_bulk_modulus=self.reference_bulk_modulus,
                    minT=self.minT, maxT=self.maxT)
