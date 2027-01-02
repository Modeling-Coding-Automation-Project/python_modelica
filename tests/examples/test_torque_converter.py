"""Stall, launch and coupling of three blade rows sharing a liquid circuit."""

import json

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from src.python_modelica.simulations.runner import run
from tests import ROOT


def test_torque_converter_oil_circuit_and_freewheel(tmp_path):
    diagram = json.loads(
        (ROOT / "src/python_modelica/examples/torque_converter.json").read_bytes())
    ProjectStore(tmp_path).create("", "demo", diagram)
    result = run(tmp_path / "demo")
    t, v = result.time, result.variables
    assert_allclose(t[[0, -1]], [0, 6])
    assert all(np.isfinite(signal).all() for signal in v.values())

    # The tank fixes charge pressure. It supplies no net flow or power.
    q = v["Pump_qA"]
    assert q.min() > 0
    assert_allclose(v["Charge_qA"], 0, atol=1e-12)
    for name in ("Pump", "Passage", "Turbine", "Stator"):
        assert_allclose(v[name + "_qA"], q)
        assert_allclose(v[name + "_qB"], -q)
    # The three changes in angular momentum cancel. Shaft power lost in
    # the loop equals the pressure loss in the passage and the blade rows.
    drive, output, reaction = v["Pump_tau"], -v["Turbine_tau"], v["Stator_tau"]
    assert_allclose(drive + reaction, output, atol=1e-9)
    power = drive * v["Pump_w"] - output * \
        v["Turbine_w"] + reaction * v["Stator_w"]
    losses = (v["Passage_pA"] - v["Passage_pB"]) * q + 3 * 2e5 * q**2
    assert losses.min() > 0
    assert_allclose(power, losses, atol=1e-7)

    # Braking the turbine still permits circulation and torque multiplication.
    stall = t < .5
    assert_allclose(v["Turbine_w"][stall], 0)
    assert_allclose(v["Stator_w"][stall], 0)
    assert_allclose(v["Freewheel_tau"][stall], reaction[stall])
    assert_allclose(drive[stall], 130, rtol=.01)
    assert_allclose(output[stall] / drive[stall], 2, rtol=.01)
    assert_allclose(v["controller_log:efficiency"][stall], 0)

    # A change in the stator reaction releases the one-way clutch.
    speed_ratio = v["Turbine_w"] / v["Pump_w"]
    assert v["Stator_w"].min() >= 0
    free = v["Stator_w"] > 0
    assert .80 < speed_ratio[free][0] < .87
    assert_allclose(v["Freewheel_tau"][free], 0)
    assert v["Stator_w"][-1] > 100
    assert .95 < speed_ratio[-1] < 1
    assert_allclose(output[-1], drive[-1], rtol=.001)
    assert_allclose(v["controller_log:speed_ratio"], speed_ratio)
    # The controller reads torque before updating the blade parameters.
    # With the same flow in each rotor, its ratio uses the preceding gains.
    ratio = v["controller_log:torque_ratio"]
    assert_allclose(ratio[1:], output[:-1] / drive[:-1])
    assert_allclose(v["controller_log:efficiency"], speed_ratio * ratio)
