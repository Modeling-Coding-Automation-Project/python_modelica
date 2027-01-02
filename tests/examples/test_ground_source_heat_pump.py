"""Exercise the 48-hour R410A cycle, water circuit and four-room controller."""

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica.app import _load_example
from src.python_modelica.simulations.runner import run
from tests.support.models import load_model


def test_ground_source_heat_pump(tmp_path):
    diagram = _load_example("ground_source_heat_pump")
    assert diagram["settings"]["two_phase_fluid"] == "R410A"
    load_model(tmp_path, diagram)
    result = run(tmp_path / "project")
    t, v = result.time, result.variables
    assert t[0] == 0 and t[-1] == 48 * 3600
    assert all(np.isfinite(values).all() for values in v.values())

    # The weather repeats daily. The controller regulates the mean of
    # differently insulated rooms, including the two coldest nights.
    hours = t / 3600
    outdoor = v["House.Outdoor_T"] - 273.15
    ground = v["GroundLoop.Ground_T"] - 273.15
    assert_allclose([outdoor[0], outdoor.min(), outdoor.max()], [5, -1, 11])
    assert_allclose([ground[0], ground.min(), ground.max()], [10, 8, 12])
    rooms = np.array([v[f"House.Room{i}_T"] for i in range(1, 5)]) - 273.15
    assert_allclose(rooms[:, 0], 5)
    assert_allclose(rooms.mean(axis=0)[hours >= 3], 23, atol=.1)
    assert (rooms[0, hours >= 3] < rooms[3, hours >= 3]).all()
    for i in range(1, 5):
        assert_allclose(
            v[f"House.Radiator{i}_qA"], v["Distribution_flowRate"] / 4)

    # The suction datum sets pressure without supplying refrigerant.
    flow = v["Compressor.Flow_mA"]
    assert (flow > 0).all()
    assert_allclose(v["Suction_mA"], 0, atol=1e-12)
    for block in ("Condenser", "ExpansionValve", "Evaporator"):
        assert_allclose(v[f"{block}_mA"], flow)
    assert (v["Condenser_pA"] > v["Evaporator_pA"]).all()
    assert_allclose(v["Compressor.Flow_xA"], 1)
    assert_allclose(v["Condenser_xB"], 0)
    assert ((v["ExpansionValve_xB"] > 0) & (v["ExpansionValve_xB"] < 1)).all()
    assert_allclose(v["ExpansionValve_HA"], -v["ExpansionValve_HB"])
    superheat = v["Evaporator_TB"] - v["Evaporator_TA"]
    assert_allclose(superheat[hours >= 3], 6, atol=.2)

    # Power is held between controller ticks. Over two days the difference
    # in stored refrigerant enthalpy is small compared with energy delivered.
    power = v["Compressor.Power_Q0"]
    absorbed = v["Evaporator_Q_flow"]
    delivered = -v["Condenser_Q_flow"]
    assert (absorbed > 0).all() and (power > 0).all()
    assert_allclose(delivered, v["HotSide_Q_flow"])
    assert power[outdoor < 0].mean() > power[outdoor > 10].mean()
    work = np.dot(power[:-1], np.diff(t))
    heat = np.trapezoid(delivered, t)
    assert_allclose(heat, work + np.trapezoid(absorbed, t), rtol=1e-3)
    assert 3 < heat / work < 4
