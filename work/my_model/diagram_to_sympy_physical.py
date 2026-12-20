"""Generated from diagram.json by Python Modelica. Saving replaces this file."""

from dataclasses import dataclass, field as _field

import sympy as sp

t = sp.Symbol("t", real=True)
_u0 = sp.Function("u0", real=True)(t)
_u1 = sp.S.Zero  # Ground.p.v = 0
_u2 = sp.Function("u2", real=True)(t)
_u3 = sp.Function("u3", real=True)(t)
_u4 = sp.Function("u4", real=True)(t)
_u5 = sp.Function("u5", real=True)(t)
_u6 = sp.Function("u6", real=True)(t)
_u7 = sp.Function("u7", real=True)(t)
_u8 = sp.Function("u8", real=True)(t)
_u9 = sp.Function("u9", real=True)(t)
_u10 = sp.Function("u10", real=True)(t)
_u11 = sp.Function("u11", real=True)(t)
_u12 = sp.Function("u12", real=True)(t)
_u13 = sp.Function("u13", real=True)(t)
_u14 = sp.Function("u14", real=True)(t)
_u15 = sp.Function("u15", real=True)(t)


class _IGBTCurrent(sp.Function):
    """Collector current of the N-channel IGBT."""

    @classmethod
    def eval(cls, voltage, gate, threshold, leakage):
        if all(x.is_number for x in (voltage, gate, threshold, leakage)):
            return cls._curve(voltage, gate, threshold, leakage)

    @staticmethod
    def _curve(voltage, gate, threshold, leakage):
        # Interpolate the on-state data; use the final slope above the table.
        curve = ((0, 0), (1.1, 10), (1.3, 50), (1.45, 100), (1.75, 200), (2.25, 400), (2.7, 600))
        branches = [(leakage * voltage, (gate <= threshold) | (voltage <= 0))]
        for (v0, i0), (v1, i1) in zip(curve, curve[1:]):
            lo, hi = sp.Rational(str(v0)), sp.Rational(str(v1))
            current = i0 + (voltage - lo) * (i1 - i0) / (hi - lo)
            branches.append((current, voltage <= hi if i1 != curve[-1][1] else True))
        return sp.Piecewise(*branches)

    def _eval_rewrite_as_Piecewise(self, *args, **hints):
        return self._curve(*args)


@dataclass(frozen=True)
class _Pin:
    v: sp.Expr
    i: sp.Expr  # Positive into the component
    node: int  # Different nodes can both have a fixed potential of zero.

    @property
    def flow(self):
        return self.i


@dataclass
class Vpos_parameters:
    V: float = 150
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class Vpos:
    """Modelica.Electrical.Analog.Sources.ConstantVoltage"""

    v: sp.Expr = sp.Function("Vpos_v", real=True)(t)
    i: sp.Expr = sp.Function("Vpos_i", real=True)(t)
    V: sp.Symbol = sp.Symbol("Vpos_V", real=True)
    p: _Pin = _Pin(_u0, i, 0)
    n: _Pin = _Pin(_u1, -i, 1)
    potential = (v, p.v - n.v)
    pins = (p, n)

    def law(self):
        return self.v, self.V


@dataclass
class Vneg_parameters:
    V: float = 150
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class Vneg:
    """Modelica.Electrical.Analog.Sources.ConstantVoltage"""

    v: sp.Expr = sp.Function("Vneg_v", real=True)(t)
    i: sp.Expr = sp.Function("Vneg_i", real=True)(t)
    V: sp.Symbol = sp.Symbol("Vneg_V", real=True)
    p: _Pin = _Pin(_u1, i, 1)
    n: _Pin = _Pin(_u2, -i, 2)
    potential = (v, p.v - n.v)
    pins = (p, n)

    def law(self):
        return self.v, self.V


@dataclass
class GND_parameters:
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class GND:
    """Modelica.Electrical.Analog.Basic.Ground"""

    v: sp.Expr = sp.Function("GND_v", real=True)(t)
    i: sp.Expr = sp.Function("GND_i", real=True)(t)
    p: _Pin = _Pin(_u1, i, 1)
    potential = None  # Ground fixes its own voltage in law().
    pins = (p,)

    def law(self):
        return self.v, self.p.v


