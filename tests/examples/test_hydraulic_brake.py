"""Stop a rotor, hold it under load and release the hydraulic brake."""

import json

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from src.python_modelica.simulations.runner import run
from tests import ROOT


def test_hydraulic_brake_stops_holds_and_releases_the_rotor(tmp_path):
    diagram = json.loads(
        (ROOT / "src/python_modelica/examples/hydraulic_brake.json").read_bytes())
    ProjectStore(tmp_path).create("", "brake", diagram)
    result = run(tmp_path / "brake")
    t, v = result.time, result.variables
    pressure, torque, speed = v["Brake_pA"], v["Brake_tau"], v["Rotor_w"]
    assert_allclose(t[[0, -1]], [0, 3.5])
    assert_allclose(speed[t <= .5], 100)
    assert_allclose(pressure[t <= .5], 0)
    assert_allclose(v["Master_qA"] + v["Inlet_qA"], 0, atol=1e-15)
    assert_allclose(v["Inlet_qB"] + v["Outlet_qA"] +
                    v["Brake_qA"], 0, atol=1e-15)

    # The master stays pressurized while the isolated caliper vents to the reservoir.
    assert_allclose(v["Master_pA"][(t >= .6) & (t < .95)],
                    900 / .0003, rtol=1e-5)
    assert_allclose(pressure[(t >= .55) & (t < .70)], 2.316e6, rtol=.001)
    vent = (t >= .70) & (t < .74)
    assert np.all(v["Reservoir_qA"][vent] > 0)
    assert np.all(np.diff(pressure[vent]) < 0)
    assert_allclose(pressure[(t >= .74) & (t < .95)], .5795e6, rtol=.001)
    assert_allclose(pressure[(t >= 1.5) & (t <= 3)], 3e6, rtol=1e-6)
    assert 0 <= pressure[-1] < 1

    # Both pads dissipate the initial kinetic energy before the load is applied.
    stop = np.flatnonzero(speed == 0)[0]
    assert 2.27 < t[stop] < 2.29
    braking = slice(0, stop + 1)
    assert np.all(np.diff(speed[braking]) <= 0)
    assert_allclose(torque[(t >= 1.5) & (t <= 2)], 600, rtol=1e-5)
    assert 600 < torque.max() <= 660
    work = np.trapezoid(torque[braking] * speed[braking], t[braking])
    assert_allclose(work, .5 * 9 * 100**2, rtol=1e-6)

    # Static friction balances the load until falling pressure can no longer hold it.
    load = np.where(t >= 2.4, 200, 0)
    assert_allclose(v["Load_tau0"], load)
    assert_allclose(v["Rotor_tau"], load - torque, atol=1e-10)
    restart = np.flatnonzero((t >= 3) & (speed > 0))[0]
    assert 3.04 < t[restart] < 3.05
    assert pressure[restart] < 3e6 * 200 / 660
    held = slice(stop, restart)
    assert np.all(speed[held] == 0)
    assert np.all(v["Rotor_phi"][held] == v["Rotor_phi"][stop])
    assert_allclose(torque[held], load[held])
    assert np.all(np.diff(speed[restart:]) > 0)
    assert speed[-1] > 9
