"""Four speed-controlled BLDC motors lift the free aircraft off its four feet."""

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica.app import _load_example, create_mechanism_app
from src.python_modelica.projects import ProjectStore
from src.python_modelica.simulations import runner
from tests import ROOT


def test_moving_one_mount_only_moves_its_hub_and_blade(tmp_path):
    data = _load_example("multicopter")
    blocks = {b["name"]: b for b in data["blocks"]}
    assert blocks["Drive_FL"]["library"] == blocks["Drive_RR"]["library"]
    blocks["Mount_FL"]["parameters"]["offset_z"] += .02
    store = ProjectStore(tmp_path)
    store.create("", "aircraft", data)
    scene = create_mechanism_app(store, build=False).test_client().get("/api/mechanism").json
    points = {b["name"]: b["position"] for b in scene["bodies"] + scene["joints"]}
    assert_allclose(points["Drive_FL.Rotor"], [.0813173, .0813173, .0905])
    assert_allclose(points["Prop_FL_CW"], points["Drive_FL.Rotor"])
    assert_allclose(points["Drive_RR.Rotor"], [-.0813173, -.0813173, .0705])
    assert_allclose(points["Prop_RR_CW"], points["Drive_RR.Rotor"])


def test_multicopter_takes_off_with_four_counter_rotating_drives(tmp_path):
    examples = ROOT / "src/python_modelica/examples"
    data = _load_example("multicopter")
    store = ProjectStore(tmp_path)
    saved = store.create("", "aircraft", data)
    folder = tmp_path / "aircraft"
    assert (folder / "controller.py").is_file()
    assert store.load("aircraft") == saved
    models = [b["mesh"] for b in data["blocks"] if "mesh" in b]
    assert len(set(models)) == 5
    for name in models:
        assert name.endswith(".fbx")
        assert (folder / name).read_bytes() == (examples / name).read_bytes()

    viewer = create_mechanism_app(store, build=False).test_client()
    scene = viewer.get("/api/mechanism").json
    assert len(scene["joints"]) == 4 and len(scene["bodies"]) == 6
    assert scene["time"] == []
    assert scene["camera"] == data["camera"]
    bodies = {body["name"]: body for body in scene["bodies"]}
    for rotor in scene["joints"]:
        assert rotor["type"] == "PropellerForce"
        arm = rotor["name"].split(".")[0].removeprefix("Drive_")
        # Body axes are +X forward, +Y left, +Z up.
        x = .0813173 if arm[0] == "F" else -.0813173
        y = .0813173 if arm[1] == "L" else -.0813173
        assert_allclose(rotor["position"], [x, y, .0705])
        blade = "CW" if arm in ("FL", "RR") else "CCW"
        assert_allclose(bodies[f"Prop_{arm}_{blade}"]["position"], rotor["position"])
    points = np.asarray(next(p["points"] for p in scene["proxies"] if "points" in p))
    feet = points[points[:, 2] == 0]
    assert_allclose(abs(feet), [[.04973, .03908, 0]] * 4)

    simulation = runner.run(folder)
    result, time = simulation.variables, simulation.time
    steady = time >= .35
    assert_allclose(result["GroundContact_fn"][0], .5 * 9.80665)
    assert_allclose(result["GroundContact_gap"][0], -.5 * 9.80665 / (4 * 25_000))
    assert_allclose(result["GroundContact_fn"][time >= .12], 0)
    for key in ("x", "y", "vx", "vy", "wx", "wy", "wz", "qx", "qy", "qz"):
        assert_allclose(result["Airframe_" + key], 0., atol=1e-10)
    for arm, sign in (("FL", -1), ("FR", 1), ("RL", 1), ("RR", -1)):
        drive = f"Drive_{arm}."
        rotor, motor = drive + "Rotor_", drive + "BLDC_"
        w = result[motor + "w"]
        assert w[0] == 0 and result[drive + "AC_V"].max() > 0
        assert_allclose(w[steady] * 30 / np.pi, 9500, atol=3)
        assert_allclose(result[rotor + "w"], w)
        blade = "CW" if sign < 0 else "CCW"
        assert_allclose(result[f"Prop_{arm}_{blade}_wz"], sign*w, atol=1e-10)
        # The blade frame follows the hub throughout rotation and ascent.
        assert_allclose(result[f"Prop_{arm}_{blade}_z"], result["Airframe_z"] + .0705, atol=1e-10)
        for axis in ("x", "y"):
            position = result[f"Prop_{arm}_{blade}_" + axis]
            assert_allclose(position, position[0], atol=1e-10)
        assert_allclose(result[rotor + "D"], .147)
        scale = 1.225 * (w / (2*np.pi))**2 * .147**4
        assert_allclose(result[rotor + "T"], sign * .1 * scale)
        assert_allclose(result[rotor + "Q"], .01 * scale * .147)
        assert_allclose(result[rotor + "tau"], -result[motor + "tau"], atol=1e-10)
    assert .12 < result["Airframe_z"][-1] < .15
    acceleration = np.diff(result["Airframe_vz"][steady]) / np.diff(time[steady])
    thrust = 4 * .1 * 1.225 * (9500/60)**2 * .147**4
    assert_allclose(acceleration, thrust / .5 - 9.80665, atol=.01)
    playback = viewer.get("/api/mechanism").json
    assert playback["time"][-1] == .5
    assert playback["bodies"] == scene["bodies"]

    # With the sources disconnected from the controller and no initial
    # contact, the same aircraft must fall freely instead of climbing.
    del data["controller_code"]
    for drive in data["blocks"]:
        if drive["type"] == "Subsystem":
            for block in drive["diagram"]["blocks"]:
                block.pop("controller", None)
    data["blocks"][0]["initial"]["z"] = .1
    data["settings"]["end_time"] = .02
    store.save("aircraft", data, saved["revision"])
    free = runner.run(folder).variables
    assert_allclose(free["GroundContact_fn"], 0.)
    assert_allclose(free["Airframe_vz"][-1], -.02 * 9.80665)
