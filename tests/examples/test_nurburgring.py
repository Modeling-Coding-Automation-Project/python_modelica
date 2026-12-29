"""Road contact, trajectory and energy flow over the entire Nordschleife."""

import shutil

import numpy as np
from numpy.testing import assert_allclose
from scipy.spatial import cKDTree

from src.python_modelica import ProjectStore
from src.python_modelica.app import _load_example
from src.python_modelica.blocks.physical import physical_parts


def test_nurburgring_vehicle():
    diagram = _load_example("nurburgring")
    assert diagram["settings"]["simulation_mode"] == "cpp"
    assert diagram["camera"]["followPosition"]["name"] == "Chassis"
    parts = {p["name"]: p for p in physical_parts(diagram)[0]}
    road = parts["Nordschleife"]
    assert road["type"] == "Body"
    assert road["pins"]["frame_a"] == parts["World"]["pins"]["frame_b"]
    assert sum(p["type"] == "Body" for p in parts.values()) == 6
    for name in ("FL", "FR", "RL", "RR"):
        tire = parts[name + ".Road"]
        assert tire["type"] == "MagicFormulaTire3D"
        assert tire["pins"]["frame_a"] == road["pins"]["frame_a"]
        assert tire["pins"]["frame_b"] == parts[name + ".Tire"]["pins"]["frame_a"]
        assert parts[name + ".Strut"]["type"] == "Prismatic"


def check_lap(folder):
    # Reconstruct the center from the two road edges. Project the actual
    # car positions, independently of the driver's progress and error logs.
    with (folder / "Nurburgring_3D_model/Exports/Nordschleife.obj").open(encoding="utf8") as obj:
        points = np.array([line.split()[1:4] for line in obj if line.startswith("v ")], dtype=float)
    track = points.reshape(-1, 4, 3)[:, (0, 3), :].mean(axis=1)
    xy = track[:, (0, 2)] * (1, -1)
    segments = np.roll(xy, -1, axis=0) - xy
    with np.load(folder / "result.npz") as signals:
        t = signals["time"]
        pos = np.column_stack((signals["Chassis_x"], signals["Chassis_y"]))
        # Station 428 is the exit of right turn ④, heading uphill toward ⑤.
        assert_allclose(pos[0], xy[428], rtol=0, atol=.01)
        assert_allclose(pos[-1], pos[0], rtol=0, atol=.25)
        progress = signals["controller_log:driver.distance"]
        assert_allclose(progress[[0, -1]], [0, np.linalg.norm(segments, axis=1).sum()], rtol=0, atol=.25)
        # The two adjacent segments share the nearest survey station.
        distance, station = cKDTree(xy).query(pos)
        assert np.max(distance) < 3
        assert len(np.unique(station)) == len(track)
        assert 20700 < np.linalg.norm(np.diff(pos, axis=0), axis=1).sum() < 20900
        assert np.ptp(signals["Chassis_z"]) > 295
        for j in (station, station - 1):
            delta, axis = pos - xy[j], segments[j]
            fraction = np.sum(delta * axis, axis=1) / np.sum(axis * axis, axis=1)
            residual = delta - fraction.clip(0, 1)[:, None] * axis
            distance = np.minimum(distance, np.linalg.norm(residual, axis=1))
        assert distance.max() < 1.25
        for wheel in ("FL", "FR", "RL", "RR"):
            assert signals[wheel + ".Road_fz"].min() > 0
            assert np.ptp(signals[wheel + ".Strut_s"]) > .03

        speed = np.hypot(signals["Chassis_vx"], signals["Chassis_vy"])
        target = signals["controller_log:driver.target"]
        assert_allclose(speed[[0, -1]], 0, atol=.1)
        assert 30 < speed.max() < 33
        assert np.percentile(abs(speed - target), 99) < .5
        assert abs(signals["controller_log:driver.lateralAcceleration"]).max() < 6
        turn = signals["FL.Steer_phi"]
        assert turn.min() < -.08 and turn.max() > .08
        assert speed[abs(turn) > .08].mean() < 15

        # Verify regeneration at the battery, not only the brake demand.
        motor = signals["ElectricDrive.Motor_i"]
        pack = signals["ElectricDrive.Pack_i"]
        assert np.any((signals["Engine_P"] > 10000) & (motor > 10) & (pack < 0))
        regen = (signals["controller_log:hybrid.regenerative"] > 0) & (motor < -10) & (pack > 0)
        assert np.trapezoid(regen.astype(float), t) > 60
        assert np.any(regen & (signals["Pressure_pressure"] > 1e5))


def test_nurburgring_lap(tmp_path):
    diagram = _load_example("nurburgring")
    if not shutil.which("cmake"):
        diagram["settings"]["simulation_mode"] = "numba"
    store = ProjectStore(tmp_path)
    project = store.create("", "lap", diagram)
    store.run(project["path"], project["revision"])
    check_lap(tmp_path / "lap")