@dataclass
class S1_parameters:
    Vth: float = 6
    Goff: float = 1e-05
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class S1:
    """Modelica.Electrical.SemiconductorsAndConverters.IGBT"""

    v: sp.Expr = sp.Function("S1_v", real=True)(t)
    i: sp.Expr = sp.Function("S1_i", real=True)(t)
    Vth: sp.Symbol = sp.Symbol("S1_Vth", real=True)
    Goff: sp.Symbol = sp.Symbol("S1_Goff", real=True)
    C: _Pin = _Pin(_u0, i, 0)
    G: _Pin = _Pin(_u3, sp.S.Zero, 3)
    E: _Pin = _Pin(_u4, -i, 4)
    potential = (v, C.v - E.v)
    pins = (C, G, E)

    def law(self):
        return self.i, _IGBTCurrent(self.v, self.G.v - self.E.v, self.Vth, self.Goff)


@dataclass
class D1_parameters:
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class D1:
    """Modelica.Electrical.Analog.Basic.IdealDiode"""

    v: sp.Expr = sp.Function("D1_v", real=True)(t)
    i: sp.Expr = sp.Function("D1_i", real=True)(t)
    p: _Pin = _Pin(_u4, i, 4)
    n: _Pin = _Pin(_u0, -i, 0)
    potential = (v, p.v - n.v)
    pins = (p, n)

    def law(self):
        # Ron = Goff = Vknee = 0. In SI units: i >= 0, v <= 0, i*v = 0.
        return sp.Min(self.i, -self.v), sp.S.Zero


@dataclass
class G1_parameters:
    V: float = 15
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class G1:
    """Modelica.Electrical.Analog.Sources.ConstantVoltage"""

    v: sp.Expr = sp.Function("G1_v", real=True)(t)
    i: sp.Expr = sp.Function("G1_i", real=True)(t)
    V: sp.Symbol = sp.Symbol("G1_V", real=True)
    p: _Pin = _Pin(_u3, i, 3)
    n: _Pin = _Pin(_u4, -i, 4)
    potential = (v, p.v - n.v)
    pins = (p, n)

    def law(self):
        return self.v, self.V


@dataclass
class S2_parameters:
    Vth: float = 6
    Goff: float = 1e-05
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class S2:
    """Modelica.Electrical.SemiconductorsAndConverters.IGBT"""

    v: sp.Expr = sp.Function("S2_v", real=True)(t)
    i: sp.Expr = sp.Function("S2_i", real=True)(t)
    Vth: sp.Symbol = sp.Symbol("S2_Vth", real=True)
    Goff: sp.Symbol = sp.Symbol("S2_Goff", real=True)
    C: _Pin = _Pin(_u4, i, 4)
    G: _Pin = _Pin(_u5, sp.S.Zero, 5)
    E: _Pin = _Pin(_u2, -i, 2)
    potential = (v, C.v - E.v)
    pins = (C, G, E)

    def law(self):
        return self.i, _IGBTCurrent(self.v, self.G.v - self.E.v, self.Vth, self.Goff)


@dataclass
class D2_parameters:
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class D2:
    """Modelica.Electrical.Analog.Basic.IdealDiode"""

    v: sp.Expr = sp.Function("D2_v", real=True)(t)
    i: sp.Expr = sp.Function("D2_i", real=True)(t)
    p: _Pin = _Pin(_u2, i, 2)
    n: _Pin = _Pin(_u4, -i, 4)
    potential = (v, p.v - n.v)
    pins = (p, n)

    def law(self):
        # Ron = Goff = Vknee = 0. In SI units: i >= 0, v <= 0, i*v = 0.
        return sp.Min(self.i, -self.v), sp.S.Zero


@dataclass
class G2_parameters:
    V: float = 0
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class G2:
    """Modelica.Electrical.Analog.Sources.ConstantVoltage"""

    v: sp.Expr = sp.Function("G2_v", real=True)(t)
    i: sp.Expr = sp.Function("G2_i", real=True)(t)
    V: sp.Symbol = sp.Symbol("G2_V", real=True)
    p: _Pin = _Pin(_u5, i, 5)
    n: _Pin = _Pin(_u2, -i, 2)
    potential = (v, p.v - n.v)
    pins = (p, n)

    def law(self):
        return self.v, self.V


@dataclass
class Lu_parameters:
    L: float = 0.02
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class Lu:
    """Modelica.Electrical.Analog.Basic.Inductor"""

    v: sp.Expr = sp.Function("Lu_v", real=True)(t)
    i: sp.Expr = sp.Function("Lu_i", real=True)(t)
    L: sp.Symbol = sp.Symbol("Lu_L", real=True)
    p: _Pin = _Pin(_u4, i, 4)
    n: _Pin = _Pin(_u6, -i, 6)
    potential = (v, p.v - n.v)
    pins = (p, n)

    def law(self):
        return self.v, self.L * sp.diff(self.i, t)


