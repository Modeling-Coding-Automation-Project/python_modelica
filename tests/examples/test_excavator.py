"""Check the excavator's hydraulic drives, closed linkages and digging cycle."""

import numpy as np
from numpy.testing import assert_allclose
from scipy.spatial.transform import Rotation

from src.python_modelica.app import _load_example
from src.python_modelica.blocks.electrical import physical_blocks
from src.python_modelica.projects import ProjectStore
from src.python_modelica.simulations import runner


def test_excavator_digs_lifts_travels_slews_and_dumps(tmp_path):
    diagram = _load_example("excavator")
    assert diagram["settings"]["simulation_mode"] == "numba"
    axes = [b for b in physical_blocks(diagram) if b["type"] == "RotationalMultibodyInterface"]
    assert len(axes) == 11
    assert all(b["parameters"]["delaySteps"] == 1 for b in axes)
    ProjectStore(tmp_path).create("", "dig", diagram)
    result = runner.run(tmp_path / "dig")
    t, y = result.time, result.variables
    assert t[-1] == 45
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
        ("Stick", "", "", 2.54, 1.5), ("Bucket", "", "", 1.36, 1.0),
    ]:
        part = f"{group}.{group}{side}"
        separation = np.linalg.norm(vector(part + "_Rod") - vector(part + "_Cylinder"), axis=1)
        stroke = y[f"{group}.Drive.Cylinder{suffix}_s"]
        assert_allclose(separation, closed + stroke, atol=1e-6)
        assert 0 < stroke.min() < stroke.max() < limit
        assert np.ptp(stroke) > .25
    assert_allclose(y["Boom.Drive.CylinderL_f"], y["Boom.Drive.CylinderR_f"])
    assert 25e6 < y["PowerUnit.Manifold_pA"].min() < y["PowerUnit.Manifold_pA"].max() < 36e6
    assert np.ptp(y["PowerUnit.Pump_qA"]) > .01

    # Check the common pin of the bucket and coupler from each side of the four-bar.
    def pin(body, offset):
        return vector(body) + rotation(body).apply(offset)

    assert_allclose(pin("Bucket.BucketLink", [.197178803, 0, -.687919617]),
                    pin("Bucket.Bucket", [.505585633, 0, .460716963]), atol=1e-6)

    reach, curl, lift, start, peak, stop, slew, dump = np.searchsorted(
        t, [4.5, 8.9, 11.4, 12, 18, 24, 25.4, 35.9])
    to_chassis = rotation("Chassis.Carbody").inv()
    chassis_spin = vector("Chassis.Carbody", "w")
    # The two banks share a design, but support the vehicle on ten separate contacts.
    mass = sum(b["parameters"]["m"] for b in physical_blocks(diagram)
               if b["type"] == "Body" and b["name"] != "Ground.Floor")
    weight = mass * diagram["settings"]["gravity"]
    loads = {}
    for side in "LR":
        bank = f"Chassis.Rollers_{side}"
        loads[side] = sum(y[f"{bank}.Contact{i}_fn"] for i in range(1, 6))
        for i in range(1, 6):
            contact = f"{bank}.Contact{i}"
            assert np.all(y[contact + "_fn"] > 0)
            assert np.all(y[contact + "_gap"] > -.005)
            assert np.hypot(y[contact + "_fx"][peak], y[contact + "_fy"][peak]) > 1000
            # The roller follows the mechanical shaft one sample later, about
            # the local Y axis of the moving chassis.
            assert_allclose(y[f"{bank}.Axle{i}_w"], y[bank + ".Drive_w0"])
            spin = vector(f"{bank}.Roller{i}", "w") - chassis_spin
            assert_allclose(to_chassis.apply(spin)[1:, 1], y[bank + ".Drive_w0"][:-1], atol=1e-10)
        yaw = heading(f"Chassis.Track_{side}")
        assert_allclose(yaw[:start], 0, atol=.1)
        assert_allclose(yaw[peak], 45, atol=1)
        assert_allclose(yaw[stop:], 90, atol=.5)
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
    assert angle[curl] - angle[reach] > .4 and angle[curl] - angle[dump] > .4
    # Keep the raised bucket curled until the vehicle stops at the dump site.
    chassis = vector("Chassis.Carbody")
    assert_allclose(angle[start:stop], angle[start], atol=.01)
    assert_allclose(chassis[:start, :2], 0, atol=.01)
    # Measure backward travel in the vehicle frame as both tracks turn left.
    velocity = to_chassis.apply(vector("Chassis.Carbody", "v"))
    assert velocity[start:stop, 0].max() < .01
    assert_allclose(velocity[peak, 0], -.5, atol=.03)
    distance = np.linalg.norm(np.diff(chassis[start:stop + 1, :2], axis=0), axis=1).sum()
    assert_allclose(distance, 3, atol=.1)
    assert_allclose(velocity[stop:, :2], 0, atol=.01)
    assert_allclose(np.ptp(chassis[stop:, :2], axis=0), 0, atol=.01)
    # The upper frame slews only after stopping. Its heading is 90 + 60 degrees.
    assert_allclose(y["Swing.Axis_phi"][:slew], 0, atol=.01)
    assert_allclose(y["Swing.Axis_phi"], y["Swing.Motor_phi"], atol=1e-7)
    assert_allclose(y["Swing.Axis_phi"][(t >= 31.9) & (t <= 36.3)], np.pi / 3, atol=.01)
    assert_allclose(heading("Swing.UpperFrame")[dump], 150, atol=.5)
    assert_allclose(y["Swing.Axis_phi"][-1], 0, atol=.01)
    relative = to_chassis.apply(vector("Bucket.Bucket") - chassis)
    assert_allclose(relative[-1], relative[0], atol=.02)
