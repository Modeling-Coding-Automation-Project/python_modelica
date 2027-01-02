"""Generate the standalone Thermal Liquid data with CoolProp 8.1.0 and FuelLib measurements.

The application reads only the resulting JSON files. See the Thermal Liquid
guide for the calibration conditions and limitations of the three substitutes.
"""
import csv
import json
from pathlib import Path
from shutil import copyfile

import CoolProp as CP
from CoolProp import CoolProp
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "appendix/CoolProp"
FUEL = ROOT / "appendix/FuelLib"
DEST = ROOT / "src/python_modelica/blocks/thermal_liquid_data"
MIXTURES = ("MITSW", "MEG", "MPG", "MGL", "AEG", "APG")


def incompressible(name):
    return json.loads((SOURCE / f"dev/incompressible_liquids/json/{name}.json").read_bytes())


def mixture(name):
    data = incompressible(name)
    out = {k: data[k]
           for k in ("Tmin", "Tmax", "Tbase", "xbase", "xmin", "xmax", "xid")}
    for key in ("density", "specific_heat"):
        fit = data[key + "_cheb"]
        assert fit["Trange"] == [data["Tmin"], data["Tmax"]
                                 ] and fit["xbase"] == data["xbase"]
        out[key] = fit["coeffs"]
    for key, kind in (("conductivity", "polynomial"), ("viscosity", "exppolynomial"),
                      ("T_freeze",
                       "exppolynomial" if data["xid"] == "volume" else "polynomial"),
                      ("saturation_pressure", "exppolynomial" if name == "MITSW" else "notdefined")):
        assert data[key]["type"] == kind
        if kind != "notdefined":
            out[key] = data[key]["coeffs"]
    return out


def heos(source, low, high):
    fluid = json.loads((SOURCE / f"dev/fluids/{source}.json").read_bytes())
    if not CoolProp.add_fluids_as_JSON("HEOS", json.dumps([fluid])):
        raise ValueError(source)
    state = CP.AbstractState("HEOS", fluid["INFO"]["NAME"])
    state.update(CP.PT_INPUTS, 101325, max(state.Ttriple(), 273.15))
    u0 = state.umass() - state.cpmass() * (state.T() - 273.15)
    points = np.arange(low, high + 1, 2, dtype=float) + .15
    if source == "Water":
        points[0] = 273.16
    for t in points:
        state.update(CP.QT_INPUTS, 0, t)
        psat = state.p()
        if psat < 101325:
            state.update(CP.PT_INPUTS, 101325, t)
        yield (t, state.rhomass(), state.cpmass(), state.viscosity(), state.conductivity(),
               1 / state.isothermal_compressibility(), psat,
               state.umass() - u0, state.isobaric_expansion_coefficient())


def oil():
    data = incompressible("TX22")
    a, b, c = data["viscosity"]["coeffs"]
    for t in np.unique(np.r_[np.arange(273, 474, 2) + .15, 288.75]):
        def caloric(key):
            fit = data[key + "_cheb"]
            return np.polynomial.Chebyshev(np.ravel(fit["coeffs"]), domain=fit["Trange"])(t)
        k = np.polynomial.polynomial.polyval(
            t - data["Tbase"], np.ravel(data["conductivity"]["coeffs"]))
        yield (t, caloric("density"), caloric("specific_heat"), np.exp(a / (t + b) - c), k, 1.5e9, 10000.)


def jet_a():
    """Use measured Jet A (POSF10325), extending each curve with HEOS."""
    path = FUEL / "fuellib/data/properties_data/posf10325.csv"
    with path.open(encoding="utf-8", newline="") as f:
        measurements = list(csv.DictReader(f))
    # FuelLib reports density and kinematic viscosity down to -40 °C.
    # Below the n-undecane triple point, HEOS extrapolates the auxiliary
    # curves for cp, conductivity, bulk modulus and vapor pressure.
    t, rho, cp, mu, k, bulk, psat, * \
        _ = np.array(list(heos("n-Undecane", 233, 473))).T

    def measured(key, unit, scale, curve, *, log=False):
        rows = sorted(
            (r for r in measurements if r["Property"] == key), key=lambda r: float(r["Temp"]))
        assert all(r["Temp_Units"] ==
                   "celsius" and r["Property_Units"] == unit for r in rows)
        x = np.array([round(float(r["Temp"]) + 273.15, 2) for r in rows])
        y = np.array([float(r["Property_Value"]) * scale for r in rows])
        assert len(x) and (np.diff(x) > 0).all() and np.isin(x, t).all(), key
        values = np.exp(np.interp(t, x, np.log(y))
                        ) if log else np.interp(t, x, y)
        for end, outside in [(0, t < x[0]), (-1, t > x[-1])]:
            values[outside] = curve[outside] * \
                y[end] / np.interp(x[end], t, curve)
        return values

    density = measured("Density", "g/cm^3", 1000, rho)
    nu = measured("Viscosity", "mm^2/s", 1e-6, mu / rho, log=True)
    return np.column_stack((t, density, measured("HeatCapacity", "kJ/kg/K", 1000, cp), density * nu,
                            measured("ThermalConductivity",
                                     "W/m/K", 1, k), bulk,
                            measured("VaporPressure", "kPa", 1000, psat, log=True)))


def table(name, rows, density=None, viscosity=None):
    data = np.array(list(rows))
    t, rho, _, mu, *_ = data.T
    # Preserve the source curves, scaling density and kinematic viscosity
    # independently to the selected reference values (kg/m³ and mm²/s).
    if density:
        nu = mu / rho
        temp, value = density
        rho *= value / np.interp(temp, t, rho)
        temps, values = np.array(viscosity).T
        ratios = values * 1e-6 / np.interp(temps, t, nu)
        mu[:] = rho * nu * np.interp(t, temps, ratios)
    assert np.isfinite(data).all() and (data[:, :7] > 0).all()
    with (DEST / f"{name}.json").open("w", encoding="utf-8", newline="\n") as f:
        f.write(
            "[\n" + ",\n".join(json.dumps([float(f"{x:.12g}") for x in row]) for row in data) + "\n]\n")


def main():
    DEST.mkdir(exist_ok=True)
    CoolProp.set_config_bool(CoolProp.OVERWRITE_FLUIDS, True)
    table("Water", heos("Water", 273, 623))
    table("Diesel", heos("n-Dodecane", 265, 473),
          (288.15, 832.5), [(313.15, 2.98)])
    table("JetA", jet_a())
    table("SAE5W30", oil(), (288.75, 852.7), [(313.15, 63.4), (373.15, 10.7)])
    data = {key: mixture(key) for key in MIXTURES}
    (DEST / "mixtures.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    copyfile(SOURCE / "LICENSE", DEST / "LICENSE.txt")
    copyfile(FUEL / "LICENSE", DEST / "FuelLib-LICENSE.txt")


if __name__ == "__main__":
    main()
