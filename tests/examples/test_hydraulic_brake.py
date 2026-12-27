"""Brake a freely spinning rotor through the master cylinder and metering valves."""

import json

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from src.python_modelica.simulations.runner import run
from tests import ROOT


def test_hydraulic_brake_modulates_pressure_and_stops_the_rotor(tmp_path):
    diagram = json.loads((ROOT / "src/python_modelica/examples/hydraulic_brake.json").read_bytes())
    ProjectStore(tmp_path).create("", "brake", diagram)
    result = run(tmp_path / "brake")
    t, v = result.time, result.variables
    pressure, torque, speed = v["Brake_pA"], v["Brake_tau"], v["Rotor_w"]
    assert_allclose(t[[0, -1]], [0, 3])
    assert_allclose(speed[t <= .5], 100)
    assert_allclose(pressure[t <= .5], 0)
    assert_allclose(v["Master_qA"] + v["Inlet_qA"], 0, atol=1e-15)
    assert_allclose(v["Inlet_qB"] + v["Outlet_qA"] + v["Brake_qA"], 0, atol=1e-15)

    # The master stays pressurized while the isolated caliper vents to the reservoir.
    assert_allclose(v["Master_pA"][(t >= .6) & (t < .95)], 900 / .0003, rtol=1e-5)
    assert_allclose(pressure[(t >= .55) & (t < .70)], 2.316e6, rtol=.001)
    vent = (t >= .70) & (t < .74)
    assert np.all(v["Reservoir_qA"][vent] > 0)
    assert np.all(np.diff(pressure[vent]) < 0)
    assert_allclose(pressure[(t >= .74) & (t < .95)], .5795e6, rtol=.001)
    assert_allclose(pressure[(t >= 1.5) & (t <= 2.5)], 3e6, rtol=1e-6)
    assert 0 <= pressure[-1] < 1

    assert_allclose(v["Rotor_tau"], -torque)
    assert_allclose(torque.max(), 600)
    assert np.all(np.diff(speed) <= 0)
    assert np.all(speed >= 0)
    assert 2.30 < t[speed < .01][0] < 2.31
    assert_allclose(speed[t >= 2.5], 0, atol=1e-9)
    assert_allclose(np.trapezoid(torque * speed, t), .5 * 9 * 100**2, rtol=1e-6)
