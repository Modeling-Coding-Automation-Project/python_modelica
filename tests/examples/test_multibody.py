"""The editor, generated simulator and initial scene use the same assembly."""

import json

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica.app import create_mechanism_app
from src.python_modelica.simulations import runner
from src.python_modelica.simulations.settings import SimulationSettings
from tests import ROOT
from tests.support.circuits import circuit
from tests.support.models import load_model, solve


def test_box_drop_reaches_the_floor_and_rebounds(tmp_path):
    diagram = json.loads(
        (ROOT / "src/python_modelica/examples/box_drop.json").read_bytes())
    load_model(tmp_path, diagram)
    result = runner.run(tmp_path / "project")
    y = result.variables
    assert_allclose(y["Body1_z"], 0)
    assert_allclose(y["Body2_z"][0], 3)
    gap, force = y["ContactForce1_gap"], y["ContactForce1_fn"]
    impact = np.sqrt(2 * gap[0] / 9.80665)
    first = np.flatnonzero(force > 0)[0]
    assert result.time[first - 1] <= impact <= result.time[first]
    assert gap[first:].max() > .1
    assert np.ptp(y["Body2_x"]) > .1
    assert np.ptp(y["Body2_y"]) > .1


def test_double_pendulum_loses_energy_to_both_joint_dampers(tmp_path):
    diagram = json.loads(
        (ROOT / "src/python_modelica/examples/double_pendulum.json").read_bytes())
    load_model(tmp_path, diagram)
    result = runner.run(tmp_path / "project")
    y = result.variables
    a, b = y["Revolute1_phi"], y["Revolute2_phi"]
    u, v = y["Revolute1_w"], y["Revolute2_w"]
    assert_allclose(np.rad2deg([a[0], b[0]]), [-60, 90])
    for angle in (a, b):
        assert np.count_nonzero(np.diff(np.signbit(angle))) >= 6
        assert np.max(
            np.abs(angle[result.time >= result.time[-1] - 2])) < np.deg2rad(1)

    # Both uniform links have their pivots at the ends. The lower link rotates
    # at u+v in world space, while its damper sees only relative speed v.
    m, length, inertia = .5, .6, .01515
    pivot_inertia = inertia + m * (length / 2)**2
    kinetic = .5 * (pivot_inertia * (u**2 + (u + v)**2)
                    + m * length**2 * (u**2 + u * (u + v) * np.cos(b)))
    potential = m * 9.80665 * length / 2 * \
        (3 * (1 - np.cos(a)) + 1 - np.cos(a + b))
    energy = kinetic + potential
    assert np.all(np.diff(energy) <= 1e-9)
    power = .3 * u**2 + .04 * v**2
    loss = np.sum((power[1:] + power[:-1]) / 2 * np.diff(result.time))
    assert_allclose(energy[0] - energy[-1], loss, rtol=1e-5)


def test_rotary_inverted_pendulum_drives_the_arm_to_balance_the_link(tmp_path):
    diagram = json.loads(
        (ROOT / "src/python_modelica/examples/rotary_inverted_pendulum.json").read_bytes())
    # The initial correction crosses upright without the bumper hitting the stopper.
    diagram["settings"].update(end_time=0.1, simulation_mode="numba")
    load_model(tmp_path, diagram)
    result = runner.run(tmp_path / "project")
    y = result.variables
    assert_allclose(result.time, np.linspace(0, .1, 41))
    voltage = y["DCMotorModel.Drive_V"]
    assert_allclose(voltage[result.time < .005], -12)
    assert np.max(np.abs(voltage)) <= 12
    assert np.max(voltage) > 0
    assert_allclose(y["DCMotorModel.Motor_phi"], y["PendulumModel.Arm_phi"])
    assert_allclose(np.rad2deg(
        y["PendulumModel.Pivot_phi"][[0, -1]]), [10, -1.906], atol=.01)
    assert np.all(y["PendulumModel.ContactForce1_gap"] > 0)
    assert_allclose(y["PendulumModel.ContactForce1_fn"], 0)


def test_fixed_body_keeps_initial_pose_under_gravity_force_and_torque(tmp_path):
    diagram = circuit("Fixed1", "Body1", "WorldForce1", "WorldTorque1", wires=[
        ("Fixed1.frame_b", "Body1.frame_a"), ("WorldForce1.frame_b", "Body1.frame_a"),
        ("WorldTorque1.frame_b", "Body1.frame_a"),
    ])
    diagram["settings"].update(time_step=0.01, end_time=0.1)
    fixed, body, force, torque = diagram["blocks"]
    assert fixed["parameters"] == {}
    body["initial"] = dict(x=8, y=-2, z=4, qw=3, qy=4, vx=7, wz=3)
    force["parameters"]["fy"] = 100
    torque["parameters"]["tx"] = -20
    # Record the fixed body's position seen by the controller as the applied load.
    body["controller"] = {"read": ["x", "y", "z"]}
    force["controller"] = {"write": ["fx", "fy", "fz"]}
    diagram["controller_code"] = (
        "WorldForce1_fx, WorldForce1_fy, WorldForce1_fz = Body1_x, Body1_y, Body1_z"
    )
    model = load_model(tmp_path, diagram)
    client = create_mechanism_app(tmp_path, build=False).test_client()
    preview, = client.get("/api/mechanism").json["bodies"]
    pose = [8, -2, 4, .6, 0, .8, 0]
    assert_allclose(preview["position"] + preview["quaternion"], pose)
    direct = solve(model, SimulationSettings(**diagram["settings"]))
    generated = runner.run(tmp_path / "project")
    for result in (direct, generated):
        keys = ("x", "y", "z", "qw", "qx", "qy", "qz",
                "vx", "vy", "vz", "wx", "wy", "wz")
        for key, value in zip(keys, pose + [0] * 6, strict=True):
            assert_allclose(result.variables["Body1_" + key], value)
    for axis, value in zip("xyz", pose[:3], strict=True):
        assert_allclose(generated.variables["WorldForce1_f" + axis], value)
    track, = client.get("/api/mechanism").json["frames"]
    assert_allclose(track, pose * len(generated.time))


