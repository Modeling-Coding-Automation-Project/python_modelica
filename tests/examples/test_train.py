"""Traction, rail contact and regenerative braking on the station-to-station run."""

import shutil

import numpy as np
from numpy.testing import assert_allclose
from scipy.spatial import cKDTree

from src.python_modelica import ProjectStore
from src.python_modelica.app import _load_example
from src.python_modelica.blocks.electrical import physical_blocks
from src.python_modelica.blocks.physical import physical_parts
from src.python_modelica.simulations import runner


def test_train_powertrain_and_contacts():
    diagram = _load_example("train")
    parts = {p["name"]: p for p in physical_parts(diagram)[0]}
    for station in ("Departure", "Arrival"):
        assert parts[station]["type"] == "Body"
        assert parts[station]["parameters"]["shape"] == 0
        assert parts[station]["pins"]["frame_a"] == parts[station +
                                                          "Base"]["pins"]["frame_b"]
    blocks = {b["name"]: b for b in physical_blocks(diagram)}
    drive = {k: b for k, b in blocks.items() if k.startswith("Drive.")}
    assert {k: b["controller"]["read"] for k, b in drive.items() if b.get("controller", {}).get("read")} == {
        "Drive.Motor": ["w", "iAlpha", "iBeta"]}
    assert not {"ConstantVoltage", "ConstantCurrent",
                "Resistor"} & {b["type"] for b in drive.values()}
    assert drive["Drive.Phases"]["type"] == "PhaseSplitter"
    assert drive["Drive.Neutral"]["type"] == "GroundedNeutral"
    motor, gear = parts["Drive.Motor"], parts["Drive.Gear"]
    assert motor["type"] == "InductionMotor"
    for phase, pin in zip("UVW", "abc"):
        source = parts["Drive.Phase" + phase]
        assert source["type"] == "SineVoltage"
        assert source["pins"]["n"] == parts["Drive.Ground"]["pins"]["p"]
        assert motor["pins"][pin] == source["pins"]["p"]
    assert motor["pins"]["C"] == parts["Drive.Case"]["pins"]["p"]
    assert motor["pins"]["R"] == gear["pins"]["B"]
    assert gear["parameters"]["ratio"] == 97 / 16
    assert not blocks["Rails"]["visible"]
    assert parts["Rails"]["parameters"]["contactShape"] == 2
    assert {k for k, p in parts.items() if p["type"] in (
        "WorldForce", "WorldTorque")} == {"Resistance"}
    for i in range(1, 5):
        assert parts[f"Powered.Axle{i}"]["pins"]["p"] == gear["pins"]["F"]
        assert parts[f"Coasting.Axle{i}"]["type"] == "Revolute"
        for car in ("Powered", "Coasting"):
            for side in ("Left", "Right"):
                wheel = f"{car}.Set{i}.{side}"
                for suffix, disk in (("", "Tread"), ("Inner", "InnerDisk"), ("Outer", "OuterDisk")):
                    body, contact = parts[wheel + disk], parts[wheel + suffix]
                    assert not blocks[wheel + disk]["visible"]
                    assert body["parameters"]["shape"] == 1
                    assert contact["type"] == "ContactForce"
                    assert contact["pins"]["frame_a"] == body["pins"]["frame_a"]
                    assert contact["pins"]["frame_b"] == parts["Rails"]["pins"]["frame_a"]
                    params = contact["parameters"]
                    if suffix:
                        assert params["mu"] == 0
                        assert params.get("v_static", 0.) == 0
                        assert body["parameters"]["lengthX"] > parts[wheel +
                                                                     "Tread"]["parameters"]["lengthX"]
                    else:
                        assert params["mu_static"] > params["mu"] > 0
                        assert params["v_static"] > 0


