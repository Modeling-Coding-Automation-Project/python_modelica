"""Temperature-dependent properties for incompressible Thermal Liquid networks.

Tables use SI units. Only the offline generator requires CoolProp.
"""
from functools import lru_cache
import json
from pathlib import Path

import numpy as np
from numpy.polynomial import Chebyshev, Polynomial

from ..i18n import tr
from ..validation import check_number


_DATA = Path(__file__).with_name("thermal_liquid_data")
_MIXTURES = json.loads((_DATA / "mixtures.json").read_bytes())
_REFERENCE = 273.15


def _solution(source, max_pressure=50e6, *, default=.1, volume=None):
    fit = _MIXTURES[source]
    data = dict(source=source, maxP=max_pressure,
                maxFraction=fit["xmax"], defaultFraction=default)
    if volume:
        data.update(
            volume=True, minVolumeFraction=_MIXTURES[volume]["xmin"], volumeSource=volume)
    return data


_OPTIONS = {
    "ConstantWater": dict(source=""),
    "Water": dict(source="HEOS Water", maxP=22.065e6),
    "Seawater": _solution("MITSW", 12e6, default=.035),
    "EthyleneGlycol": _solution("MEG", volume="AEG"),
    "PropyleneGlycol": _solution("MPG", volume="APG"),
    "Glycerol": _solution("MGL"),
    "Diesel": dict(source="HEOS n-Dodecane", maxP=2.29e6),
    "JetA": dict(source="FuelLib POSF10325", maxP=2.51e6),
    "SAE5W30": dict(source="TX22", maxP=100e6),
}


def fluid_options():
    return [dict(id=name, **options) for name, options in _OPTIONS.items()]


def validate_fluid(name, concentration=None, basis="mass"):
    if not isinstance(name, str) or name not in _OPTIONS:
        raise ValueError(tr("server.thermalLiquidFluid"))
    info = _OPTIONS[name]
    if basis != "mass" and not (basis == "volume" and info.get("volume")):
        raise ValueError(tr("server.thermalLiquidBasis", fluid=name))
    if concentration is not None:
        if "maxFraction" not in info:
            raise ValueError(tr("server.thermalLiquidPure", fluid=name))
        check_number(concentration, tr("server.thermalLiquidFraction"))
        low = info["minVolumeFraction"] if basis == "volume" else 0
        if not low <= concentration <= info["maxFraction"]:
            raise ValueError(tr("server.thermalLiquidRange",
                             fluid=name, low=low, high=info["maxFraction"]))


def get_fluid(name="ConstantWater", concentration=None, basis="mass"):
    validate_fluid(name, concentration, basis)
    if concentration is None:
        concentration = _OPTIONS[name].get("defaultFraction")
    return _build(name, concentration, basis)


@lru_cache(maxsize=64)
def _build(name, concentration, basis):
    info = _OPTIONS[name]
    if name == "ConstantWater":
        return _ConstantWater()
    if concentration is None:
        data = np.array(json.loads((_DATA / f"{name}.json").read_bytes()))
    else:
        source = info["volumeSource"] if basis == "volume" else info["source"]
        data = _mixture_table(source, concentration)
    return _Liquid(name, data)


class _ConstantWater:
    @staticmethod
    def density(t):
        return 1000. + 0 * t

    @staticmethod
    def capacity(t):
        return 4180000. + 0 * t

    @staticmethod
    def energy(t):
        return 4180000. * (t - _REFERENCE)

    @staticmethod
    def temperature(energy):
        return energy / 4180000. + _REFERENCE

    @staticmethod
    def viscosity(t):
        return .001 + 0 * t


def _mixture_table(source, fraction):
    fit = _MIXTURES[source]
    dx = fraction - fit["xbase"]

    def coefficients(key):
        # Each row is a polynomial in concentration. Its value is the
        # coefficient of one temperature basis function.
        return np.polynomial.polynomial.polyval(dx, np.array(fit[key]).T)

    freeze = coefficients("T_freeze")[0]
    if fit["xid"] == "volume":
        freeze = np.exp(freeze)
    low = max(fit["Tmin"], freeze)
    # Keep 0 °C on the grid as the energy datum. The concentration fit can
    # predict a freezing point slightly above 0 °C at zero concentration.
    low = min(low, _REFERENCE)
    high = 373.15 if source == "MGL" else fit["Tmax"]
    grid = np.arange(int(low), int(high) + 1) + .15
    t = np.r_[low, grid[grid > low + 1e-8]]

    def evaluate(key, order=1):
        coeffs = coefficients(key)
        if key in ("density", "specific_heat"):
            curve = Chebyshev(coeffs, domain=[fit["Tmin"], fit["Tmax"]])
        else:
            curve = Polynomial(coeffs)
        limit = fit["Tmax"]
        x = t if isinstance(curve, Chebyshev) else t - fit["Tbase"]
        values = curve(x)
        if high > limit:
            # MGL ends at 40 °C. Continue density quadratically, cp and
            # conductivity linearly and dynamic viscosity in log space.
            d = t[t > limit] - limit
            end = limit if isinstance(
                curve, Chebyshev) else limit - fit["Tbase"]
            extension = curve(end) + d * curve.deriv()(end)
            if order == 2:
                extension += .5 * d**2 * curve.deriv(2)(end)
            values[t > limit] = extension
        return values

    p_min = np.exp(evaluate("saturation_pressure")
                   ) if "saturation_pressure" in fit else np.full_like(t, 10000.)
    return np.column_stack((t, evaluate("density", 2), evaluate("specific_heat"),
                            np.exp(evaluate("viscosity")), evaluate(
                                "conductivity"),
                            np.full_like(t, 2.1791e9), p_min))