@dataclass
class Ru_parameters:
    R: float = 10
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class Ru:
    """Modelica.Electrical.Analog.Basic.Resistor"""

    v: sp.Expr = sp.Function("Ru_v", real=True)(t)
    i: sp.Expr = sp.Function("Ru_i", real=True)(t)
    R: sp.Symbol = sp.Symbol("Ru_R", real=True)
    p: _Pin = _Pin(_u6, i, 6)
    n: _Pin = _Pin(_u7, -i, 7)
    potential = (v, p.v - n.v)
    pins = (p, n)

    def law(self):
        return self.v, self.R * self.i


@dataclass
class S3_parameters:
    Vth: float = 6
    Goff: float = 1e-05
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class S3:
    """Modelica.Electrical.SemiconductorsAndConverters.IGBT"""

    v: sp.Expr = sp.Function("S3_v", real=True)(t)
    i: sp.Expr = sp.Function("S3_i", real=True)(t)
    Vth: sp.Symbol = sp.Symbol("S3_Vth", real=True)
    Goff: sp.Symbol = sp.Symbol("S3_Goff", real=True)
    C: _Pin = _Pin(_u0, i, 0)
    G: _Pin = _Pin(_u8, sp.S.Zero, 8)
    E: _Pin = _Pin(_u9, -i, 9)
    potential = (v, C.v - E.v)
    pins = (C, G, E)

    def law(self):
        return self.i, _IGBTCurrent(self.v, self.G.v - self.E.v, self.Vth, self.Goff)


@dataclass
class D3_parameters:
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class D3:
    """Modelica.Electrical.Analog.Basic.IdealDiode"""

    v: sp.Expr = sp.Function("D3_v", real=True)(t)
    i: sp.Expr = sp.Function("D3_i", real=True)(t)
    p: _Pin = _Pin(_u9, i, 9)
    n: _Pin = _Pin(_u0, -i, 0)
    potential = (v, p.v - n.v)
    pins = (p, n)

    def law(self):
        # Ron = Goff = Vknee = 0. In SI units: i >= 0, v <= 0, i*v = 0.
        return sp.Min(self.i, -self.v), sp.S.Zero


@dataclass
class G3_parameters:
    V: float = 0
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class G3:
    """Modelica.Electrical.Analog.Sources.ConstantVoltage"""

    v: sp.Expr = sp.Function("G3_v", real=True)(t)
    i: sp.Expr = sp.Function("G3_i", real=True)(t)
    V: sp.Symbol = sp.Symbol("G3_V", real=True)
    p: _Pin = _Pin(_u8, i, 8)
    n: _Pin = _Pin(_u9, -i, 9)
    potential = (v, p.v - n.v)
    pins = (p, n)

    def law(self):
        return self.v, self.V


@dataclass
class S4_parameters:
    Vth: float = 6
    Goff: float = 1e-05
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class S4:
    """Modelica.Electrical.SemiconductorsAndConverters.IGBT"""

    v: sp.Expr = sp.Function("S4_v", real=True)(t)
    i: sp.Expr = sp.Function("S4_i", real=True)(t)
    Vth: sp.Symbol = sp.Symbol("S4_Vth", real=True)
    Goff: sp.Symbol = sp.Symbol("S4_Goff", real=True)
    C: _Pin = _Pin(_u9, i, 9)
    G: _Pin = _Pin(_u10, sp.S.Zero, 10)
    E: _Pin = _Pin(_u2, -i, 2)
    potential = (v, C.v - E.v)
    pins = (C, G, E)

    def law(self):
        return self.i, _IGBTCurrent(self.v, self.G.v - self.E.v, self.Vth, self.Goff)


@dataclass
class D4_parameters:
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class D4:
    """Modelica.Electrical.Analog.Basic.IdealDiode"""

    v: sp.Expr = sp.Function("D4_v", real=True)(t)
    i: sp.Expr = sp.Function("D4_i", real=True)(t)
    p: _Pin = _Pin(_u2, i, 2)
    n: _Pin = _Pin(_u9, -i, 9)
    potential = (v, p.v - n.v)
    pins = (p, n)

    def law(self):
        # Ron = Goff = Vknee = 0. In SI units: i >= 0, v <= 0, i*v = 0.
        return sp.Min(self.i, -self.v), sp.S.Zero


