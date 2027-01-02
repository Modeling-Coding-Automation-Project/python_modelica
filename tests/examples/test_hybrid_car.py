"""Check the assembled vehicle, tire loads and both halves of the skidpad."""

import shutil

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from src.python_modelica.app import _load_example
from src.python_modelica.blocks.physical import physical_parts


def _attachment(v, body, joint):
    """World position of a joint offset carried by a moving FBX part."""
    offset = np.array([joint["parameters"]["offset_" + axis]
                      for axis in "xyz"])
    origin = np.column_stack([v[body + "_" + axis] for axis in "xyz"])
    w = v[body + "_qw"][:, None]
    q = np.column_stack([v[body + "_q" + axis] for axis in "xyz"])
    return origin + offset + 2 * np.cross(q, np.cross(q, offset) + w * offset)


def test_hybrid_car_skidpad(tmp_path):
    diagram = _load_example("hybrid_car")
    assert diagram["settings"]["simulation_mode"] == "cpp"
    assert diagram["camera"]["followPosition"]["name"] == "Chassis"
    assert diagram["camera"]["navball"]
    if not shutil.which("cmake"):
        diagram["settings"]["simulation_mode"] = "numba"
    components, _ = physical_parts(diagram)
    parts = {b["name"]: b for b in components}
    assert not any(b["type"] in ("WorldForce", "WorldTorque")
                   for b in parts.values())
    ground = parts["Skidpad"]["pins"]["frame_a"]
    assert ground == parts["World"]["pins"]["frame_b"]
    wheels = ("FL", "FR", "RL", "RR")
    for corner in wheels:
        road = parts[f"{corner}.Road"]
        assert road["type"] == "MagicFormulaTire3D"
        assert road["pins"]["frame_a"] == ground
        assert road["pins"]["frame_b"] == parts[f"{corner}.Tire"]["pins"]["frame_a"] != ground
        assert parts[f"{corner}.Brake"]["type"] == "HydraulicDiscBrake"
        assert parts[f"Suspension_{corner}.Strut"]["type"] == "Prismatic"
    assert [name for name, part in parts.items() if part["type"] ==
            "Differential"] == ["Rear_def"]
    assert {name for name, part in parts.items(
    ) if part["type"] == "FrictionClutch"} == {"CL1", "CL2"}
    assert [name for name, part in parts.items() if part["type"] ==
            "AngularVelocitySource"] == ["Steering.Driver"]

    store = ProjectStore(tmp_path)
    project = store.create("", "skidpad", diagram)
    store.run(project["path"], project["revision"])
    with np.load(tmp_path / "skidpad" / "result.npz") as result:
        v = dict(result)
    t = v.pop("time")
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
        assert_allclose(
            np.hypot(x[section], y[section] - side * 9.125), 9.125, atol=.55)
        assert_allclose(np.trapezoid(
            v["Chassis_wz"][section], t[section]), side * 2 * np.pi, atol=.4)

    # One common shaft, a compliant coupling and the transmission input clutch.
    assert_allclose(v["CL1_S"], v["ElectricDrive.Motor_w"] -
                    v["Engine_w"], atol=1e-7)
    assert_allclose(v["CL2_S"], v["Input_w"] - v["Drum_w"], atol=1e-7)
    assert_allclose(v["Gearbox_wB"], v["Input_w"], atol=1e-7)
    assert_allclose(v["Gearbox_wF"], v["Rear_def_wD"], atol=1e-7)
    assert_allclose(v["Rear_def_wD"], 1.6 *
                    (v["RL.Spindle_w"] + v["RR.Spindle_w"]), atol=1e-7)
    gears = v["controller_log:hybrid.gear"]
    assert gears[np.r_[True, np.diff(gears) != 0]].tolist() == [1, 2, 1]
    motor, pack = v["ElectricDrive.Motor_i"], v["ElectricDrive.Pack_i"]
    coupled = (abs(v["CL1_S"]) < 1e-6) & (abs(v["CL2_S"])
                                          < 1e-6) & (v["Engine_P"] > 1000)
    assert np.any((v["CL1_tK"] == 0) & (v["Engine_w"] == 0)
                  & (motor > 5) & (speed > 1))
    assert np.any((t < .4) & (v["CL2_S"] < -1) & (v["CL2_lossPower"] > 10))
    assert np.any((v["CL1_tau"] < -35) & (v["CL1_S"] > 2) & (motor > 20))
    assert np.any(coupled & (motor > 5) & (pack < -1))
    assert np.any(coupled & (motor < -5) & (pack > 1))
    assert v["Engine_P"].max() > 5000
    assert v["ElectricDrive.Pack_i"].min() < -10
    # Regeneration charges the battery during the crossover as well as on exit.
    middle = np.abs(t - t[crossings[1]]) < 1
    regen = (v["CL1_tK"] == 0) & (motor < -5) & (pack > 5)
    assert regen[middle].any() and regen[t > t[crossings[2]]].any()

    # The rack steers both uprights through the tie rods. Check the actual
    # moving endpoints on both sides of each closed linkage throughout the run.
    assert_allclose(v["Steering.Rack_s"], .01 *
                    v["Steering.Column_phi"], atol=1e-10)
    for corner in wheels:
        prefix = f"Suspension_{corner}."
        if corner.startswith("F"):
            assert np.ptp(v[prefix + "LowerPivot_phi"]) > .05
            assert_allclose(_attachment(v, prefix + "TieRod", parts[prefix + "TieOuter"]),
                            _attachment(v, corner + ".Upright", parts[prefix + "SteeringArm"]), atol=1e-6)
        else:
            for link in ("LowerF", "LowerR", "UpperF", "UpperR", "ToeLink"):
                assert np.ptp(v[prefix + link + "Inner_phi1"]) > .05
                assert_allclose(_attachment(v, prefix + link, parts[prefix + link + "Outer"]),
                                _attachment(v, corner + ".Upright", parts[prefix + link + "Socket"]), atol=1e-6)
    left, right = (v["controller_log:steering." + key]
                   for key in ("left_deg", "right_deg"))
    for side, inner, outer in ((1, "L", "R"), (-1, "R", "L")):
        apex = np.argmax(side * y)
        assert left[apex] > right[apex] and min(
            side * left[apex], side * right[apex]) > 12
        for axle in ("F", "R"):
            assert v[axle + outer + ".Road_fz"][apex] > v[axle +
                                                          inner + ".Road_fz"][apex]
            assert (v[f"Suspension_{axle}{outer}.Strut_s"][apex] >
                    v[f"Suspension_{axle}{inner}.Strut_s"][apex])

    weight = 1600 * diagram["settings"]["gravity"]
    for corner in wheels:
        # FBX origins coincide with the four spin axes; a tilted wheel still
        # uses a level heading frame to report all six load components.
        tire = corner + ".Tire_"
        assert_allclose(v[tire + "x"][0] - x[0],
                        1.412 if corner[0] == "F" else -1.412)
        assert_allclose(v[tire + "y"][0], .7875 if corner[1]
                        == "L" else -.7875)
        road = corner + ".Road_"
        assert_allclose(v[road + "fz"][0], weight / 4, atol=.01)
        assert np.min(v[road + "fz"]) > 0
        for key in ("fx", "fy", "fz", "mx", "my", "mz"):
            assert np.ptp(v[road + key]) > 1
        assert np.ptp(v[f"Suspension_{corner}.Strut_s"]) > .03
        assert v[corner + ".Brake_tau"][t > t[crossings[2]]].max() > 100
