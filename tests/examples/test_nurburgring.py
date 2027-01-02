"""Road contact, trajectory and energy flow over the entire Nordschleife."""

import shutil

import numpy as np
from numpy.testing import assert_allclose
from scipy.spatial import cKDTree

from src.python_modelica import ProjectStore
from src.python_modelica.app import _load_example
from src.python_modelica.blocks.physical import physical_parts
from tests import ROOT


def road_sections(folder):
    with (folder / "Nurburgring_3D_model/Exports/Nordschleife.obj").open(encoding="utf8") as obj:
        points = np.array([line.split()[1:4]
                          for line in obj if line.startswith("v ")], dtype=float)
    return points.reshape(-1, 7, 3)


def test_nurburgring_banking():
    sections = road_sections(ROOT / "src/python_modelica/examples")
    assert len(sections) == 4157
    left, right = sections[:, 0], sections[:, -1]
    across = right - left
    # The OBJ is Y-up. Check the edge order against the driving direction.
    center = (left + right) / 2
    tangent = np.roll(center, -1, axis=0) - np.roll(center, 1, axis=0)
    assert np.all(np.cross(tangent, across)[:, 1] < 0)
    bank = np.degrees(np.arctan2(
        across[:, 1], np.hypot(across[:, 0], across[:, 2])))
    assert_allclose(bank[[428, 1673, 2037, 2227, 2844, 3825]],
                    [-1, -4.5, -3, 4, 16, 9], atol=.001)
    # The center and both wheel paths must be on the same inclined cross-section.
    unit = across / np.linalg.norm(across, axis=1, keepdims=True)
    for i, offset in ((2, -.7875), (3, 0), (4, .7875)):
        assert_allclose(sections[:, i], center +
                        offset * unit, rtol=0, atol=2e-6)


def test_nurburgring_vehicle():
    diagram = _load_example("nurburgring")
    assert diagram["settings"]["simulation_mode"] == "cpp"
    assert diagram["settings"]["end_time"] == 780
    assert diagram["camera"]["followPosition"]["name"] == "Chassis"
    parts = {p["name"]: p for p in physical_parts(diagram)[0]}
    road = parts["Nordschleife"]
    assert road["type"] == "Body"
    assert road["pins"]["frame_a"] == parts["World"]["pins"]["frame_b"]
    assert sum(p["type"] == "Body" for p in parts.values()) == 6
    gearbox = parts["Gearbox"]
    assert gearbox["type"] == "VariableRatioTransmission"
    assert gearbox["pins"]["p"] == parts["Engine"]["pins"]["F"] == parts["ElectricDrive.Motor"]["pins"]["flange"]
    assert gearbox["pins"]["n"] == parts["Rear_def"]["pins"]["D"]
    assert gearbox["pins"]["p"] != gearbox["pins"]["n"]
    for name in ("FL", "FR", "RL", "RR"):
        tire = parts[name + ".Road"]
        assert tire["type"] == "BrushTire3D"
        assert tire["pins"]["frame_a"] == road["pins"]["frame_a"]
        assert tire["pins"]["frame_b"] == parts[name +
                                                ".Tire"]["pins"]["frame_a"]
        assert parts[name + ".Strut"]["type"] == "Prismatic"