@dataclass
class G4_parameters:
    V: float = 15
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class G4:
    """Modelica.Electrical.Analog.Sources.ConstantVoltage"""

    v: sp.Expr = sp.Function("G4_v", real=True)(t)
    i: sp.Expr = sp.Function("G4_i", real=True)(t)
    V: sp.Symbol = sp.Symbol("G4_V", real=True)
    p: _Pin = _Pin(_u10, i, 10)
    n: _Pin = _Pin(_u2, -i, 2)
    potential = (v, p.v - n.v)
    pins = (p, n)

    def law(self):
        return self.v, self.V


@dataclass
class Lv_parameters:
    L: float = 0.02
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class Lv:
    """Modelica.Electrical.Analog.Basic.Inductor"""

    v: sp.Expr = sp.Function("Lv_v", real=True)(t)
    i: sp.Expr = sp.Function("Lv_i", real=True)(t)
    L: sp.Symbol = sp.Symbol("Lv_L", real=True)
    p: _Pin = _Pin(_u9, i, 9)
    n: _Pin = _Pin(_u11, -i, 11)
    potential = (v, p.v - n.v)
    pins = (p, n)

    def law(self):
        return self.v, self.L * sp.diff(self.i, t)


@dataclass
class Rv_parameters:
    R: float = 10
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class Rv:
    """Modelica.Electrical.Analog.Basic.Resistor"""

    v: sp.Expr = sp.Function("Rv_v", real=True)(t)
    i: sp.Expr = sp.Function("Rv_i", real=True)(t)
    R: sp.Symbol = sp.Symbol("Rv_R", real=True)
    p: _Pin = _Pin(_u11, i, 11)
    n: _Pin = _Pin(_u7, -i, 7)
    potential = (v, p.v - n.v)
    pins = (p, n)

    def law(self):
        return self.v, self.R * self.i


@dataclass
class S5_parameters:
    Vth: float = 6
    Goff: float = 1e-05
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class S5:
    """Modelica.Electrical.SemiconductorsAndConverters.IGBT"""

    v: sp.Expr = sp.Function("S5_v", real=True)(t)
    i: sp.Expr = sp.Function("S5_i", real=True)(t)
    Vth: sp.Symbol = sp.Symbol("S5_Vth", real=True)
    Goff: sp.Symbol = sp.Symbol("S5_Goff", real=True)
    C: _Pin = _Pin(_u0, i, 0)
    G: _Pin = _Pin(_u12, sp.S.Zero, 12)
    E: _Pin = _Pin(_u13, -i, 13)
    potential = (v, C.v - E.v)
    pins = (C, G, E)

    def law(self):
        return self.i, _IGBTCurrent(self.v, self.G.v - self.E.v, self.Vth, self.Goff)


@dataclass
class D5_parameters:
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class D5:
    """Modelica.Electrical.Analog.Basic.IdealDiode"""

    v: sp.Expr = sp.Function("D5_v", real=True)(t)
    i: sp.Expr = sp.Function("D5_i", real=True)(t)
    p: _Pin = _Pin(_u13, i, 13)
    n: _Pin = _Pin(_u0, -i, 0)
    potential = (v, p.v - n.v)
    pins = (p, n)

    def law(self):
        # Ron = Goff = Vknee = 0. In SI units: i >= 0, v <= 0, i*v = 0.
        return sp.Min(self.i, -self.v), sp.S.Zero


@dataclass
class G5_parameters:
    V: float = 15
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class G5:
    """Modelica.Electrical.Analog.Sources.ConstantVoltage"""

    v: sp.Expr = sp.Function("G5_v", real=True)(t)
    i: sp.Expr = sp.Function("G5_i", real=True)(t)
    V: sp.Symbol = sp.Symbol("G5_V", real=True)
    p: _Pin = _Pin(_u12, i, 12)
    n: _Pin = _Pin(_u13, -i, 13)
    potential = (v, p.v - n.v)
    pins = (p, n)

    def law(self):
        return self.v, self.V


