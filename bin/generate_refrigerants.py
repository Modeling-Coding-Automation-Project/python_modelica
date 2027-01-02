"""Rebuild the bundled tables offline with CoolProp 8.1.0 and dev/fluids/*.json.

Run from the repository root. Only this maintainer tool needs CoolProp.
"""
import json
from math import isfinite
from pathlib import Path
from shutil import copyfile

import CoolProp as CP
from CoolProp import CoolProp

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "appendix/CoolProp"
DEST = ROOT / "src/python_modelica/blocks/refrigerant_data"
# Refrigerant designation, source file stem, and subcritical bounds in kPa.
FLUIDS = (
    ("R134a", "R134a", 10, 3900),
    ("R32", "R32", 10, 5500),
    ("R410A", "R410A", 30, 4600),
    ("R22", "R22", 10, 4800),
    ("R1234yf", "R1234yf", 10, 3200),
    ("R1234ze(E)", "R1234ze(E)", 10, 3500),
    ("R290", "n-Propane", 10, 4000),
    ("R600a", "IsoButane", 10, 3500),
    ("R717", "Ammonia", 10, 10000),
    ("R744", "CarbonDioxide", 520, 7000),
)


def pressures(low, high, critical):
    # Geometric spacing, with extra knots near the critical point.
    knots = {low, high, 101325, 1000000}
    for scale in (10000, 100000, 1000000):
        knots.update(i * scale for i in range(1, 11))
    p = low
    while p < high:
        knots.add(round(p))
        p += min(0.07 * p, 0.10 * (critical - p))
    return sorted(p for p in knots if low <= p <= high)


def sample(state, pressure, quality, limit, count=32):
    state.update(CP.PQ_INPUTS, pressure, quality)
    t = state.T()
    points = [[state.hmass(), 1 / state.rhomass()]]
    # More resolution next to the saturated state where cp changes rapidly.
    state.specify_phase(CP.iphase_gas if quality else CP.iphase_liquid)
    for i in range(1, count + 1):
        state.update(CP.PT_INPUTS, pressure, t + (limit - t) * (i / count)**2)
        h, v = state.hmass(), 1 / state.rhomass()
        assert isfinite(h) and isfinite(v) and v > 0
        assert (h > points[-1][0]) == bool(quality)
        points.append([h, v])
    state.unspecify_phase()
    return [t, *[[float(f"{h:.11g}"), float(f"{v:.11g}")] for h, v in points]]


def generate(key, source, low, high):
    # Register the checkout's actual fluid definitions, overriding the
    # version bundled in the wheel used to evaluate the equation of state.
    fluid = json.loads(
        (SOURCE / "dev/fluids" / (source + ".json")).read_bytes())
    if not CoolProp.add_fluids_as_JSON("HEOS", json.dumps([fluid])):
        raise ValueError(source)
    state = CP.AbstractState("HEOS", fluid["INFO"]["NAME"])
    assert state.p_triple() < low < high < state.p_critical()
    cold, hot = state.Ttriple(), min(600., state.Tmax())
    rows = []
    for p in pressures(low, high, state.p_critical()):
        liquid = sample(state, p, 0, cold)
        vapor = sample(state, p, 1, hot)
        assert liquid[1][0] < vapor[1][0] and liquid[1][1] < vapor[1][1]
        rows.append([p, liquid, vapor])
    pressure = 101325 if low <= 101325 else 1000000
    _, liquid, vapor = next(row for row in rows if row[0] == pressure)
    state.update(CP.PT_INPUTS, pressure, liquid[0] - 5)
    hf, vf = liquid[1]
    hg, vg = vapor[1]
    # Initial wet charge of 1 kg in 0.01 m³ at the same reference pressure.
    quality = (.01 - vf) / (vg - vf)
    assert 0 < quality < 1
    energy = hf + quality * (hg - hf) - pressure * .01
    data = dict(source=source, minPressure=low, maxPressure=high, minT=cold, maxT=hot,
                criticalT=state.T_critical(), criticalP=state.p_critical(),
                molarMass=state.molar_mass(), pressure=pressure, h=round(state.hmass()), U=round(energy))
    with (DEST / (key + ".json")).open("w", encoding="utf-8", newline="\n") as f:
        f.write("[\n" + ",\n".join(json.dumps(r, separators=(",", ":"))
                for r in rows) + "\n]\n")
    return data


def main():
    DEST.mkdir(exist_ok=True)
    CoolProp.set_config_bool(CoolProp.OVERWRITE_FLUIDS, True)
    catalog = {key: generate(key, source, low * 1000, high * 1000)
               for key, source, low, high in FLUIDS}
    (DEST / "catalog.json").write_text(json.dumps(catalog,
                                                  indent=2) + "\n", encoding="utf-8")
    copyfile(SOURCE / "LICENSE", DEST / "LICENSE.txt")


if __name__ == "__main__":
    main()
