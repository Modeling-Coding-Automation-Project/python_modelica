"""Follow the heat input through the closed steam loop, shaft and grid."""

from runpy import run_path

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
    heat = y["Furnace_Q0"]
    assert_allclose(y["Boiler_Q_flow"], heat)
    assert_allclose(heat[0], 33000)
    assert np.all((heat >= 0) & (heat <= 40000))
    # 1 ms controller, 0.5 ms simulation
    assert_allclose(heat[1::2], heat[:-1:2])
    _, hf, hg, _, _ = saturation(1e6)
    steam = y["Turbine_HA"] / y["Turbine_mA"]
    assert steam[0] < hf < hg < steam[-1]
    assert_allclose(y["Turbine_pA"], 1e6)
    assert_allclose(y["Turbine_pB"], 1e5)
    assert_allclose(y["TPFS1_dp"], y["Turbine_pA"] - y["Turbine_pB"])
    assert_allclose(y["TPFS1_H"], y["Turbine_HA"])
    assert_allclose(y["Turbine_mA"], .012)
    assert_allclose(y["Hotwell_mA"], 0, atol=1e-12)
    _, liquid, vapor, _, _ = saturation(1e5)
    inlet = y["Condenser_HA"] / y["Condenser_mA"]
    assert liquid < inlet[result.time < 1][-1] < vapor < inlet[-1]
    assert np.all(y["Condenser_HB"] / y["Condenser_mB"] < liquid)
    assert_allclose(y["Boiler_HA"], -y["Condenser_HB"])

    shaft = -y["Turbine_tau"] * y["Turbine_w"]
    assert_allclose(shaft, y["Turbine_HA"] + y["Turbine_HB"], atol=1e-8)
    assert_allclose(y["Turbine_w"], y["Generator_w"])
    assert_allclose(y["RS1_power"], y["Generator_tau"]
                    * y["Generator_w"], atol=1e-8)
    assert_allclose(y["Generator_w"][-1] * 30 / np.pi, 1500, atol=.1)
    assert_allclose(shaft[steam <= hf], 0)

    # Source currents point into the grid. The line dissipates I²R per phase.
    power = sum(y["Grid_v" + k] * y["Grid_i" + k] for k in "abc")
    sent = y["TPS1_activePower"]
    assert_allclose(sent, sum(y["Line_v" + k] * y["Line_i" + k]
                    for k in "abc"), atol=1e-8)
    assert_allclose(sent, -sum(y["Generator_v" + k]
                    * y["Generator_i" + k] for k in "abc"))
    losses = .1 * sum(y["Line_i" + k]**2 for k in "abc")
    assert_allclose(sent, power + losses, atol=1e-8)
    assert_allclose(power[0], 0, atol=1e-8)
    for end, target in [(1, 4000), (2, 5000)]:
        cycle = (result.time >= end - .02) & (result.time < end)
        assert_allclose(sent[cycle].mean(), target, atol=1)
        assert power[cycle].mean() < sent[cycle].mean() < shaft[cycle].mean()
        assert_allclose((shaft + y["Cooling_Q_flow"])
                        [cycle], heat[cycle], rtol=.001)
    with np.load(tmp_path / "project/result.npz", allow_pickle=False) as archive:
        assert set(archive.files) == {"time", *y}
        assert {"Line_P", "Grid_P", "Turbine_shaftPower",
                "Rotor_load"}.isdisjoint(archive.files)
        assert {"Boiler_x", "Boiler_h", "Condenser_TA", "Generator_id", "Generator_Te",
                "Line_iLinea_0"}.issubset(archive.files)


def test_furnace_responds_to_measured_power_and_recovers_from_saturation(tmp_path):
    data = _load_example("thermal_power")
    load_model(tmp_path, data)
    controller = run_path(
        str(tmp_path / "project/controller.py"))["Controller"]()
    dt = data["settings"]["controller_time_step"]

    # Keep power at zero long enough to saturate the heater, then raise
    # the measured power above the 4 kW command without changing the command.
    for index in range(200):
        _, heat = controller.step(index * dt, TPS1_activePower=0)
    assert heat == 40000
    recovery = [controller.step(index * dt, TPS1_activePower=4500)[1]
                for index in range(200, 221)]
    assert 0 < recovery[-1] < recovery[0] < heat