@dataclass
class S6_parameters:
    Vth: float = 6
    Goff: float = 1e-05
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class S6:
    """Modelica.Electrical.SemiconductorsAndConverters.IGBT"""

    v: sp.Expr = sp.Function("S6_v", real=True)(t)
    i: sp.Expr = sp.Function("S6_i", real=True)(t)
    Vth: sp.Symbol = sp.Symbol("S6_Vth", real=True)
    Goff: sp.Symbol = sp.Symbol("S6_Goff", real=True)
    C: _Pin = _Pin(_u13, i, 13)
    G: _Pin = _Pin(_u14, sp.S.Zero, 14)
    E: _Pin = _Pin(_u2, -i, 2)
    potential = (v, C.v - E.v)
    pins = (C, G, E)

    def law(self):
        return self.i, _IGBTCurrent(self.v, self.G.v - self.E.v, self.Vth, self.Goff)


@dataclass
class D6_parameters:
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class D6:
    """Modelica.Electrical.Analog.Basic.IdealDiode"""

    v: sp.Expr = sp.Function("D6_v", real=True)(t)
    i: sp.Expr = sp.Function("D6_i", real=True)(t)
    p: _Pin = _Pin(_u2, i, 2)
    n: _Pin = _Pin(_u13, -i, 13)
    potential = (v, p.v - n.v)
    pins = (p, n)

    def law(self):
        # Ron = Goff = Vknee = 0. In SI units: i >= 0, v <= 0, i*v = 0.
        return sp.Min(self.i, -self.v), sp.S.Zero


@dataclass
class G6_parameters:
    V: float = 0
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class G6:
    """Modelica.Electrical.Analog.Sources.ConstantVoltage"""

    v: sp.Expr = sp.Function("G6_v", real=True)(t)
    i: sp.Expr = sp.Function("G6_i", real=True)(t)
    V: sp.Symbol = sp.Symbol("G6_V", real=True)
    p: _Pin = _Pin(_u14, i, 14)
    n: _Pin = _Pin(_u2, -i, 2)
    potential = (v, p.v - n.v)
    pins = (p, n)

    def law(self):
        return self.v, self.V


@dataclass
class Lw_parameters:
    L: float = 0.02
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class Lw:
    """Modelica.Electrical.Analog.Basic.Inductor"""

    v: sp.Expr = sp.Function("Lw_v", real=True)(t)
    i: sp.Expr = sp.Function("Lw_i", real=True)(t)
    L: sp.Symbol = sp.Symbol("Lw_L", real=True)
    p: _Pin = _Pin(_u13, i, 13)
    n: _Pin = _Pin(_u15, -i, 15)
    potential = (v, p.v - n.v)
    pins = (p, n)

    def law(self):
        return self.v, self.L * sp.diff(self.i, t)


@dataclass
class Rw_parameters:
    R: float = 10
    v: float = 0.0
    i: float = 0.0


@dataclass(frozen=True, init=False)
class Rw:
    """Modelica.Electrical.Analog.Basic.Resistor"""

    v: sp.Expr = sp.Function("Rw_v", real=True)(t)
    i: sp.Expr = sp.Function("Rw_i", real=True)(t)
    R: sp.Symbol = sp.Symbol("Rw_R", real=True)
    p: _Pin = _Pin(_u15, i, 15)
    n: _Pin = _Pin(_u7, -i, 7)
    potential = (v, p.v - n.v)
    pins = (p, n)

    def law(self):
        return self.v, self.R * self.i


