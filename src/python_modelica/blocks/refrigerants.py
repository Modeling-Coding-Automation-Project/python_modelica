"""Project-wide working fluids for equilibrium two-phase networks (SI units)."""

from bisect import bisect_right
from functools import cache, lru_cache
import json
from math import isfinite, log
from pathlib import Path

import numpy as np

from ..i18n import tr
from . import water

_DATA = Path(__file__).with_name("refrigerant_data")
_CATALOG = {
    "Water": dict(minPressure=1000, maxPressure=10000000, pressure=101325, h=83600, U=430000),
    **json.loads((_DATA / "catalog.json").read_bytes()),
}


def fluid_options():
    """Only send the pressure limits and initial conditions to the editor."""
    fields = ("minPressure", "maxPressure", "pressure", "h", "U")
    return [dict(id=name, label=name, **{k: data[k] for k in fields}) for name, data in _CATALOG.items()]


def validate_fluid(name):
    if not isinstance(name, str) or name not in _CATALOG:
        raise ValueError(tr("server.twoPhaseFluid"))


def check_pressure(name, p):
    data = _CATALOG[name]
    if not data["minPressure"] <= p <= data["maxPressure"]:
        raise ValueError(tr("server.refrigerantPressure", fluid=name, pressure=p,
                            low=data["minPressure"], high=data["maxPressure"]))


@cache
def get_fluid(name="Water"):
    """Bind an immutable choice to a simulation, independent of other projects."""
    validate_fluid(name)
    return _Water() if name == "Water" else _Refrigerant(name)


class _Water:
    pressure = _CATALOG["Water"]["pressure"]
    h = _CATALOG["Water"]["h"]
    U = _CATALOG["Water"]["U"]
    saturation = staticmethod(water.saturation)
    properties = staticmethod(water.properties)
    receiver_state = staticmethod(water.receiver_state)


def _lerp(a, b, w):
    return a + w * (b - a)


def _interpolate(grid, values, x):
    """Local cubic Lagrange interpolation on four neighboring knots.

    With linear interpolation the small change in compressed liquid volume
    at fixed internal energy can have the wrong sign in a rigid tank.
    """
    start = min(max(bisect_right(grid, x) - 2, 0), len(grid) - 4)
    indices = range(start, start + 4)
    result = 0.
    for j in indices:
        weight = 1.
        for k in indices:
            if j != k:
                weight *= (x - grid[k]) / (grid[j] - grid[k])
        result = result + weight * values[j]
    return result


class _Refrigerant:
    def __init__(self, name):
        self.name = name
        data = _CATALOG[name]
        self.pressure, self.h, self.U = data["pressure"], data["h"], data["U"]
        self.low, self.high = data["minPressure"], data["maxPressure"]
        rows = json.loads((_DATA / (name + ".json")).read_bytes())
        self.log_p = tuple(log(row[0]) for row in rows)
        # Build two (T, h, v) branches per pressure, each starting at
        # saturation. The generator spaces temperatures quadratically.
        count = len(rows[0][1]) - 1
        fraction = np.linspace(0, 1, count)**2
        self.table = np.empty((len(rows), 2, count, 3))
        for i, (_, liquid, vapor) in enumerate(rows):
            for j, (branch, limit) in enumerate(((liquid, data["minT"]), (vapor, data["maxT"]))):
                self.table[i, j, :, 0] = _lerp(branch[0], limit, fraction)
                self.table[i, j, :, 1:] = branch[1:]
        # Vapor volume varies over several orders of magnitude.
        self.table[:, 1, :, 2] = np.log(self.table[:, 1, :, 2])

    @lru_cache(maxsize=128)
    def _isobar(self, p):
        check_pressure(self.name, p)
        liquid, vapor = _interpolate(self.log_p, self.table, log(p))
        vapor[:, 2] = np.exp(vapor[:, 2])
        return liquid, vapor

    def saturation(self, p):
        """Bubble temperature, liquid/vapor enthalpies and specific volumes."""
        liquid, vapor = self._isobar(p)
        bubble, hf, vf = liquid[0].tolist()
        _, hg, vg = vapor[0].tolist()
        return bubble, hf, hg, vf, vg

    def properties(self, p, h, *, trial=False):
        """Temperature, vapor mass fraction, specific volume from (p, h)."""
        if not isfinite(h) or h < 0:
            raise ValueError(tr("server.waterState"))
        liquid, vapor = self._isobar(p)
        bubble, hf, vf = liquid[0].tolist()
        dew, hg, vg = vapor[0].tolist()
        if hf <= h <= hg:
            x = float((h - hf) / (hg - hf))
            return _lerp(bubble, dew, x), x, _lerp(vf, vg, x)
        # Both single-phase branches must be ordered by increasing h.
        branch = vapor if h > hg else liquid[::-1]
        if not branch[0, 1] <= h <= branch[-1, 1]:
            bound = branch[-1 if h > hg else 0, 1]
            if not trial:
                raise ValueError(
                    tr("server.refrigerantEnthalpy", fluid=self.name, h=h, limit=bound))
            # Use the closest volume only for bracketing, never as a result.
            h = bound
        t, _, v = _interpolate(branch[:, 1], branch, h).tolist()
        return t, float(h > hg), v

    def receiver_state(self, mass, energy, volume):
        """Recover tank pressure from v(p, u + pv) = V/M within the table."""
        if mass <= 0 or energy < 0 or volume <= 0:
            raise ValueError(tr("server.waterState"))
        v, u = volume / mass, energy / mass
        low, high = self.low, self.high
        for _ in range(70):
            p = (low + high) / 2
            h = u + p * v
            _, _, current = self.properties(p, h, trial=True)
            if abs(current - v) <= 1e-12 * v:
                t, x, _ = self.properties(p, h)
                if 1e-11 < x < 1 - 1e-11:
                    _, hf, hg, vf, _ = self.saturation(p)
                    return p, h, t, x, (1 - x) * vf / v, hf, hg
                x = round(x)
                return p, h, t, x, 1 - x, h, h
            if current > v:
                low = p
            else:
                high = p
        raise ValueError(tr("server.refrigerantReceiver", fluid=self.name))
