"""Multirate flight control, propeller mechanics and ground contact."""

from runpy import run_path

import numpy as np
from numpy.testing import assert_allclose
from scipy.spatial.transform import Rotation

from src.python_modelica.app import _load_example, create_mechanism_app
from src.python_modelica.projects import ProjectStore
from src.python_modelica.simulations import runner
from src.python_modelica.simulations.controller import controller_spec
from tests import ROOT


def test_moving_one_mount_only_moves_its_hub_and_blade(tmp_path):
    data = _load_example("multicopter")
    blocks = {b["name"]: b for b in data["blocks"]}
    assert blocks["Drive_FL"]["library"] == blocks["Drive_RR"]["library"]
    blocks["Mount_FL"]["parameters"]["offset_z"] += .02
    store = ProjectStore(tmp_path)
    store.create("", "aircraft", data)
    scene = create_mechanism_app(
        store, build=False).test_client().get("/api/mechanism").json
    points = {b["name"]: b["position"]
              for b in scene["bodies"] + scene["joints"]}
    assert_allclose(points["Drive_FL.Rotor"], [.0813173, .0813173, .0905])
    assert_allclose(points["Prop_FL_CW"], points["Drive_FL.Rotor"])
    assert_allclose(points["Drive_RR.Rotor"], [-.0813173, -.0813173, .0705])
    assert_allclose(points["Prop_RR_CW"], points["Drive_RR.Rotor"])


def test_multicopter_position_and_attitude_commands(tmp_path):
    data = _load_example("multicopter")
    settings = data["settings"]
    assert settings["time_step"] == settings["controller_time_step"] == .0002
    assert settings["domain_time_steps"] == {"multibody": .002}
    assert settings["simulation_mode"] == "cpp"
    assert settings["end_time"] == 27
    assert controller_spec(data).reads[:10] == tuple(
        "Airframe_" + field for field in ("x", "y", "z", "vx", "vy", "vz", "q", "wx", "wy", "wz"))
    ProjectStore(tmp_path).create("", "flight", data)
    controller = run_path(
        str(tmp_path / "flight/controller.py"))["Controller"]()

    # Exercise every controller call. Use an ideal speed servo and the rigid
    # body equations at 100 Hz here. The BLDCs and feet are tested below.
    dt = .01
    position, velocity, omega = np.zeros((3, 3))
    rotation = Rotation.identity()
    speed = np.zeros(4)
    poses = []
    for tick in range(2631):
        q = np.roll(rotation.as_quat(), 1)
        feedback = (*position, *velocity, q, *
                    rotation.apply(omega), *([0., 0.] * 4))
        poses.append([*position, *velocity, *rotation.as_euler("xyz")])
        controller.step(tick * dt, *feedback)
        previous, speed = speed, controller.target_w.copy()
        for inner in range(1, 50):
            controller.step(tick * dt + inner * .0002, *feedback)
        assert_allclose(controller.target_w, speed, atol=0, rtol=0)
        force = .1 * 1.225 * (speed / (2 * np.pi))**2 * .147**4
        velocity += dt * \
            (rotation.apply([0, 0, force.sum()]) / .5 - [0, 0, 9.80665])
        position += dt * velocity
        # FL, FR, RL, RR. Yaw includes the reaction to accelerating the blades.
        torque = [.0813173 * (force @ [1, -1, 1, -1]), .0813173 * (force @ [-1, -1, 1, 1]),
                  (.0147 * force + 9.7e-6 * (speed - previous) / dt) @ [1, -1, -1, 1]]
        omega += dt * np.array(torque) / [.0014673, .0014673, .0026033]
        rotation *= Rotation.from_rotvec(dt * omega)

    poses = np.array(poses)
    yaw = np.degrees(np.unwrap(poses[:, 8]))
    # At each departure the previous move should have settled. Unwrapping
    # distinguishes four right turns from a reversal at the ±180° boundary.
    for tick, x, y, heading in [
        (260, 0, 0, 0), (470, 1, 0, 0), (630, 1, 0, -90), (840, 1, -1, -90),
        (1000, 1, -1, -180), (1260, -1, -1, -180), (1420, -1, -1, -270),
        (1680, -1, 1, -270), (1840, -1, 1, -360), (2050, 0, 1, -360),
        (2210, 0, 1, -270), (2430, 0, 0, -270),
    ]:
        assert_allclose(poses[tick, :3], [x, y, 1], atol=.01)
        assert_allclose(poses[tick, 3:6], 0., atol=.03)
        assert_allclose(yaw[tick], heading, atol=1)
    assert_allclose(poses[260:2431, 2], 1, atol=.01)
    assert_allclose(yaw[2210:], -270, atol=1)
    assert_allclose(poses[-1, :3], 0, atol=.005)
    assert_allclose(speed, 0.)