@dataclass
class my_model_parameters:
    """Physical parameters and initial values of the block variables."""
    Vpos: Vpos_parameters = _field(
        default_factory=Vpos_parameters,
        metadata={"block": "Vpos", "type": "ConstantVoltage"},
    )
    Vneg: Vneg_parameters = _field(
        default_factory=Vneg_parameters,
        metadata={"block": "Vneg", "type": "ConstantVoltage"},
    )
    GND: GND_parameters = _field(
        default_factory=GND_parameters,
        metadata={"block": "GND", "type": "Ground"},
    )
    S1: S1_parameters = _field(
        default_factory=S1_parameters,
        metadata={"block": "S1", "type": "IGBT"},
    )
    D1: D1_parameters = _field(
        default_factory=D1_parameters,
        metadata={"block": "D1", "type": "IdealDiode"},
    )
    G1: G1_parameters = _field(
        default_factory=G1_parameters,
        metadata={"block": "G1", "type": "ConstantVoltage"},
    )
    S2: S2_parameters = _field(
        default_factory=S2_parameters,
        metadata={"block": "S2", "type": "IGBT"},
    )
    D2: D2_parameters = _field(
        default_factory=D2_parameters,
        metadata={"block": "D2", "type": "IdealDiode"},
    )
    G2: G2_parameters = _field(
        default_factory=G2_parameters,
        metadata={"block": "G2", "type": "ConstantVoltage"},
    )
    Lu: Lu_parameters = _field(
        default_factory=Lu_parameters,
        metadata={"block": "Lu", "type": "Inductor"},
    )
    Ru: Ru_parameters = _field(
        default_factory=Ru_parameters,
        metadata={"block": "Ru", "type": "Resistor"},
    )
    S3: S3_parameters = _field(
        default_factory=S3_parameters,
        metadata={"block": "S3", "type": "IGBT"},
    )
    D3: D3_parameters = _field(
        default_factory=D3_parameters,
        metadata={"block": "D3", "type": "IdealDiode"},
    )
    G3: G3_parameters = _field(
        default_factory=G3_parameters,
        metadata={"block": "G3", "type": "ConstantVoltage"},
    )
    S4: S4_parameters = _field(
        default_factory=S4_parameters,
        metadata={"block": "S4", "type": "IGBT"},
    )
    D4: D4_parameters = _field(
        default_factory=D4_parameters,
        metadata={"block": "D4", "type": "IdealDiode"},
    )
    G4: G4_parameters = _field(
        default_factory=G4_parameters,
        metadata={"block": "G4", "type": "ConstantVoltage"},
    )
    Lv: Lv_parameters = _field(
        default_factory=Lv_parameters,
        metadata={"block": "Lv", "type": "Inductor"},
    )
    Rv: Rv_parameters = _field(
        default_factory=Rv_parameters,
        metadata={"block": "Rv", "type": "Resistor"},
    )
    S5: S5_parameters = _field(
        default_factory=S5_parameters,
        metadata={"block": "S5", "type": "IGBT"},
    )
    D5: D5_parameters = _field(
        default_factory=D5_parameters,
        metadata={"block": "D5", "type": "IdealDiode"},
    )
    G5: G5_parameters = _field(
        default_factory=G5_parameters,
        metadata={"block": "G5", "type": "ConstantVoltage"},
    )
    S6: S6_parameters = _field(
        default_factory=S6_parameters,
        metadata={"block": "S6", "type": "IGBT"},
    )
    D6: D6_parameters = _field(
        default_factory=D6_parameters,
        metadata={"block": "D6", "type": "IdealDiode"},
    )
    G6: G6_parameters = _field(
        default_factory=G6_parameters,
        metadata={"block": "G6", "type": "ConstantVoltage"},
    )
    Lw: Lw_parameters = _field(
        default_factory=Lw_parameters,
        metadata={"block": "Lw", "type": "Inductor"},
    )
    Rw: Rw_parameters = _field(
        default_factory=Rw_parameters,
        metadata={"block": "Rw", "type": "Resistor"},
    )


@dataclass(frozen=True)
class my_model_components:
    """Symbolic components and child subsystems."""
    Vpos: "Vpos" = _field(default_factory=Vpos)
    Vneg: "Vneg" = _field(default_factory=Vneg)
    GND: "GND" = _field(default_factory=GND)
    S1: "S1" = _field(default_factory=S1)
    D1: "D1" = _field(default_factory=D1)
    G1: "G1" = _field(default_factory=G1)
    S2: "S2" = _field(default_factory=S2)
    D2: "D2" = _field(default_factory=D2)
    G2: "G2" = _field(default_factory=G2)
    Lu: "Lu" = _field(default_factory=Lu)
    Ru: "Ru" = _field(default_factory=Ru)
    S3: "S3" = _field(default_factory=S3)
    D3: "D3" = _field(default_factory=D3)
    G3: "G3" = _field(default_factory=G3)
    S4: "S4" = _field(default_factory=S4)
    D4: "D4" = _field(default_factory=D4)
    G4: "G4" = _field(default_factory=G4)
    Lv: "Lv" = _field(default_factory=Lv)
    Rv: "Rv" = _field(default_factory=Rv)
    S5: "S5" = _field(default_factory=S5)
    D5: "D5" = _field(default_factory=D5)
    G5: "G5" = _field(default_factory=G5)
    S6: "S6" = _field(default_factory=S6)
    D6: "D6" = _field(default_factory=D6)
    G6: "G6" = _field(default_factory=G6)
    Lw: "Lw" = _field(default_factory=Lw)
    Rw: "Rw" = _field(default_factory=Rw)


