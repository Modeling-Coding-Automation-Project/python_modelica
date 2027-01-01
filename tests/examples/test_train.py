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
        assert parts[station]["pins"]["frame_a"] == parts[station + "Base"]["pins"]["frame_b"]
    assert parts["Drive.Line"]["parameters"]["V"] == 1500
    motor, gear = parts["Drive.Motor"], parts["Drive.Gear"]
    assert motor["type"] == "InductionMotor"
    for phase, pin in zip("UVW", "abc"):
        assert motor["pins"][pin] == parts["Drive.Phase" + phase]["pins"]["p"]
    assert motor["pins"]["R"] == gear["pins"]["B"]
    assert gear["parameters"]["ratio"] == 97 / 16
    blocks = {b["name"]: b for b in physical_blocks(diagram)}
    assert not blocks["Rails"]["visible"]
    assert parts["Rails"]["parameters"]["contactShape"] == 2
    assert {k for k, p in parts.items() if p["type"] in ("WorldForce", "WorldTorque")} == {"Resistance"}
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
                    if suffix:
                        assert contact["parameters"]["mu"] == 0
                        assert body["parameters"]["lengthX"] > parts[wheel + "Tread"]["parameters"]["lengthX"]
                    else:
                        assert contact["parameters"]["mu"] > 0


def test_train_station_to_station(tmp_path):
    diagram = _load_example("train")
    if not shutil.which("cmake"):
        diagram["settings"]["simulation_mode"] = "numba"
    ProjectStore(tmp_path).create("", "train", diagram)
    folder = tmp_path / "train"
    # Sample only the channels under test to avoid several GB per worker.
    loads = [f"{car}.Set{i}.{side}_fn" for car in ("Powered", "Coasting")
             for i in range(1, 5) for side in ("Left", "Right")]
    flanges = [f"Powered.Set1.{side}{face}_fn" for side in ("Left", "Right") for face in ("Inner", "Outer")]
    positions = [f"{car}_{axis}" for car in ("Trailer", "MotorCar") for axis in "xyz"]
    axles = [f"{car}.Axle{i}_w" for car in ("Powered", "Coasting") for i in range(1, 5)]
    drive = ["Drive.Motor_Te", "Drive.Motor_w", "Drive.Line_i", "Drive.Inverter_v", "Drive.Feeder_i"]
    result = runner._sample(runner._load_simulator(folder), loads + flanges + positions + axles + drive)
    t, y = result.time, result.variables
    assert_allclose(t[-1], 372)
    assert all(np.isfinite(v).all() for v in y.values())

    # Independently check both vehicle centres against the mesh in world coordinates.
    with (folder / "Train_3D_model/Exports/Rails.obj").open(encoding="ascii") as obj:
        vertices = np.array([row.split()[1:4] for row in obj if row.startswith("v ")], dtype=float)
    sections = vertices.reshape(-1, 8, 3)
    assert_allclose(np.linalg.norm(sections[:, 0] - sections[:, 1], axis=1), .065, atol=2e-6)
    track = sections[:, :4].mean(axis=1)[:, (0, 2, 1)] * (1, -1, 1)
    distance = np.r_[0., np.cumsum(np.linalg.norm(np.diff(track, axis=0), axis=1))]
    assert 7629 < distance[-1] < 7630
    tree = cKDTree(track)
    for car, offset in (("Trailer", 10), ("MotorCar", -10)):
        pos = np.column_stack([y[f"{car}_{axis}"][::10] for axis in "xyz"])
        assert tree.query(pos)[0].max() < .6
        for p, s in ((pos[0], 31 + offset), (pos[-1], distance[-1] - 31 + offset)):
            assert_allclose(p, [np.interp(s, distance, col) for col in track.T], atol=.1)
    speed = y["controller_log:Trip.speed"]
    assert_allclose(speed[0], 0)
    assert_allclose(speed[(t > 60) & (t < 275)], 90, atol=.5)
    # The motor counters the uphill grade. Regularized friction requires
    # a small amount of wheel slip as the train approaches the stop.
    arrival = t >= t[-1] - 1
    assert_allclose(speed[arrival], 0, atol=.03)
    assert_allclose(y["controller_log:Trip.remaining"][-1], 0, atol=.01)
    assert y["Drive.Motor_Te"][-1] > 0
    for axle in axles:
        assert_allclose(y[axle][arrival], 0, atol=.02)
    assert_allclose(np.mean(sum(y[k] for k in loads)), 62900 * 9.80665, rtol=.01)
    assert all(y[k].min() > 0 for k in loads)
    assert all(y[k][0] == 0 and y[k].max() > 100 for k in flanges)
    assert_allclose(y["Powered.Axle1_w"][t == 200] * .43, 25, atol=1)

    # The motor changes torque sign at positive speed and the current actually
    # flows back into the DC line. Check the averaged converter's power balance.
    shaft = y["Drive.Motor_Te"] * y["Drive.Motor_w"]
    line = -1500 * y["Drive.Line_i"]
    assert np.any((t < 50) & (shaft > 500000) & (line > 500000))
    regen = (t > 280) & (shaft < -100000) & (line < -100000)
    assert np.trapezoid(regen.astype(float), t) > 40
    assert_allclose(y["Drive.Inverter_v"] * y["Drive.Feeder_i"],
                    1000 * y["controller_log:Power_kW"], atol=1e-5)
