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

            # Reconstruct the air velocity at the moving centre of pressure
            # independently from recorded rigid-body velocities and poses.
            mount = blocks[name + "_Center"]["parameters"]
            arm = body.apply([mount["offset_" + k] for k in "xyz"])
            velocity = vector(name + "_v") + np.cross(vector(name + "_w"), arm)
            if part == "Rudder":
                cant = blocks[name + "_Cant"]["parameters"]["angle"]
                body = body * Rotation.from_euler("x", cant)
            u, _, w = body.inv().apply(velocity).T
            aero = name + "_Aero_"
            speed = np.hypot(u, w)
            assert_allclose(y[aero + "alpha"], np.arctan2(-w, u), atol=1e-11)
            assert_allclose(y[aero + "speed"], speed, atol=1e-10)

            # Resolve the world force along the section flow and its normal.
            fx, fy, fz = body.inv().apply(vector(aero + "f")).T
            assert_allclose(fy, 0, atol=1e-9)
            assert_allclose((u*fz - w*fx)/speed, y[aero + "lift"], atol=1e-8)
            assert_allclose((u*fx + w*fz)/speed, -y[aero + "drag"], atol=1e-8)

    # Both leading edges droop in the climb. The flaperons move together
    # for lift and differentially in opposite directions on the two turns.
    for side in "LR":
        leading = angles["LE_Flap", side]
        flap = angles["Flaperon", side]
        assert leading.min() >= 0
        assert leading[t == 6].item() > np.deg2rad(3) and flap[t == 6].item() < 0
    left, right = angles["Flaperon", "L"], angles["Flaperon", "R"]
    assert left[t == 18].item() > 0 > right[t == 18].item()
    assert right[t == 33].item() > 0 > left[t == 33].item()
    lift_difference = y["Geometry.Flaperon_L_Aero_lift"] - y["Geometry.Flaperon_R_Aero_lift"]
    assert lift_difference[t == 18].item() < 0 < lift_difference[t == 33].item()


def test_fighter_climbs_banks_both_ways_and_recovers_level_flight(tmp_path):
    diagram = _load_example("fighter")
    assert diagram["settings"]["simulation_mode"] == "cpp"
    blocks = {b["name"]: b for b in diagram["blocks"]}
    assert blocks["Jet"]["type"] == "JetForce"
    assert blocks["Jet"]["parameters"]["intakeDrag"] == 0
    assert not blocks["Jet"]["controller"]["write"]
    assert blocks["Ram"]["type"] == "IntakeDrag"
    assert blocks["Ram"]["controller"] == {"read": ["axialDrag"], "write": []}
    assert "Compressor_mA" not in diagram["controller_code"]
    assert "Jet_intakeDrag" not in diagram["controller_code"]
    assert blocks["NozzleBody"]["mesh"].endswith("24_Nozzle.fbx")
    assert not any(b["type"] in ("GasNozzle", "WorldForce", "ForceSource") for b in blocks.values())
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
    # The metered Jet A supplies heat and mass. Propulsion comes from the
    # nozzle momentum and pressure thrust less the intake momentum.
    fuel = y["Burner_fuelRate"]
    assert_allclose(fuel, 801.7*y["MeteringPump_flowRate"])
    assert np.all(fuel > 0) and fuel.max() > 5*fuel.min()
    assert_allclose(y["Burner_heatRate"], .98*43e6*fuel)
    assert_allclose(y["Shaft_w"], y["Turbine_w"])
    assert_allclose(y["Shaft_w"], y["Compressor_w"])
    assert_allclose(y["Turbine_power"], -y["Shaft_w"]*y["Turbine_tau"])
    assert_allclose(y["Compressor_power"], y["Shaft_w"]*y["Compressor_tau"])
    area = blocks["Jet"]["parameters"]["area"]
    assert_allclose(y["Jet_thrust"], y["Jet_mA"]*y["Jet_exitVelocity"]
                    + area*(y["Jet_exitPressure"] - y["Ambient_pA"]))
    assert_allclose(y["Jet_f"], y["Jet_thrust"])
    assert_allclose(local[:, 0], y["Jet_f"], atol=1e-8)
    # The intake is ahead of the origin, so pitch and yaw contribute to
    # airspeed there. Check its separate world load and the axial feedback.
    assert_allclose(y["Ram_mA"], y["Compressor_mA"])
    arm = attitude.apply([2.5, 0, 0])
    velocity = vector("Airframe_v") + np.cross(vector("Airframe_w"), arm)
    ram = vector("Ram_f")
    assert_allclose(ram, -velocity*y["Ram_mA"][:, None], atol=1e-9)
    assert_allclose(y["Ram_speed"], np.linalg.norm(velocity, axis=1))
    assert_allclose(y["Ram_drag"], np.linalg.norm(ram, axis=1))
    assert_allclose(y["Ram_axialDrag"], -attitude.inv().apply(ram)[:, 0])
    assert_allclose(attitude.inv().apply(thrust + ram)[:, 0],
                    y["Jet_f"] - y["Ram_axialDrag"], atol=1e-8)
    # The actual nozzle mesh is held by frame_b, 6.22 m aft of the fuselage.
    offset = attitude.inv().apply(vector("NozzleBody_") - vector("Airframe_"))
    assert_allclose(offset - [-6.22, 0, 0], 0, atol=1e-9)
    assert_allclose(vector("NozzleBody_q", "xyzw"), quat, atol=1e-11)
    assert y["Burner_T"].max() > 1000
    assert y["Jet_exitPressure"].max() > y["Ambient_pA"].max()
    wings = [b for b in physical_blocks(diagram) if b["type"] == "FixedWingForce"]
    assert len(wings) == 10
    for wing in wings:
        assert wing["parameters"]["incidence"] == 0
        assert not wing.get("controller", {}).get("write")
    air = sum(vector(wing["name"] + "_f") for wing in wings)
    assert_allclose(air[0] + thrust[0] + ram[0], [0, 0, 16000*9.80665], atol=100)
    check_control_surfaces(diagram, t, y, vector, attitude)
