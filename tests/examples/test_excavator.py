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
    ProjectStore(tmp_path).create("", "dig", diagram)
    result = runner.run(tmp_path / "dig")
    t, y = result.time, result.variables
    assert t[-1] == 38
    assert all(np.isfinite(values).all() for values in y.values())

    def position(body):
        return np.column_stack([y[f"{body}_{axis}"] for axis in "xyz"])

    # The imported cylinder parts have their origins at the two mounting pins.
    # Each pin separation must include both the closed length and the live stroke.
    for group, side, suffix, closed, limit in [
        ("Boom", "_L", "L", 2.19, 1.3), ("Boom", "_R", "R", 2.19, 1.3),
        ("Stick", "", "", 2.54, 1.5), ("Bucket", "", "", 1.36, 1.0),
    ]:
        part = f"{group}.{group}{side}"
        separation = np.linalg.norm(position(part + "_Rod") - position(part + "_Cylinder"), axis=1)
        stroke = y[f"{group}.Drive.Cylinder{suffix}_s"]
        assert_allclose(separation, closed + stroke, atol=1e-6)
        assert 0 < stroke.min() < stroke.max() < limit
        assert np.ptp(stroke) > .25
    assert_allclose(y["Boom.Drive.CylinderL_f"], y["Boom.Drive.CylinderR_f"])
    assert 25e6 < y["PowerUnit.Manifold_pA"].min() < y["PowerUnit.Manifold_pA"].max() < 36e6
    assert np.ptp(y["PowerUnit.Pump_qA"]) > .01

    # Check the common pin of the bucket and coupler from each side of the four-bar.
    def pin(body, offset):
        q = np.column_stack([y[f"{body}_q{axis}"] for axis in "xyzw"])
        return position(body) + Rotation.from_quat(q).apply(offset)

    assert_allclose(pin("Bucket.BucketLink", [.197178803, 0, -.687919617]),
                    pin("Bucket.Bucket", [.505585633, 0, .460716963]), atol=1e-6)

    reach, curl, lift, start, peak, stop, dump = np.searchsorted(t, [4.5, 8.9, 11.4, 12, 15, 18, 28.9])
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
            # Friction accelerates the chassis in reverse, then brakes it.
            assert y[contact + "_fx"][start:peak].mean() < -1000
            assert y[contact + "_fx"][peak:stop].mean() > 1000
            assert_allclose(y[f"{bank}.Axle{i}_w"], y[bank + ".Drive_w0"])
            assert_allclose(y[f"{bank}.Roller{i}_wy"][peak], -1 / .62, atol=.01)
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
    chassis = position("Chassis.Carbody")
    assert_allclose(angle[start:stop], angle[start], atol=.01)
    assert_allclose(chassis[:start, :2], 0, atol=.01)
    assert_allclose(chassis[stop:, 0], -3, atol=.02)
    assert_allclose(chassis[:, 1], 0, atol=.01)
    assert_allclose(y["Chassis.Carbody_vx"][peak], -1, atol=.02)
    assert_allclose(y["Chassis.Carbody_vx"][stop:], 0, atol=.01)
    assert_allclose(y["Swing.Axis_phi"][:stop], 0, atol=.01)
    assert_allclose(y["Swing.Axis_phi"], y["Swing.Motor_phi"], atol=1e-7)
    assert_allclose(y["Swing.Axis_phi"][dump], np.pi / 3, atol=.01)
    assert_allclose(y["Swing.Axis_phi"][-1], 0, atol=.01)
    relative = position("Bucket.Bucket") - chassis
    assert_allclose(relative[-1], relative[0], atol=.02)