def _simplify(expr):
    # Keep independent diode branches from expanding into all combinations.
    switches = {pw: sp.Dummy() for pw in expr.atoms(sp.Piecewise, sp.Min)}
    result = sp.simplify(expr.xreplace(switches), ratio=1)
    return result.xreplace({symbol: pw for pw, symbol in switches.items()})


def _reduce(pairs, variables, states):
    residuals = [left - right for left, right in pairs]
    eliminated = {}
    for var in (*variables, *states):
        choices = []
        for index, expr in enumerate(residuals):
            coeff = expr.coeff(var)
            if coeff not in (1, -1):
                continue  # R, L and C may be zero.
            rest = expr - coeff * var
            if rest.has(var):
                continue
            # Prefer simple substitutions to copying a diode law or a derivative.
            nonlinear = rest.has(sp.Piecewise, sp.Min)
            differential = rest.has(sp.Derivative)
            # Do not turn a resistor current into a state by differentiating
            # it in place of a capacitor voltage.
            if var in states and (nonlinear or differential or rest.has(*variables)):
                continue
            cost = (nonlinear, differential, sp.count_ops(rest))
            choices.append((cost, index, -coeff * rest))
        if choices:
            _, index, value = min(choices)
            residuals.pop(index)
            eliminated[var] = value
            residuals = [r.xreplace({var: value}) for r in residuals]

    residuals = [_simplify(r) for r in residuals]
    dae = [sp.Eq(r, 0, evaluate=False) for r in residuals if r != 0]

    # A free variable (e.g. current split between ideal sources) cannot be
    # reconstructed. Keep a constraint involving it in the DAE.
    remaining = set(variables).union(states).difference(eliminated)
    free = {var for var in remaining if not any(eq.has(var) for eq in dae)}
    # Back-substitution makes the reconstruction formulas order-independent.
    restored = {}
    for var, expr in reversed(eliminated.items()):
        value = _simplify(expr.xreplace(restored))
        if free and value.has(*free):
            dae.append(sp.Eq(var, value, evaluate=False))
            free = {u for u in free if not value.has(u)}
        else:
            restored[var] = value

    # A variable can cancel out of every relation (e.g. u - u across a
    # shorted resistor). Keep the unknown visible without fixing its value.
    for var in sorted(free, key=str):
        dae.append(sp.Eq(var, var, evaluate=False))

    auxiliary = [sp.Eq(var, restored[var], evaluate=False) for var in eliminated if var in restored]
    return dae, auxiliary