def test_ball_falls_onto_fixed_plane_and_settles(tmp_path):
    diagram = json.loads((ROOT / "documents/guides/contact.json").read_bytes())
    load_model(tmp_path, diagram)
    result = runner.run(tmp_path / "project")
    y = result.variables
    gap, force = y["Contact_gap"], y["Contact_fn"]
    # The local frame sits at the bottom of the sphere's bounding box.
    assert_allclose(gap, y["Ball_z"], atol=1e-12)
    assert_allclose(gap[0], .1)
    first = np.flatnonzero(force > 0)[0]
    impact = np.sqrt(2 * gap[0] / 9.80665)
    assert result.time[first - 1] <= impact <= result.time[first]
    assert_allclose(gap[first:].max(), .0255, atol=.0001)
    assert_allclose(gap[-1], -9.80665 / 10000, atol=1e-6)
    assert_allclose(force[-1], 9.80665, atol=.01)


def test_sliding_pendulum(tmp_path):
    diagram = json.loads(
        (ROOT / "documents/guides/multibody.json").read_bytes())
    model = load_model(tmp_path, diagram)
    client = create_mechanism_app(tmp_path, build=False).test_client()
    preview = client.get("/api/mechanism").json
    assert [b["shape"] for b in preview["bodies"]] == ["box", "cylinder"]
    direct = solve(model, SimulationSettings(**diagram["settings"]))
    result = runner.run(tmp_path / "project")
    assert result.variables.keys() == direct.variables.keys()
    for key, values in direct.variables.items():
        assert_allclose(result.variables[key], values, atol=1e-11)
    series = result.variables
    for body in preview["bodies"]:
        keys = ["x", "y", "z", "qw", "qx", "qy", "qz"]
        expected = [series[body["name"] + "_" + k][0] for k in keys]
        assert_allclose(body["position"] + body["quaternion"], expected)
    assert_allclose(series["Body2_x"], series["Body1_x"] + 0.6)
    assert_allclose(series["Body2_qy"], np.sin(series["Revolute1_phi"] / 2))
    assert np.ptp(series["Revolute1_phi"]) > 1
    # Gravity and bearing reactions have no X component along the ideal slider.
    angle = series["Revolute1_phi"]
    cm = (4 * (series["Body1_x"] + 0.6) + series["Body2_x"]
          + 0.11 * np.cos(angle) + 0.7 * np.sin(angle)) / 5
    assert_allclose(cm - cm[0], 0.5 * (1.1 / 5) * result.time**2, atol=1e-8)


def test_nested_frame_controller_and_circuit_share_the_time_grid(tmp_path):
    diagram = circuit("V1", "R1", "GND1", "WorldForce1", wires=[
        ("V1.p", "R1.p"), ("V1.n", "GND1.p"), ("R1.n", "GND1.p"),
        ("WorldForce1.frame_b", "stage.port"),
    ])
    diagram["settings"].update(gravity=0, end_time=0.25, time_step=0.01)
    diagram["blocks"][1]["controller"] = {"read": ["v"]}
    diagram["blocks"][3]["controller"] = {"write": ["fx"]}
    child = circuit("Body1", wires=[("Body1.frame_a", "port.p")])
    del child["settings"]
    child["connections"][0]["id"] = "inner"
    child["blocks"][0]["parameters"].update(r_CM_x=0, r_CM_y=0, r_CM_z=0)
    child["blocks"][0]["controller"] = {"read": ["vx"]}
    child["blocks"].append(dict(type="Port", id="port", name="Port1", x=0, y=0, rotation=0,
                                parameters={}, domain="multibody"))
    diagram["blocks"].append(dict(type="Subsystem", id="stage", name="Stage", x=0, y=0, rotation=0,
                                  parameters={}, diagram=child))
    diagram["controller_code"] = "WorldForce1_fx = R1_v - components.Stage.Body1.vx"
    load_model(tmp_path, diagram)
    result = runner.run(tmp_path / "project")
    x = result.variables
    assert_allclose(x["WorldForce1_fx"], 12 * 0.99 **
                    np.arange(len(result.time)))
    assert_allclose(x["Stage.Body1_vx"] + x["WorldForce1_fx"], x["R1_v"])
    assert_allclose(x["Stage.Body1_z"], 0)
    scene = create_mechanism_app(
        tmp_path, build=False).test_client().get("/api/mechanism").json
    assert scene["bodies"][0]["name"] == "Stage.Body1"
    assert_allclose(scene["frames"][0][::7], x["Stage.Body1_x"])