def test_multicopter_takes_off_with_four_counter_rotating_drives(tmp_path):
    examples = ROOT / "src/python_modelica/examples"
    data = _load_example("multicopter")
    # Run the electrical and multibody solvers through the start of ascent.
    # Keep the flight checks independent of the optional native toolchain.
    data["settings"].update(end_time=.5, simulation_mode="numba")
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
        assert_allclose(bodies[f"Prop_{arm}_{blade}"]
                        ["position"], rotor["position"])
    points = np.asarray(next(p["points"]
                        for p in scene["proxies"] if "points" in p))
    feet = points[points[:, 2] == 0]
    assert_allclose(abs(feet), [[.04973, .03908, 0]] * 4)

    simulation = runner.run(folder)
    result, time = simulation.variables, simulation.time
    # One spatial solve every ten base ticks. Shaft feedback is synchronized
    # here, while the BLDC still integrates its electrical angle every tick.
    sync = slice(None, None, 10)
    assert_allclose(np.diff(time[sync]), .002)
    assert_allclose(result["Airframe_z"][:-1],
                    np.repeat(result["Airframe_z"][sync][:-1], 10))
    airborne = time[sync] >= .12
    assert_allclose(result["GroundContact_fn"][0], .5 * 9.80665)
    assert_allclose(result["GroundContact_gap"]
                    [0], -.5 * 9.80665 / (4 * 25_000))
    assert_allclose(result["GroundContact_fn"][time >= .12], 0)
    for key in ("x", "y", "vx", "vy", "wx", "wy", "wz", "qx", "qy", "qz"):
        assert_allclose(result["Airframe_" + key], 0., atol=1e-10)
    for arm, sign in (("FL", -1), ("FR", 1), ("RL", 1), ("RR", -1)):
        drive = f"Drive_{arm}."
        rotor, motor = drive + "Rotor_", drive + "BLDC_"
        w = result[motor + "w"]
        assert w[0] == 0 and result[drive + "AC_V"].max() > 0
        assert w[-1] > 1000
        assert_allclose(result[rotor + "w"], w)
        blade = "CW" if sign < 0 else "CCW"
        assert_allclose(
            result[f"Prop_{arm}_{blade}_wz"][sync], sign * w[sync], atol=1e-10)
        assert np.all(np.diff(result[motor + "phi"][time >= .12]) > 0)
        # The blade frame follows the hub throughout rotation and ascent.
        assert_allclose(result[f"Prop_{arm}_{blade}_z"],
                        result["Airframe_z"] + .0705, atol=1e-10)
        for axis in ("x", "y"):
            position = result[f"Prop_{arm}_{blade}_" + axis]
            assert_allclose(position, position[0], atol=1e-10)
        assert_allclose(result[rotor + "D"], .147)
        scale = 1.225 * (w[sync] / (2 * np.pi))**2 * .147**4
        assert_allclose(result[rotor + "T"][sync], sign * .1 * scale)
        assert_allclose(result[rotor + "Q"][sync], .01 * scale * .147)
        assert_allclose(result[rotor + "tau"], -
                        result[motor + "tau"], atol=1e-10)
    assert .02 < result["Airframe_z"][-1] < .03
    acceleration = np.diff(
        result["Airframe_vz"][sync][airborne]) / np.diff(time[sync][airborne])
    thrust = sum(abs(result[f"Drive_{arm}.Rotor_T"][sync][airborne]) for arm in (
        "FL", "FR", "RL", "RR"))
    mean_force = (thrust[:-1] + thrust[1:]) / 2
    assert_allclose(acceleration, mean_force / .5 - 9.80665, atol=.001)
    playback = viewer.get("/api/mechanism").json
    assert playback["time"][-1] == .5
    assert playback["bodies"] == scene["bodies"]

    # With the sources disconnected from the controller and no initial
    # contact, the same aircraft must fall freely instead of climbing.
    del data["controller_code"]
    for drive in data["blocks"]:
        drive.pop("controller", None)
        if drive["type"] == "Subsystem":
            for block in drive["diagram"]["blocks"]:
                block.pop("controller", None)
    data["blocks"][0]["initial"]["z"] = .1
    data["settings"]["end_time"] = .02
    store.save("aircraft", data, saved["revision"])
    free = runner.run(folder).variables
    assert_allclose(free["GroundContact_fn"], 0.)
    assert_allclose(free["Airframe_vz"][-1], -.02 * 9.80665)
