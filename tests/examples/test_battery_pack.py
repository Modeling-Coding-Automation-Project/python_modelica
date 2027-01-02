"""Discharge a shared 16 × 6 cell model into its 1 Ω load."""

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from src.python_modelica.app import _load_example
from src.python_modelica.libraries import read_diagrams
from src.python_modelica.simulations.runner import run


def test_battery_pack_discharge_and_thermal_chain(tmp_path):
    diagram = _load_example("battery_pack")
    ProjectStore(tmp_path).create("", "pack", diagram)
    folder = tmp_path / "pack"
    expanded, root, libraries = read_diagrams(folder)
    assert expanded == diagram
    assert libraries.keys() == {"BatteryModule", "BatteryCell"}
    pack = next(b["diagram"] for b in root["blocks"] if b["name"] == "Pack")
    for level, library, count in [
        (pack, "./BatteryModule",
         16), (libraries["BatteryModule"], "./BatteryCell", 6),
    ]:
        refs = [b for b in level["blocks"] if b.get("library") == library]
        assert len(refs) == count
        assert all("diagram" not in b for b in refs)

    result = run(folder)
    t, y = result.time, result.variables

    def cells(signal):
        return np.stack([y[f"Pack.Module{m}.Cell{c}.{signal}"]
                         for m in range(1, 17) for c in range(1, 7)])

    # Currents are positive into the load and negative into the cells.
    current = y["Load.Resistor_i"]
    assert np.all(current > 0)
    assert_allclose(y["Load.Resistor_v"], current)
    assert_allclose(cells("Battery_v").sum(axis=0), y["Load.Resistor_v"])
    assert_allclose(cells("Battery_i") + current, 0, atol=1e-9)
    soc = cells("Battery_soc")
    assert_allclose(soc[:, 0], .78)
    assert np.all(np.diff(soc, axis=1) < 0)
    assert_allclose(.78 - soc[:, -1],
                    np.trapezoid(current, t) / (31 * 3600), atol=5e-5)
    assert np.all(soc[:, -2] > .001) and soc[:, -1].min() <= .001

    # Heat crosses each convection element from the preceding cell. Only
    # the first cell sees ambient directly. The far end is insulated.
    temperature = cells("Battery_T")
    assert_allclose(temperature[:, 0], 288.15)
    flux = cells("Convection_Q_flow")
    assert_allclose(flux, -100 * .1019 * np.diff(temperature,
                    axis=0, prepend=288.15), atol=1e-9)
    assert_allclose(y["Pack.Insulator_Q_flow"], 0, atol=1e-9)
    cell_heat = cells("Battery_Q_flow")
    assert_allclose(cell_heat, -np.diff(flux, axis=0, append=0), atol=1e-9)
    assert_allclose(cell_heat.sum(axis=0), -
                    y["Pack.Ambient_Q_flow"], atol=1e-9)

    # Independent integration of the series current and 96 RC and heat
    # balances with DOP853. Interpolate the cutoff between accepted ticks.
    assert_allclose(np.interp([0, 100], t, current),
                    [202.91385, 184.82468], atol=.03)
    assert_allclose(np.interp(100, t, soc[0]), .608327, atol=5e-5)
    assert_allclose(np.interp(100, t, cells(
        "Battery_vRC")[0]), -.36908, atol=.001)
    assert_allclose(np.interp(100, t, temperature[0]), 315.964, atol=.03)
    assert_allclose(np.interp(100, t, temperature[5]), 330.528, atol=.03)
    cutoff = np.interp(.001, soc[0, ::-1], t[::-1])
    assert_allclose(cutoff, 485.235, atol=.05)
    assert_allclose(np.interp(cutoff, t, temperature[0]), 359.432, atol=.03)
    assert_allclose(
        np.interp(cutoff, t, temperature.max(axis=0)), 479.612, atol=.03)
    with np.load(folder / "result.npz", allow_pickle=False) as archive:
        assert_allclose(archive["time"], t)
        assert_allclose(
            archive["Pack.Module16.Cell6.Battery_T"], temperature[-1])
