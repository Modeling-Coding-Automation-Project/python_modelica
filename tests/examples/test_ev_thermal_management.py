"""Drive, recover energy, then charge on a hot day with both cooling loops active."""

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica.app import _load_example
from src.python_modelica.simulations.runner import run
from tests.support.models import load_model


def test_ev_thermal_management(tmp_path):
    load_model(tmp_path, _load_example("ev_thermal_management"))
    result = run(tmp_path / "project")
    t, v = result.time, result.variables
    assert t[0] == 0 and t[-1] == 360
    assert all(np.isfinite(values).all() for values in v.values())

    speed = v["Powertrain.Motor.Drive_w"] * .334 / 9 * 3.6
    assert_allclose(speed[(t > 75) & (t < 180)], 130, atol=.5)
    assert_allclose(speed[t >= 245], 0, atol=.1)
    soc = v["Powertrain.Pack_soc"]
    cruise, braking, stopped, charging = np.searchsorted(t, [100, 185, 230, 250])
    assert soc[0] > soc[cruise] > soc[braking]
    assert soc[braking] < soc[stopped] and soc[charging] < soc[-1]
    assert_allclose(v["Powertrain.Charger_i"][t < 250], 0)
    assert (v["Powertrain.Pack_i"][t >= 250] > 0).all()

    # Both legs of the motor's transformer connect to the high-voltage bus.
    bus = v["Powertrain.Pack_v"]
    motor = bus * (v["Powertrain.Motor.Inverter_i1"] + v["Powertrain.Motor.Inverter_i2"])
    copper = v["Powertrain.Motor.Copper_Q_flow"]
    assert motor.max() > 0 > motor.min()
    assert_allclose(motor, v["Powertrain.Motor.Drive_v"] * v["Powertrain.Motor.Drive_i"] + copper, atol=1e-8)
    assert_allclose(copper, v["Cooling.MotorHX_Q_flow"] + v["Powertrain.Motor.Stator_Q_flow"], atol=1e-8)

    # The converter feeds actual 12 V loads. Its losses heat the casing and coolant.
    power = bus * v["Powertrain.DCDC.Reduction_i1"]
    loads = sum(v[f"Powertrain.Aux.{name}_v"] * v[f"Powertrain.Aux.{name}_i"]
                for name in ("Pump1", "Pump2", "Fan", "Blower"))
    loss = v["Powertrain.DCDC.SwitchLoss_Q_flow"]
    assert_allclose(v["Powertrain.Aux.Fan_v"], 12, atol=.2)
    assert_allclose(loads / power, .8, atol=.01)
    assert_allclose(power, loads + loss)
    assert_allclose(loss, v["Cooling.ElectronicsHX_Q_flow"] + v["Powertrain.DCDC.Converter_Q_flow"])
    assert_allclose(v["Powertrain.Pack_Q_flow"], -v["Cooling.BatteryHX_Q_flow"])

    # The pressure datum supplies no refrigerant. Both the cabin and the
    # battery chiller feed the evaporator, and the front airflow takes the heat.
    assert_allclose(v["Refrigerant.Suction_mA"], 0, atol=1e-12)
    assert_allclose(v["Refrigerant.Compressor_xA"], 1)
    assert_allclose(v["Refrigerant.CondenserTank_xB"], 0)
    quality = v["Refrigerant.Expansion_xB"]
    assert ((quality > 0) & (quality < 1)).all()
    absorbed = v["Refrigerant.EvaporatorTank_Q_flow"]
    rejected = -v["Refrigerant.CondenserTank_Q_flow"]
    work = v["Refrigerant.CompressorWork_Q_flow"]
    assert_allclose(work, v["Refrigerant.Discharge_Q_flow"])
    assert_allclose(absorbed, v["Cooling.ChillerHX_Q_flow"] - v["Cabin.Supply_Q_flow"])
    assert_allclose(v["FrontAir_Q_flow"], rejected + v["Cooling.Core_Q_flow"])
    assert_allclose(np.trapezoid(rejected, t), np.trapezoid(absorbed + work, t), rtol=.001)

    assert_allclose(v["Cabin.Air_T"][0], 313.15)
    assert_allclose(v["Cabin.Air_T"][t >= 180], 295.15, atol=.5)
    assert (v["Cabin.Supply_T"][t >= 180] < v["Cabin.Air_T"][t >= 180]).all()
    assert v["Powertrain.Pack_T"][-1] < v["Powertrain.Pack_T"][0] - 3
    for name in ("Powertrain.Motor.Stator_T", "Powertrain.DCDC.Converter_T"):
        assert v[name][0] < v[name][-1] < v[name].max()
