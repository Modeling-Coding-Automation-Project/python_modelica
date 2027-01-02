"""Fixed-composition ideal gas with temperature-dependent heat capacities.

The scalar runtime uses SI quantities. Pressure is absolute. The reference
enthalpy is zero at 293.15 K or the closest valid table temperature.
"""

from bisect import bisect_right
import math

import numpy as np

from ..i18n import tr
from ..validation import check_fields, check_number


# Temperatures [K] shared by the component heat capacity tables [J/(kg·K)].
_T = (200, 250, 300, 400, 500, 600, 700, 800, 900, 1000,
      1200, 1400, 1600, 1800, 2000, 2250, 2500, 2750, 3000)
_COMPONENTS = (
    ("N2", .75, 296.804743,
     (1039.054, 1039.151, 1039.688, 1044.098, 1055.995, 1074.815, 1097.825, 1122.111, 1145.530,
      1167.171, 1203.861, 1232.181, 1253.922, 1270.772, 1284.031, 1296.971, 1307.051, 1315.125, 1321.771)),
    ("O2", .15, 259.838181,
     (910.221, 912.788, 918.394, 941.119, 971.650, 1002.853, 1030.968, 1054.572, 1073.836,
      1090.120, 1115.509, 1134.033, 1150.295, 1165.745, 1180.787, 1199.084, 1216.707, 1233.518, 1249.415)),
    ("CO2", .10, 188.925346,
     (735.323, 791.374, 845.729, 939.005, 1013.973, 1075.280, 1126.151, 1168.665, 1204.254,
      1234.023, 1280.341, 1313.317, 1337.740, 1356.377, 1370.945, 1385.113, 1396.127, 1404.969, 1412.336)),
)


def defaults():
    """Return fresh, JSON-compatible component tables for each project."""
    return {"components": [dict(name=name, fraction=y, R=r, cp=[[t, cp] for t, cp in zip(_T, values)])
                           for name, y, r, values in _COMPONENTS]}


def get_fluid(config):
    label = tr("server.gasSettings")
    components = check_fields(config, {"components"}, label)["components"]
    if not isinstance(components, list) or len(components) != 3:
        raise ValueError(tr("server.gasComponents"))
    active = []
    for c in components:
        check_fields(c, {"name", "fraction", "R", "cp"}, label)
        name, y, r, table = c["name"], c["fraction"], c["R"], c["cp"]
        check_number(y, label)
        check_number(r, label)
        if not isinstance(name, str) or not name.strip() or r <= 0:
            raise ValueError(tr("server.gasComponents"))
        if not 0 <= y <= 1:
            raise ValueError(tr("server.gasFractions"))
        if not isinstance(table, list) or not 2 <= len(table) <= 512:
            raise ValueError(tr("server.gasTable", name=name))
        previous = 0
        for pair in table:
            if not isinstance(pair, list) or len(pair) != 2:
                raise ValueError(tr("server.gasTable", name=name))
            t, cp = pair
            check_number(t, name)
            check_number(cp, name)
            if t <= previous or cp <= r:
                raise ValueError(tr("server.gasTable", name=name))
            previous = t
        if y > 0:
            ts, cs = np.asarray(table, dtype=float).T
            active.append((y, r, ts, cs))
    total = sum(y for y, *_ in active)
    if abs(total - 1) > 1e-8:
        raise ValueError(tr("server.gasFractions"))

    # The union of knots preserves every component's piecewise linear cp
    # exactly. Extrapolation is excluded, even when the tables differ.
    low = max(t[0] for _, _, t, _ in active)
    high = min(t[-1] for _, _, t, _ in active)
    if low >= high:
        raise ValueError(tr("server.gasOverlap"))
    knots = sorted({float(t)
                   for _, _, ts, _ in active for t in ts if low <= t <= high})
    try:
        with np.errstate(over="raise", invalid="raise"):
            gas_constant = sum(y * r for y, r, _, _ in active) / total
            cp = sum(y * np.interp(knots, ts, cs)
                     for y, _, ts, cs in active) / total
            return _Gas(gas_constant, knots, cp.tolist())
    except ArithmeticError as error:
        raise ValueError(tr("server.gasState")) from error