def test_train_station_to_station(tmp_path):
    diagram = _load_example("train")
    if not shutil.which("cmake"):
        diagram["settings"]["simulation_mode"] = "numba"
    ProjectStore(tmp_path).create("", "train", diagram)
    folder = tmp_path / "train"
    # Sample only the channels under test to avoid several GB per worker.
    loads = [f"{car}.Set{i}.{side}_fn" for car in ("Powered", "Coasting")
             for i in range(1, 5) for side in ("Left", "Right")]
    friction = [f"{car}.Set1.Left_ft" for car in ("Powered", "Coasting")]
    flanges = [f"Powered.Set1.{side}{face}_fn" for side in (
        "Left", "Right") for face in ("Inner", "Outer")]
    positions = [f"{car}_{axis}" for car in (
        "Trailer", "MotorCar") for axis in "xyz"]
    axles = [f"{car}.Axle{i}_w" for car in (
        "Powered", "Coasting") for i in range(1, 5)]
    drive = ["Drive.Motor_Te", "Drive.Motor_w"]
    drive += [
        f"Drive.Phase{phase}_{key}" for phase in "UVW" for key in ("v", "i")]
    result = runner._sample(runner._load_simulator(
        folder), loads + friction + flanges + positions + axles + drive)
    t, y = result.time, result.variables
    assert_allclose(t[-1], 336)
    assert all(np.isfinite(v).all() for v in y.values())

    # Independently check both vehicle centres against the mesh in world coordinates.
    with (folder / "Train_3D_model/Exports/Rails.obj").open(encoding="ascii") as obj:
        vertices = np.array([row.split()[1:4]
                            for row in obj if row.startswith("v ")], dtype=float)
    sections = vertices.reshape(-1, 8, 3)
    assert_allclose(np.linalg.norm(
        sections[:, 0] - sections[:, 1], axis=1), .065, atol=2e-6)
    track = sections[:, :4].mean(axis=1)[:, (0, 2, 1)] * (1, -1, 1)
    distance = np.r_[0., np.cumsum(
        np.linalg.norm(np.diff(track, axis=0), axis=1))]
    assert 7629 < distance[-1] < 7630
    tree = cKDTree(track)
    for car, offset in (("Trailer", 10), ("MotorCar", -10)):
        pos = np.column_stack([y[f"{car}_{axis}"][::10] for axis in "xyz"])
        assert tree.query(pos)[0].max() < .6
        for p, s in ((pos[0], 31 + offset), (pos[-1], distance[-1] - 31 + offset)):
            assert_allclose(p, [np.interp(s, distance, col)
                            for col in track.T], atol=.1)
    speed = y["controller_log:Trip.speed"]
    target = y["controller_log:Trip.target"]
    motor_target = y["controller_log:MotorTarget"]
    assert_allclose(speed[0], 0)
    # Both powered and trailing wheels can transmit tangential forces at rest.
    assert all(y[axle][0] == 0 for axle in axles)
    for key in friction:
        assert y[key][0] > 0
    assert_allclose(target.max(), 110)
    cruise = (t > 100) & (t < 215)
    assert_allclose(target[cruise], 110)
    # The steepest climb can temporarily demand more than the rated 560 kW.
    # Check tracking before the climb and recovery afterwards.
    tracking = cruise & ((t < 175) | (t > 205))
    assert_allclose(speed[tracking], target[tracking], atol=.5)
    assert_allclose(y["Drive.Motor_w"][tracking],
                    motor_target[tracking], atol=5)
    assert speed.max() <= 110.2
    assert speed[cruise].min() > 109
    # The motor counters the uphill grade as the train approaches the stop.
    arrival = t >= t[-1] - 1
    assert_allclose(speed[arrival], 0, atol=.03)
    assert_allclose(y["controller_log:Trip.remaining"][-1], 0, atol=.01)
    assert y["Drive.Motor_Te"][-1] > 0
    for axle in axles:
        assert_allclose(y[axle][arrival], 0, atol=.02)
    assert_allclose(np.mean(sum(y[k]
                    for k in loads)), 62900 * 9.80665, rtol=.01)
    assert all(y[k].min() > 0 for k in loads)
    assert all(y[k][0] == 0 and y[k].max() > 100 for k in flanges)
    assert_allclose(y["Powered.Axle1_w"][t == 200] * .43, 110 / 3.6, atol=1)

    # Source currents are positive into the sources. Verify the power returned
    # during braking independently of the controller's alpha/beta calculation.
    shaft = y["Drive.Motor_Te"] * y["Drive.Motor_w"]
    ac = -sum(y[f"Drive.Phase{p}_v"] * y[f"Drive.Phase{p}_i"] for p in "UVW")
    assert np.any((t < 50) & (shaft > 500000) & (ac > 500000))
    regen = (target < 110) & (shaft < -100000) & (ac < -100000)
    assert np.trapezoid(regen.astype(float), t) > 40
    assert_allclose(ac, 1000 * y["controller_log:Power_kW"], atol=1e-4)