class DiagramToSympyPhysical:
    """Physical differential-algebraic equations in the time variable t."""

    t = t

    def __init__(self):
        self.parameters = my_model_parameters()
        self.components = my_model_components()
        self.blocks = {
            "Vpos": self.components.Vpos,
            "Vneg": self.components.Vneg,
            "GND": self.components.GND,
            "S1": self.components.S1,
            "D1": self.components.D1,
            "G1": self.components.G1,
            "S2": self.components.S2,
            "D2": self.components.D2,
            "G2": self.components.G2,
            "Lu": self.components.Lu,
            "Ru": self.components.Ru,
            "S3": self.components.S3,
            "D3": self.components.D3,
            "G3": self.components.G3,
            "S4": self.components.S4,
            "D4": self.components.D4,
            "G4": self.components.G4,
            "Lv": self.components.Lv,
            "Rv": self.components.Rv,
            "S5": self.components.S5,
            "D5": self.components.D5,
            "G5": self.components.G5,
            "S6": self.components.S6,
            "D6": self.components.D6,
            "G6": self.components.G6,
            "Lw": self.components.Lw,
            "Rw": self.components.Rw,
        }

    @property
    def parameter_values(self):
        """Exact substitutions for the current physical parameters."""
        return {
            self.components.Vpos.V: sp.Rational(str(self.parameters.Vpos.V)),
            self.components.Vneg.V: sp.Rational(str(self.parameters.Vneg.V)),
            self.components.S1.Vth: sp.Rational(str(self.parameters.S1.Vth)),
            self.components.S1.Goff: sp.Rational(str(self.parameters.S1.Goff)),
            self.components.G1.V: sp.Rational(str(self.parameters.G1.V)),
            self.components.S2.Vth: sp.Rational(str(self.parameters.S2.Vth)),
            self.components.S2.Goff: sp.Rational(str(self.parameters.S2.Goff)),
            self.components.G2.V: sp.Rational(str(self.parameters.G2.V)),
            self.components.Lu.L: sp.Rational(str(self.parameters.Lu.L)),
            self.components.Ru.R: sp.Rational(str(self.parameters.Ru.R)),
            self.components.S3.Vth: sp.Rational(str(self.parameters.S3.Vth)),
            self.components.S3.Goff: sp.Rational(str(self.parameters.S3.Goff)),
            self.components.G3.V: sp.Rational(str(self.parameters.G3.V)),
            self.components.S4.Vth: sp.Rational(str(self.parameters.S4.Vth)),
            self.components.S4.Goff: sp.Rational(str(self.parameters.S4.Goff)),
            self.components.G4.V: sp.Rational(str(self.parameters.G4.V)),
            self.components.Lv.L: sp.Rational(str(self.parameters.Lv.L)),
            self.components.Rv.R: sp.Rational(str(self.parameters.Rv.R)),
            self.components.S5.Vth: sp.Rational(str(self.parameters.S5.Vth)),
            self.components.S5.Goff: sp.Rational(str(self.parameters.S5.Goff)),
            self.components.G5.V: sp.Rational(str(self.parameters.G5.V)),
            self.components.S6.Vth: sp.Rational(str(self.parameters.S6.Vth)),
            self.components.S6.Goff: sp.Rational(str(self.parameters.S6.Goff)),
            self.components.G6.V: sp.Rational(str(self.parameters.G6.V)),
            self.components.Lw.L: sp.Rational(str(self.parameters.Lw.L)),
            self.components.Rw.R: sp.Rational(str(self.parameters.Rw.R)),
        }

    def generate(self) -> tuple[list[sp.Equality], list[sp.Equality]]:
        """Return the reduced DAE and direct equations for eliminated variables."""
        flows = {}
        laws = []
        potentials = []
        for block in self.blocks.values():
            left, right = block.law()
            laws.append((left, right))
            if getattr(block, "potential", None) is not None:
                potentials.append(block.potential)
            for pin in block.pins:
                flows[pin.node] = flows.get(pin.node, sp.S.Zero) + pin.flow

        pairs = [(total, sp.S.Zero) for total in flows.values()] + laws + potentials
        variables = [
            self.components.GND.i,
            self.components.Vpos.i,
            self.components.Vneg.i,
            self.components.S1.i,
            self.components.D1.i,
            self.components.G1.i,
            self.components.S2.i,
            self.components.D2.i,
            self.components.G2.i,
            self.components.Ru.i,
            self.components.S3.i,
            self.components.D3.i,
            self.components.G3.i,
            self.components.S4.i,
            self.components.D4.i,
            self.components.G4.i,
            self.components.Rv.i,
            self.components.S5.i,
            self.components.D5.i,
            self.components.G5.i,
            self.components.S6.i,
            self.components.D6.i,
            self.components.G6.i,
            self.components.Rw.i,
            self.components.Vpos.v,
            self.components.Vneg.v,
            self.components.GND.v,
            self.components.S1.v,
            self.components.G1.v,
            self.components.S2.v,
            self.components.G2.v,
            self.components.Lu.v,
            self.components.Ru.v,
            self.components.S3.v,
            self.components.G3.v,
            self.components.S4.v,
            self.components.G4.v,
            self.components.Lv.v,
            self.components.Rv.v,
            self.components.S5.v,
            self.components.G5.v,
            self.components.S6.v,
            self.components.G6.v,
            self.components.Lw.v,
            self.components.Rw.v,
            _u0,
            _u2,
            _u3,
            _u4,
            _u5,
            _u6,
            _u7,
            _u8,
            _u9,
            _u10,
            _u11,
            _u12,
            _u13,
            _u14,
            _u15,
        ]
        # Prefer capacitor voltages and inductor currents over diode voltages.
        states = [
            self.components.D1.v,
            self.components.D2.v,
            self.components.D3.v,
            self.components.D4.v,
            self.components.D5.v,
            self.components.D6.v,
            self.components.Lu.i,
            self.components.Lv.i,
            self.components.Lw.i,
        ]
        return _reduce(pairs, variables, states)


if __name__ == "__main__":
    dae, auxiliary = DiagramToSympyPhysical().generate()
    print("Differential-algebraic equations")
    for equation in dae:
        print(equation)
    print("Auxiliary equations")
    for equation in auxiliary:
        print(equation)