def _integral(t, values):
    """Integral of a piecewise linear curve relative to 0 °C."""
    area = np.r_[0., np.cumsum(np.diff(t) * (values[:-1] + values[1:]) / 2)]
    if t[0] > _REFERENCE:  # Water starts at the triple point.
        return area + values[0] * (t[0] - _REFERENCE)
    return area - np.interp(_REFERENCE, t, area)


class _Liquid:
    def __init__(self, name, data):
        self.name = name
        self.t, self.rho, self.cp, self.mu, self.k, self.bulk, self.minimum_p, *heos = data.T
        self.minT, self.maxT = float(self.t[0]), float(self.t[-1])
        self.log_mu = np.log(self.mu)
        self.cv = self.rho * self.cp
        self.slope = np.diff(self.cv) / np.diff(self.t)
        self.e = _integral(self.t, self.cv)
        if heos:
            self.u, self.alpha = heos
        else:
            # Incompressible fits omit pressure work.
            self.u = _integral(self.t, self.cp)
            self.alpha = -np.gradient(self.rho, self.t,
                                      edge_order=2) / self.rho

    def _check(self, t):
        if np.ndim(t) == 0:
            if self.minT <= t <= self.maxT:
                return
        else:
            t = np.asarray(t)
            bad = t[~((self.minT <= t) & (t <= self.maxT))]
            if not bad.size:
                return
            t = bad[0]
        raise ValueError(tr("server.thermalLiquidTemperature", fluid=self.name, temperature=t,
                            low=round(self.minT, 5), high=self.maxT))

    def check_state(self, temperature, absolute_pressure):
        self._check(temperature)
        low = np.interp(temperature, self.t, self.minimum_p)
        high = _OPTIONS[self.name]["maxP"]
        if not low <= absolute_pressure <= high:
            raise ValueError(tr("server.thermalLiquidPressure", fluid=self.name, pressure=absolute_pressure,
                                temperature=temperature, low=round(low, 4), high=high))

    def density(self, t):
        self._check(t)
        return np.interp(t, self.t, self.rho)

    def capacity(self, t):
        self._check(t)
        return np.interp(t, self.t, self.cv)

    def viscosity(self, t):
        self._check(t)
        return np.exp(np.interp(t, self.t, self.log_mu))

    def energy(self, t):
        self._check(t)
        i = np.searchsorted(self.t[1:-1], t)
        dt = t - self.t[i]
        return self.e[i] + dt * (self.cv[i] + .5 * self.slope[i] * dt)

    def temperature(self, energy):
        # Invert the very same integral, using the cancellation-free root.
        i = np.searchsorted(self.e[1:-1], energy)
        de = energy - self.e[i]
        if not np.all((de >= -1e-4) & (energy <= self.e[-1] + 1e-4)):
            raise ValueError(tr("server.thermalLiquidEnergy", fluid=self.name))
        c = self.cv[i]
        t = self.t[i] + 2 * de / (c + np.sqrt(c * c + 2 * self.slope[i] * de))
        return np.clip(t, self.minT, self.maxT)

    def properties(self, t):
        """Thermophysical data for the editor at one temperature, in SI."""
        check_number(t, "T")
        self._check(t)

        def at(values):
            return float(np.interp(t, self.t, values))

        rho, mu = at(self.rho), float(self.viscosity(t))
        return dict(density=rho, specific_heat=at(self.cp), viscosity=mu, kinematic_viscosity=mu / rho,
                    conductivity=at(self.k), expansion=at(self.alpha), bulk_modulus=at(self.bulk),
                    internal_energy=at(self.u), minT=self.minT, maxT=self.maxT,
                    minPressure=at(self.minimum_p), maxPressure=_OPTIONS[self.name]["maxP"])