def check_lap(folder):
    # Reconstruct the center from the two road edges. Project the actual
    # car positions, independently of the driver's progress and error logs.
    sections = road_sections(folder)
    track = sections[:, (0, -1), :].mean(axis=1)
    xy = track[:, (0, 2)] * (1, -1)
    segments = np.roll(xy, -1, axis=0) - xy
    with np.load(folder / "result.npz") as signals:
        t = signals["time"]
        pos = np.column_stack((signals["Chassis_x"], signals["Chassis_y"]))
        # Station 428 is the exit of right turn ④, heading uphill toward ⑤.
        assert_allclose(pos[0], xy[428], rtol=0, atol=.01)
        assert_allclose(pos[-1], pos[0], rtol=0, atol=.25)
        progress = signals["controller_log:driver.distance"]
        assert_allclose(
            progress[[0, -1]], [0, np.linalg.norm(segments, axis=1).sum()], rtol=0, atol=.25)
        # The two adjacent segments share the nearest survey station.
        distance, station = cKDTree(xy).query(pos)
        assert np.max(distance) < 3
        assert len(np.unique(station)) == len(track)
        # The right-hand wheels climb above the left in the Karussell,
        # and below them in the reverse bank at station 1673.
        bank = signals["controller_log:driver.bankDeg"]
        assert_allclose([bank[0], bank.min(), bank.max()],
                        [-1., -4.5, 16.], atol=.02)
        for axle in ("F", "R"):
            rise = signals[axle + "R.Tire_z"] - signals[axle + "L.Tire_z"]
            assert np.mean(rise[station == 2844]) > .35
            assert np.mean(rise[station == 1673]) < -.08
        assert 20700 < np.linalg.norm(
            np.diff(pos, axis=0), axis=1).sum() < 20900
        assert np.ptp(signals["Chassis_z"]) > 295
        for j in (station, station - 1):
            delta, axis = pos - xy[j], segments[j]
            fraction = np.sum(delta * axis, axis=1) / \
                np.sum(axis * axis, axis=1)
            residual = delta - fraction.clip(0, 1)[:, None] * axis
            distance = np.minimum(distance, np.linalg.norm(residual, axis=1))
        assert distance.max() < 1.25
        for wheel in ("FL", "FR", "RL", "RR"):
            # Keep all four brushes below full sliding (μ = 1), even during shifts.
            fx, fy, fz, slip = (signals[wheel + ".Road_" + key]
                                for key in ("fx", "fy", "fz", "slip"))
            assert fz.min() > 0
            assert np.max(np.hypot(fx, fy) / fz) < 1 - 1e-6
            assert slip.min() > -.15
            # Only the driven rear wheels use more positive slip under power.
            assert slip.max() < (.23 if wheel.startswith("R") else .15)
            assert np.ptp(signals[wheel + ".Strut_s"]) > .03

        vx, vy, vz = (signals["Chassis_v" + axis] for axis in "xyz")
        speed = np.hypot(vx, vy)
        target = signals["controller_log:driver.target"]
        assert_allclose(speed[[0, -1]], 0, atol=.1)
        assert_allclose(t[-1], 780)
        assert speed.max() > 60
        assert t[speed >= 100 / 3.6][0] < 7.3
        assert np.sqrt(np.mean((speed - target)**2)) < .35
        assert np.percentile(abs(speed - target), 99) < 1.5

        # Check every integration step, independently of the slower driver log.
        dt = np.diff(t)
        qw, qx, qy, qz = (signals["Chassis_q" + axis][1:] for axis in "wxyz")
        yaw = np.arctan2(2 * (qw * qz + qx * qy), 1 - 2 * (qy * qy + qz * qz))
        ax, ay = np.diff(vx) / dt, np.diff(vy) / dt
        longitudinal = ax * np.cos(yaw) + ay * np.sin(yaw)
        lateral = ay * np.cos(yaw) - ax * np.sin(yaw)
        g = 9.80665
        assert -.8 * g <= longitudinal.min() < -.7 * g
        assert .52 * g < longitudinal.max() <= .8 * g
        assert np.max(np.abs(np.diff(np.hypot(speed, vz)) / dt)) <= .8 * g
        assert .65 * g < np.max(np.abs(lateral)) <= .8 * g
        assert np.max(
            np.abs(signals["controller_log:driver.longitudinalAcceleration"])) <= .8 * g
        # At speed, compare horizontal course with chassis yaw independently
        # of the 3D body-frame sideslip logged by the driver.
        moving = speed[1:] > 5
        sideslip = np.arctan2(vy[1:] * np.cos(yaw) - vx[1:] * np.sin(yaw),
                              vx[1:] * np.cos(yaw) + vy[1:] * np.sin(yaw))
        assert np.max(np.abs(sideslip[moving])) < np.deg2rad(3.5)
        assert np.max(
            np.abs(sideslip[moving & (longitudinal > .4 * g)])) < np.deg2rad(1.5)
        # Allow for banking, grade and the 20 ms controller sample interval.
        logged = signals["controller_log:driver.sideslipDeg"][1:]
        assert_allclose(logged[moving], np.rad2deg(sideslip[moving]), atol=.3)
        turn = signals["FL.Steer_phi"]
        assert turn.min() < -.08 and turn.max() > .08
        assert speed[abs(turn) > .08].mean() < 15

        # All six ratios must engage on the physical shaft, with no skipped gears.
        gear = signals["controller_log:hybrid.gear"]
        ratio = signals["Gearbox_ratio"]
        assert_allclose(signals["Gearbox_wB"], signals["Engine_w"], atol=1e-7)
        assert_allclose(signals["Gearbox_wF"],
                        signals["Rear_def_wD"], atol=1e-7)
        assert gear[0] == gear[-1] == 1
        assert np.max(np.abs(np.diff(gear))) == 1
        assert np.max(np.abs(np.diff(ratio))) < .03
        for index, reduction in enumerate((2.45, 1.84, 1.43, 1.15, .94, .78), 1):
            engaged = (gear == index) & np.isclose(
                ratio, reduction) & (speed > 5)
            assert t[engaged].size > 100
            assert_allclose(signals["Gearbox_wB"][engaged], reduction * signals["Gearbox_wF"][engaged],
                            rtol=.03, atol=5)
        assert np.max(signals["controller_log:hybrid.driveForce"]) > 8000

        # Verify regeneration at the battery, not only the brake demand.
        motor = signals["ElectricDrive.Motor_i"]
        pack = signals["ElectricDrive.Pack_i"]
        assert signals["Engine_P"].max() > 140000
        # Reconstructing power from (ratedPower / current) * current can
        # round one float64 step above the 64 kW limit.
        peak_power = np.max(abs(signals["ElectricDrive.Chopper_v2"] * motor))
        assert 60000 < peak_power <= np.nextafter(64000., np.inf)
        assert np.any((signals["Engine_P"] > 10000)
                      & (motor > 10) & (pack < 0))
        regen = (signals["controller_log:hybrid.regenerative"]
                 > 0) & (motor < -10) & (pack > 0)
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
