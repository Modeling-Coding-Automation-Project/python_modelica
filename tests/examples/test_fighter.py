"""Validate the closed-loop flight of the distributed fixed-wing example."""

import numpy as np
from numpy.testing import assert_allclose
from scipy.spatial.transform import Rotation

from src.python_modelica import ProjectStore
from src.python_modelica.app import _load_example
from src.python_modelica.blocks.electrical import physical_blocks
from src.python_modelica.simulations import runner


def check_control_surfaces(diagram, t, y, vector, attitude):
    """Check the eight actual body poses, servo motion and aerodynamic feedback."""
    blocks = {b["name"]: b for b in physical_blocks(diagram)}
    limits = {"LE_Flap": 4, "Flaperon": 6, "Stabilator": 8, "Rudder": 15}
    angles = {}
    origin = vector("Airframe_")
    for part, travel in limits.items():
        for side in "LR":
            name = f"Geometry.{part}_{side}"
            phi = y[name + "_Hinge_phi"]
            angles[part, side] = phi
            assert 3 < np.rad2deg(np.abs(phi).max()) <= travel + 1e-8
            rate = y[name + "_Drive_w0"]
            assert np.abs(rate).max() <= np.deg2rad(60)
            assert_allclose(np.diff(phi), rate[:-1] * np.diff(t), atol=1e-12)

            # The FBX origin is on the hinge. Only the orientation may change
            # relative to the fuselage, including when the aircraft banks.
            offset = attitude.inv().apply(vector(name + "_") - origin)
            assert_allclose(offset - offset[0], 0, atol=1e-9)
            params = blocks[name + "_Hinge"]["parameters"]
            axis = np.array([params["n" + k] for k in "xyz"])
            body = Rotation.from_quat(vector(name + "_q", "xyzw"))
            relative = (attitude.inv() * body).as_rotvec()
            assert_allclose(relative, phi[:, None] * axis / np.linalg.norm(axis), atol=1e-10)

    # Both leading edges droop in the climb. The flaperons move together
    # for lift and differentially in opposite directions on the two turns.
    for side, wing in zip("LR", ("Left", "Right")):
        leading = angles["LE_Flap", side]
        flap = angles["Flaperon", side]
        assert leading.min() >= 0
        assert leading[t == 6].item() > np.deg2rad(3) and flap[t == 6].item() < 0
        assert_allclose(y[wing + "_incidence"], .045 * leading - .06 * flap, atol=1e-12)
    left, right = angles["Flaperon", "L"], angles["Flaperon", "R"]
    assert left[t == 18].item() > 0 > right[t == 18].item()
    assert right[t == 33].item() > 0 > left[t == 33].item()
    for part, signal, gain in (("Stabilator", "Tail_incidence", .25), ("Rudder", "Fin_incidence", .04)):
        mean = (angles[part, "L"] + angles[part, "R"]) / 2
        assert_allclose(y[signal], y[signal][0] - gain * mean, atol=1e-12)


def test_fighter_climbs_banks_both_ways_and_recovers_level_flight(tmp_path):
    diagram = _load_example("fighter")
    assert diagram["settings"]["simulation_mode"] == "cpp"
    # Exercise the full controller without requiring a native toolchain.
    diagram["settings"]["simulation_mode"] = "numba"
    ProjectStore(tmp_path).create("", "flight", diagram)
    result = runner.run(tmp_path / "flight")
    t, y = result.time, result.variables
    assert_allclose(t, np.linspace(0, 70, 3501), atol=1e-12)
    assert all(np.isfinite(signal).all() for signal in y.values())

    def vector(prefix, keys="xyz"):
        return np.column_stack([y[prefix + k] for k in keys])

    quat = vector("Airframe_q", "xyzw")
    assert_allclose(np.linalg.norm(quat, axis=1), 1, atol=1e-12)
    attitude = Rotation.from_quat(quat)
    yaw, pitch, roll = attitude.as_euler("ZYX", degrees=True).T
    speed = np.linalg.norm(vector("Airframe_v"), axis=1)
    assert_allclose(speed, 125, atol=.5)
    assert_allclose(y["Airframe_z"][t < 3], 600, atol=.1)
    assert_allclose(y["Airframe_z"][(t > 20) & (t < 45)], 700, atol=2)
    assert_allclose(y["Airframe_z"][-1], 600, atol=.2)
    assert_allclose(roll[(t >= 22) & (t <= 28)], -30, atol=.5)
    assert_allclose(roll[(t >= 39) & (t <= 45)], 30, atol=.5)
    assert 30 < yaw.max() < 40 and abs(yaw[-1]) < 3
    assert abs(roll[-1]) < .1 and abs(pitch[-1] - pitch[0]) < .1
    assert y["Airframe_x"][-1] > 8000 and y["Airframe_y"][-1] > 1000

    # Confirm that the wings support the weight and the jet pushes along +X.
    thrust = vector("Jet_f")
    local = attitude.inv().apply(thrust)
    assert_allclose(local[:, 1:], 0, atol=1e-9)
    assert np.all((local[:, 0] >= 0) & (local[:, 0] <= 115000))
    assert local[t == 10, 0].item() > local[0, 0] > local[t == 52, 0].item()
    air = sum(vector(name + "_f") for name in ("Left", "Right", "Tail", "Fin"))
    assert_allclose(air[0] + thrust[0], [0, 0, 16000*9.80665], atol=100)
    check_control_surfaces(diagram, t, y, vector, attitude)
    assert np.ptp(y["Left_incidence"]) > .005
    assert np.ptp(y["Fin_incidence"]) > .003
    assert np.ptp(y["Tail_incidence"]) > .04
