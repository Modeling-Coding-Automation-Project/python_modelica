"""Check the assembled vehicle, tire loads and both halves of the skidpad."""

import shutil

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from src.python_modelica.app import _load_example
from src.python_modelica.blocks.electrical import physical_blocks
from src.python_modelica.simulations.runner import run


def test_hybrid_car_skidpad(tmp_path):
    diagram = _load_example("hybrid_car")
    assert diagram["settings"]["simulation_mode"] == "cpp"
    if not shutil.which("cmake"):
        diagram["settings"]["simulation_mode"] = "numba"
    parts = {b["name"]: b for b in physical_blocks(diagram)}
    assert not any(b["type"] in ("WorldForce", "WorldTorque") for b in parts.values())
    wheels = ("FL", "FR", "RL", "RR")
    for corner in wheels:
        assert parts[f"{corner}.Road"]["type"] == "MagicFormulaTire3D"
        assert parts[f"{corner}.Brake"]["type"] == "HydraulicDiscBrake"
        assert parts[f"Spring_{corner}"]["type"] == "Prismatic"

    ProjectStore(tmp_path).create("", "skidpad", diagram)
    result = run(tmp_path / "skidpad")
    t, v = result.time, result.variables
    assert_allclose(t[[0, -1]], [0., 28.])
    assert all(np.isfinite(series).all() for series in v.values())

    # Use the actual chassis trajectory independently of the controller's reference.
    x, y = v["Chassis_x"], v["Chassis_y"]
    speed = np.hypot(v["Chassis_vx"], v["Chassis_vy"])
    assert x[0] < -12 and x[-1] > 12
    assert speed[0] == 0 and speed[-1] < .01 and 6 < speed.max() < 7
    crossings = np.flatnonzero((x[:-1] < 0) & (x[1:] >= 0))
    assert len(crossings) == 3
    assert_allclose(y[crossings], 0, atol=.4)
    for side, start, stop in zip((1, -1), crossings[:-1], crossings[1:]):
        section = slice(start, stop)
        assert (side * y[section]).max() > 18
        assert_allclose(np.hypot(x[section], y[section] - side*9.125), 9.125, atol=.55)
        assert_allclose(np.trapezoid(v["Chassis_wz"][section], t[section]), side*2*np.pi, atol=.4)

    # The front differential follows the motor, the rear one the engine.
    assert_allclose(v["ElectricDrive.Motor_w"], 5 * (v["FL.Spindle_w"] + v["FR.Spindle_w"]), atol=1e-9)
    assert_allclose(v["Engine_w"], 4.5 * (v["RL.Spindle_w"] + v["RR.Spindle_w"]), atol=1e-9)
    assert v["Engine_P"].max() > 5000
    assert v["ElectricDrive.Pack_i"].min() < -10
    # Regeneration charges the battery during the crossover as well as on exit.
    middle = np.abs(t - t[crossings[1]]) < 1
    assert v["ElectricDrive.Pack_i"][middle].max() > 5
    assert v["ElectricDrive.Pack_i"][t > t[crossings[2]]].max() > 5
    assert_allclose(v["Steering.Rack_s"], .01*v["Steering.Column_phi"], atol=1e-10)
    for side, inner, outer in ((1, "FL", "FR"), (-1, "FR", "FL")):
        apex = np.argmax(side*y)
        assert side*v[inner + ".Kingpin_phi"][apex] > side*v[outer + ".Kingpin_phi"][apex] > .2
        assert v[outer + ".Road_fz"][apex] > v[inner + ".Road_fz"][apex]
        assert v["Spring_" + outer + "_s"][apex] > v["Spring_" + inner + "_s"][apex]

    weight = 1600 * diagram["settings"]["gravity"]
    for corner in wheels:
        # FBX origins coincide with the four spin axes; a tilted wheel still
        # uses a level heading frame to report all six load components.
        tire = corner + ".Tire_"
        assert_allclose(v[tire + "x"][0] - x[0], 1.412 if corner[0] == "F" else -1.412)
        assert_allclose(v[tire + "y"][0], .7875 if corner[1] == "L" else -.7875)
        road = corner + ".Road_"
        assert_allclose(v[road + "fz"][0], weight/4, atol=.01)
        assert np.min(v[road + "fz"]) > 0
        for key in ("fx", "fy", "fz", "mx", "my", "mz"):
            assert np.ptp(v[road + key]) > 1
        assert np.ptp(v["Spring_" + corner + "_s"]) > .03
        assert v[corner + ".Brake_tau"][t > t[crossings[2]]].max() > 100
