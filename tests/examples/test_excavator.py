"""Check the excavator's hydraulic drives, closed linkages and digging cycle."""

from runpy import run_path

import numpy as np
from numpy.testing import assert_allclose
from scipy.spatial.transform import Rotation

from src.python_modelica.app import _load_example
from src.python_modelica.blocks.electrical import physical_blocks
from src.python_modelica.blocks.multibody import Quaternion
from src.python_modelica.projects import ProjectStore
from src.python_modelica.simulations import runner
from src.python_modelica.simulations.controller import controller_spec


def test_excavator_digs_lifts_travels_slews_and_dumps(tmp_path):
    diagram = _load_example("excavator")
    assert diagram["settings"]["simulation_mode"] == "cpp"
    blocks = list(physical_blocks(diagram))
    axes = [b for b in blocks if b["type"] == "RotationalMultibodyInterface"]
    slides = [b for b in blocks if b["type"]
              == "TranslationalMultibodyInterface"]
    assert len(axes) == 11
    assert {b["name"] for b in blocks if b["type"] == "FialaTire3D"} == {
        f"Chassis.Rollers_{side}.Tire{i}" for side in "LR" for i in range(1, 6)
    }
    assert [b["name"] for b in blocks if b["type"]
            == "ContactForce"] == ["Ground.Contact"]
    assert {b["name"] for b in slides} == {
        "Boom.Drive.Slide", "Stick.Drive.Slide", "Bucket.Drive.Slide"}
    assert all(b["parameters"]["delaySteps"] == b["parameters"]["timeConstant"] == 0
               for b in axes + slides)
    # Keep the physics checks runnable without a C++ toolchain.
    diagram["settings"]["simulation_mode"] = "numba"
    ProjectStore(tmp_path).create("", "dig", diagram)
    result = runner.run(tmp_path / "dig")
    t, y = result.time, result.variables
    assert_allclose(t, np.linspace(0, 41, 4101), atol=1e-12)
    assert all(np.isfinite(values).all() for values in y.values())

    def vector(body, prefix=""):
        return np.column_stack([y[f"{body}_{prefix}{axis}"] for axis in "xyz"])

    def rotation(body):
        return Rotation.from_quat(np.column_stack([y[f"{body}_q{axis}"] for axis in "xyzw"]))

    def heading(body):
        return rotation(body).as_euler("ZYX", degrees=True)[:, 0]

    # The imported cylinder parts have their origins at the two mounting pins.
    # Each pin separation must include both the closed length and the live stroke.
    for group, side, suffix, closed, limit in [
        ("Boom", "_L", "L", 2.19, 1.3), ("Boom", "_R", "R", 2.19, 1.3),
        ("Stick", "", "", 2.54, 1.5), ("Bucket", "", "", 1.86, 1.18),
    ]:
        part = f"{group}.{group}{side}"
        separation = np.linalg.norm(
            vector(part + "_Rod") - vector(part + "_Cylinder"), axis=1)
        stroke = y[f"{group}.Drive.Cylinder{suffix}_s"]
        assert_allclose(stroke, y[f"{group}.Drive.Slide_s"])
        assert_allclose(separation, closed + stroke, atol=1e-6)
        assert 0 < stroke.min() < stroke.max() < limit
        assert np.ptp(stroke) > .25
    assert_allclose(y["Boom.Drive.CylinderL_f"], y["Boom.Drive.CylinderR_f"])
    assert 25e6 < y["PowerUnit.Manifold_pA"].min(
    ) < y["PowerUnit.Manifold_pA"].max() < 36e6
    assert np.ptp(y["PowerUnit.Pump_qA"]) > .01

    # Check the common pin of the bucket and coupler from each side of the four-bar.
    def pin(body, offset):
        return vector(body) + rotation(body).apply(offset)

    assert_allclose(pin("Bucket.BucketLink", [.197178803, 0, -.687919617]),
                    pin("Bucket.Bucket", [.505585633, 0, .460716963]), atol=1e-6)

    reach, curl, lift, start, midpoint, stop, slew, release, dump = np.searchsorted(
        t, [4.5, 8.9, 11.4, 12, 16, 20, 21.4, 28.3, 31.9])
    phase = np.clip((t - 12) / 8, 0, 1)
    target_yaw = (np.pi / 2) * \
        (phase - np.sin(2 * np.pi * phase) / (2 * np.pi))
    to_chassis = rotation("Chassis.Carbody").inv()
    chassis_spin = vector("Chassis.Carbody", "w")
    pitch_rate = to_chassis.apply(chassis_spin)[:, 1]
    # The two banks share a design, but support the vehicle on ten separate contacts.
    mass = sum(b["parameters"]["m"] for b in blocks
               if b["type"] == "Body" and b["name"] != "Ground.Floor")
    weight = mass * diagram["settings"]["gravity"]
    loads = {}
    for side in "LR":
        bank = f"Chassis.Rollers_{side}"
        assert np.all(np.abs(y[bank + ".Drive_w0"]) <= 3.)
        loads[side] = sum(y[f"{bank}.Tire{i}_fz"] for i in range(1, 6))
        for i in range(1, 6):
            tire = f"{bank}.Tire{i}"
            assert np.all(y[tire + "_fz"] > 0)
            assert np.all(y[tire + "_gap"] > -.005)
            assert np.hypot(y[tire + "_fx"][midpoint],
                            y[tire + "_fy"][midpoint]) > 1000
            # The tire reports absolute wheel speed relative to the floor,
            # while the shaft speed is relative to the moving chassis.
            assert_allclose(
                y[tire + "_w"], y[bank + ".Drive_w0"] + pitch_rate, atol=1e-10)
            assert_allclose(y[f"{bank}.Axle{i}_w"], y[bank + ".Drive_w0"])
            spin = vector(f"{bank}.Roller{i}", "w") - chassis_spin
            assert_allclose(to_chassis.apply(
                spin)[:, 1], y[bank + ".Drive_w0"], atol=1e-10)
        yaw = heading(f"Chassis.Track_{side}")
        assert_allclose(yaw[:start], 0, atol=.1)
        assert_allclose(yaw[start:stop], np.degrees(
            target_yaw[start:stop]), atol=3)
        assert_allclose(yaw[stop:], 90, atol=.1)
    left, right = loads["L"], loads["R"]
    assert_allclose((left + right)[[0, -1]], weight, rtol=.002)
    assert np.ptp(y["Chassis.Carbody_z"]) > 1e-4
    assert_allclose(y["Ground.Floor_z"], -.16)
    # Digging transfers some load to the bucket. Slewing left then shifts
    # the weight from the right track onto the left one.
    assert (left + right)[reach:curl].min() < .97 * weight
    assert left[0] < right[0] and left[dump] > right[dump]

    force, gap = y["Ground.Contact_fn"], y["Ground.Contact_gap"]
    assert (force[reach:curl] > 0).mean() > .9
    assert -.02 < gap.min() < 0 and gap[lift:].min() > 1
    assert y["Bucket.Bucket_x"][reach] - y["Bucket.Bucket_x"][curl] > .8
    angle = y["Bucket.BucketPin_phi"]
    assert angle[curl] - angle[reach] > .4
    assert_allclose(np.degrees(angle[start] - angle[curl]), 90, atol=2)
    assert_allclose(angle[start:release], angle[start], atol=.01)
    assert np.degrees(angle[release] - angle[dump]) > 110
    # The outward normal of the opening (between the lip and the teeth)
    # must face up throughout travel and slewing, then down at the dump site.
    opening_z = rotation("Bucket.Bucket").apply([-.822, 0, -.570])[:, 2]
    assert opening_z[start:release].min() > .85
    assert opening_z[dump] < -.85
    chassis = vector("Chassis.Carbody")
    assert_allclose(chassis[:start, :2], 0, atol=.01)
    # A point just ahead of the chassis origin should trace the commanded
    # 3 m quarter circle and remain at its endpoint while the upper frame slews.
    radius = 3 / (np.pi / 2)
    center = np.array([.225, -radius])
    target = center + radius * \
        np.column_stack([-np.sin(target_yaw), np.cos(target_yaw)])
    actual = pin("Chassis.Carbody", [.225, 0, 0])[:, :2]
    error = np.linalg.norm(actual - target, axis=1)
    # The outer rollers reach their speed limit midway through the 8 s turn.
    # Check that the controller recovers the transient lag before slewing.
    assert_allclose(y["Chassis.Rollers_L.Drive_w0"][midpoint], -3.)
    assert error.max() < .20
    assert error[stop:].max() < .03
    assert error[slew:].max() < .025
    # Measure backward travel in the vehicle frame as both tracks turn left.
    velocity = to_chassis.apply(vector("Chassis.Carbody", "v"))
    assert velocity[start:stop, 0].max() < .015
    assert_allclose(velocity[start:stop, 0].min(), -.75, atol=.035)
    distance = np.linalg.norm(
        np.diff(chassis[start:stop + 1, :2], axis=0), axis=1).sum()
    assert_allclose(distance, 3, atol=.1)
    assert_allclose(velocity[stop:, :2], 0, atol=.015)
    assert_allclose(velocity[slew:, :2], 0, atol=.005)
    assert_allclose(np.ptp(chassis[slew:, :2], axis=0), 0, atol=.01)
    # The upper frame slews only after stopping. Its heading is 90 + 60 degrees.
    swing = y["Swing.Axis_phi"]
    assert_allclose(swing[:slew], 0, atol=np.deg2rad(4))
    assert abs(swing[slew]) < np.deg2rad(.1)
    assert_allclose(swing, y["Swing.Motor_phi"], atol=1e-7)
    # Feedback alone allows a short overshoot at each end of the slew.
    # Bound the transient separately from the settled angle in both directions.
    assert swing[slew:].max() < np.deg2rad(62.5)
    assert swing[slew:].min() > np.deg2rad(-2.5)
    assert_allclose(swing[(t >= 29.) & (t <= 32.3)], np.pi / 3, atol=.01)
    assert_allclose(heading("Swing.UpperFrame")[dump], 150, atol=.5)
    assert_allclose(swing[t >= 40.], 0, atol=.01)
    relative = to_chassis.apply(vector("Bucket.Bucket") - chassis)
    assert_allclose(relative[-1], relative[0], atol=.02)


