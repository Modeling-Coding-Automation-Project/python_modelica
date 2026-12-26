"""Follow the heat input through the closed steam loop, shaft and grid."""

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica.app import _load_example
from src.python_modelica.blocks.water import saturation
from src.python_modelica.simulations.runner import run
from tests.support.models import load_model


def test_steam_turbine_drives_pmsm_and_exports_power_to_grid(tmp_path):
    data = _load_example("thermal_power")
    load_model(tmp_path, data)
    result = run(tmp_path / "project")
    y = result.variables
    assert_allclose(y["Boiler_Q_flow"], 33000)
    _, hf, hg, _, _ = saturation(1e6)
    steam = y["Turbine_HA"] / y["Turbine_mA"]
    assert steam[0] < hf < hg < steam[-1]
    assert_allclose(y["Turbine_pA"], 1e6)
    assert_allclose(y["Turbine_pB"], 1e5)
    assert_allclose(y["Turbine_mA"], .012)
    assert_allclose(y["Hotwell_mA"], 0, atol=1e-12)
    _, liquid, vapor, _, _ = saturation(1e5)
    assert liquid < y["Condenser_HA"][-1] / y["Condenser_mA"][-1] < vapor
    assert np.all(y["Condenser_HB"] / y["Condenser_mB"] < liquid)
    assert_allclose(y["Boiler_HA"], -y["Condenser_HB"])

    shaft = -y["Turbine_tau"] * y["Turbine_w"]
    assert_allclose(shaft, y["Turbine_HA"] + y["Turbine_HB"], atol=1e-8)
    assert_allclose(y["Turbine_w"], y["Generator_w"])
    assert_allclose(y["Generator_w"][-1] * 30/np.pi, 1500, atol=.1)
    assert_allclose(shaft[steam <= hf], 0)

    # Source currents point into the grid. The line dissipates I²R per phase.
    power = sum(y["Grid_v"+k] * y["Grid_i"+k] for k in "abc")
    sent = -sum(y["Generator_v"+k] * y["Generator_i"+k] for k in "abc")
    losses = .1 * sum(y["Line_i"+k]**2 for k in "abc")
    assert_allclose(sent, power + losses, atol=1e-8)
    assert_allclose(power[0], 0, atol=1e-8)
    cycle = result.time > result.time[-1] - .02
    assert 4100 < power[cycle].mean() < sent[cycle].mean() < shaft[cycle].mean() < 4400
    assert_allclose((shaft + y["Cooling_Q_flow"])[-1], 33000, rtol=.001)
    with np.load(tmp_path / "project/result.npz", allow_pickle=False) as archive:
        assert set(archive.files) == {"time", *y}
        assert {"Grid_P", "Turbine_shaftPower", "Rotor_load"}.isdisjoint(archive.files)
        assert {"Boiler_x", "Boiler_h", "Condenser_TA", "Generator_id", "Generator_Te",
                "Line_iLinea_0"}.issubset(archive.files)