class _Gas:
    def __init__(self, r, knots, cp):
        self.R, self._t, self._cp = r, knots, cp
        self.min_temperature, self.max_temperature = knots[0], knots[-1]
        self.reference_temperature = min(knots[-1], max(knots[0], 293.15))
        self._slope = []
        self._h, self._s = [0.], [0.]
        for i, t in enumerate(knots[1:]):
            dt = t - knots[i]
            b = (cp[i + 1] - cp[i]) / dt
            self._slope.append(b)
            self._h.append(self._h[i] + (cp[i] + cp[i + 1]) * .5 * dt)
            self._s.append(self._s[i] + (cp[i] - b * knots[i])
                           * math.log1p(dt / knots[i]) + b * dt)
        offset = self.h(self.reference_temperature)
        self._h = [h - offset for h in self._h]
        self._u = [h - r * t for h, t in zip(self._h, knots)]
        if (not r > 0 or not min(cp) > r or
                any(not all(map(math.isfinite, values)) or any(x >= y for x, y in zip(values, values[1:]))
                    for values in (self._s, self._h, self._u))):
            raise ValueError(tr("server.gasState"))

    def _out_of_range(self):
        return ValueError(tr("server.gasRange", low=self.min_temperature, high=self.max_temperature))

    def _segment(self, t):
        if not self.min_temperature <= t <= self.max_temperature:
            raise self._out_of_range()
        return min(len(self._slope) - 1, bisect_right(self._t, t) - 1)

    def cp(self, t):
        i = self._segment(t)
        return self._cp[i] + (t - self._t[i]) * self._slope[i]

    def cv(self, t):
        return self.cp(t) - self.R

    def gamma(self, t):
        cp = self.cp(t)
        return cp / (cp - self.R)

    def h(self, t):
        i = self._segment(t)
        dt = t - self._t[i]
        return self._h[i] + dt * (self._cp[i] + .5 * dt * self._slope[i])

    def u(self, t):
        return self.h(t) - self.R * t

    def entropy(self, t):
        """Thermal part of specific entropy, integral of cp(T)/T from the first knot."""
        i = self._segment(t)
        t0, b = self._t[i], self._slope[i]
        return self._s[i] + (self._cp[i] - b * t0) * math.log1p((t - t0) / t0) + b * (t - t0)

    def _inverse(self, value, axis, subtract):
        if not axis[0] - 1e-8 <= value <= axis[-1] + 1e-8:
            raise self._out_of_range()
        i = min(len(axis) - 2, max(0, bisect_right(axis, value) - 1))
        delta, c = value - axis[i], self._cp[i] - subtract
        # Stable positive root, also valid for a constant heat capacity.
        dt = 2 * delta / \
            (c + math.sqrt(max(0., c * c + 2 * self._slope[i] * delta)))
        return min(self._t[i + 1], max(self._t[i], self._t[i] + dt))

    def temperature(self, h):
        return self._inverse(h, self._h, 0.)

    def temperature_u(self, u):
        return self._inverse(u, self._u, self.R)

    def isentropic(self, t, pressure_ratio):
        """Final temperature satisfying delta_s_thermal = R ln(p2/p1)."""
        if not (0 < pressure_ratio < math.inf):
            raise ValueError(tr("server.gasState"))
        s = self.entropy(t) + self.R * math.log(pressure_ratio)
        if not -1e-10 <= s <= self._s[-1] + 1e-10:
            raise self._out_of_range()
        i = min(len(self._s) - 2, max(0, bisect_right(self._s, s) - 1))
        lo, hi = self._t[i], self._t[i + 1]
        t = lo + (hi - lo) * (s - self._s[i]) / (self._s[i + 1] - self._s[i])
        for _ in range(48):
            t = min(hi, max(lo, t))
            error = self.entropy(t) - s
            if abs(error) < 1e-10:
                return t
            if error > 0:
                hi = t
            else:
                lo = t
            step = t - error * t / self.cp(t)
            t = step if lo < step < hi else (lo + hi) / 2
        return t

    def nozzle(self, p_in, t_in, p_out):
        """Ideal converging nozzle. Return mass flux, speed, exit p and T."""
        if not (0 < p_in < math.inf and 0 < p_out < math.inf):
            raise ValueError(tr("server.gasState"))
        h0 = self.h(t_in)
        if p_in <= p_out:
            return 0., 0., p_out, t_in

        # At the sonic point the enthalpy drop equals half the local
        # sound speed squared. Solve directly in T so the back pressure
        # may be below the table's isentropic pressure limit.
        lo, hi = self.min_temperature, t_in
        t = max(lo, 2 * t_in / (1 + self.gamma(t_in)))
        for _ in range(48):
            cp = self.cp(t)
            g = cp / (cp - self.R)
            error = 2 * (h0 - self.h(t)) - g * self.R * t
            if abs(error) < 1e-7:
                break
            if error > 0:
                lo = t
            elif t == lo:
                # Sonic temperature below the table. The actual exit
                # may still be in range if the flow is subsonic.
                break
            else:
                hi = t
            dg = -self.R * self._slope[self._segment(t)] / (cp - self.R)**2
            derivative = 2 * cp + self.R * (g + t * dg)
            step = t + error / derivative if derivative > 0 else lo
            t = step if lo < step < hi else (lo + hi) / 2
        critical = p_in * \
            math.exp((self.entropy(t) - self.entropy(t_in)) / self.R)
        if p_out >= critical or t == self.min_temperature:
            t = self.isentropic(t_in, p_out / p_in)
            p_exit = p_out
        else:
            p_exit = critical
        speed = math.sqrt(max(0., 2 * (h0 - self.h(t))))
        return p_exit * speed / (self.R * t), speed, p_exit, t

    def preview(self, temperature, pressure):
        check_number(temperature, "T")
        check_number(pressure, "p")
        if pressure <= 0:
            raise ValueError(tr("server.gasState"))
        try:
            cp = self.cp(temperature)
            values = dict(R=self.R, cp=cp, cv=cp - self.R, gamma=cp / (cp - self.R),
                          density=pressure / (self.R * temperature), h=self.h(temperature), u=self.u(temperature))
        except ArithmeticError as error:
            raise ValueError(tr("server.gasState")) from error
        if values["density"] <= 0 or not all(map(math.isfinite, values.values())):
            raise ValueError(tr("server.gasState"))
        return dict(**values, min_temperature=self.min_temperature, max_temperature=self.max_temperature,
                    reference_temperature=self.reference_temperature, cp_table=list(zip(self._t, self._cp)))