def test_track_commands_correct_position_and_heading_while_reversing(tmp_path):
    diagram = _load_example("excavator")
    spec = controller_spec(diagram)
    ProjectStore(tmp_path).create("", "dig", diagram)
    controller = run_path(str(tmp_path / "dig/controller.py"))["Controller"]

    def feedback(forward=0., left=0., yaw_offset=0.):
        # At 14 s both drives have headroom to correct errors in either direction.
        nominal_yaw = np.pi / 8 - .25
        c, s = np.cos(nominal_yaw), np.sin(nominal_yaw)
        yaw = nominal_yaw + yaw_offset
        values = {
            "Chassis.Carbody_x": -.255 + c * forward - s * left,
            "Chassis.Carbody_y": -.065 + s * forward + c * left,
            "Chassis.Carbody_q": Quaternion(np.cos(yaw / 2), 0., 0., np.sin(yaw / 2)),
            "Chassis.Carbody_vx": -.35, "Chassis.Carbody_vy": -.11, "Chassis.Carbody_wz": np.pi / 16,
        }
        return [values.get(key, 0.) for key in spec.reads]

    def command(**offsets):
        step = controller().step
        step(13.99, *feedback())  # Start each trial with the same history.
        _, *output = step(14., *feedback(**offsets))
        writes = dict(zip(spec.writes, output, strict=True))
        left_drive = writes["Chassis.Rollers_L.Drive_w0"]
        right_drive = writes["Chassis.Rollers_R.Drive_w0"]
        return (left_drive + right_drive) / 2, right_drive - left_drive

    speed, turn = command()
    assert speed < 0 < turn
    assert command(forward=.02)[0] < speed < command(forward=-.02)[0]
    # Steering left while reversing brings a vehicle left of its path back right.
    assert command(left=-.02)[1] < turn < command(left=.02)[1]
    assert command(yaw_offset=.02)[1] < turn < command(yaw_offset=-.02)[1]
