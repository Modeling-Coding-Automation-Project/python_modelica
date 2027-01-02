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
            assert_allclose(
                relative, phi[:, None] * axis / np.linalg.norm(axis), atol=1e-10)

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
            assert_allclose((u * fz - w * fx) / speed,
                            y[aero + "lift"], atol=1e-8)
            assert_allclose((u * fx + w * fz) / speed, -
                            y[aero + "drag"], atol=1e-8)

    # Both leading edges droop in the climb. The flaperons move together
    # for lift and differentially when entering and leaving the steep turn.
    for side in "LR":
        leading = angles["LE_Flap", side]
        flap = angles["Flaperon", side]
        assert leading.min() >= 0
        assert leading[t == 6].item() > np.deg2rad(
            3) and flap[t == 6].item() < 0
    left, right = angles["Flaperon", "L"], angles["Flaperon", "R"]
    assert left[t == 80.5].item() > 0 > right[t == 80.5].item()
    assert right[t == 105.5].item() > 0 > left[t == 105.5].item()
    lift_difference = y["Geometry.Flaperon_L_Aero_lift"] - \
        y["Geometry.Flaperon_R_Aero_lift"]
    assert lift_difference[t == 80.5].item(
    ) < 0 < lift_difference[t == 105.5].item()

    # During the descending roll, the nozzle takes over pitch control so
    # the stabilators can work differentially alongside the flaperons.
    spin = (t >= 35.5) & (t <= 43.5)
    assert np.all(angles["Stabilator", "L"][spin] < np.deg2rad(-4))
    assert np.all(angles["Stabilator", "R"][spin] > np.deg2rad(4))


def check_display_sequence(t, y, vector, attitude):
    # Elevation stays well-defined at vertical. Use bank and heading only
    # where the nose has a horizontal projection.
    axes = attitude.as_matrix()
    elevation = np.rad2deg(np.arcsin(axes[:, 2, 0].clip(-1, 1)))
    heading = np.arctan2(axes[:, 1, 0], axes[:, 0, 0])
    bank = np.rad2deg(np.arctan2(axes[:, 2, 1], axes[:, 2, 2]))
    velocity = vector("Airframe_v")
    assert_allclose(velocity[t <= 3] - [125, 0, 0], 0, atol=1e-6)
    altitude = y["Airframe_z"]
    assert_allclose(altitude[t <= 3], 2000, atol=1e-6)
    assert np.min(altitude) > 0

    # Keep the loop near 3,600 m while shortening the initial vertical climb.
    climb = altitude[t <= 31]
    assert 3600 <= climb.max() < 3610
    assert 26 < t[climb.argmax()] < 27

    # The aircraft climbs and pitches through inverted flight at high
    # incidence. Compute incidence and sideslip at the airframe origin.
    u, v, w = attitude.inv().apply(velocity).T
    assert np.all(u > 0)
    alpha = np.rad2deg(np.arctan2(-w, u))
    beta = np.rad2deg(np.arcsin(v / np.linalg.norm(velocity, axis=1)))
    loop = (t >= 3) & (t < 31)
    assert alpha[loop].max() > 45
    assert elevation[loop].max() > 89 and elevation[loop].min() < -89
    assert axes[loop, 2, 2].min() < -.99
    assert y["Airframe_vz"][loop].min() < 0 < y["Airframe_vz"][loop].max()

    # The axial rate remains well defined in a vertical dive. Integrate
    # it to distinguish a full 405° roll from the same final pose at 45°.
    roll = (t >= 31) & (t <= 46.1)
    p = np.rad2deg(attitude.inv().apply(vector("Airframe_w"))[:, 0])
    assert np.all(elevation[roll] < -89)
    assert np.all(velocity[roll, 2] < 0)
    assert np.max(np.abs(alpha[roll])) < 3 and np.max(np.abs(beta[roll])) < 3
    assert_allclose(np.trapezoid(p[roll], t[roll]), 405, atol=.5)
    assert abs(p[roll][-1]) < 1

    # Check the nose and the velocity separately for both manoeuvres.
    course = np.arctan2(velocity[:, 1], velocity[:, 0])
    turn = (t >= 77.5) & (t <= 109.5)
    pivot = (t >= 118.5) & (t <= 134.5)
    for angle in (heading, course):
        circle = np.rad2deg(np.unwrap(angle[turn]))
        reversal = np.rad2deg(np.unwrap(angle[pivot]))
        assert_allclose(circle[[0, -1]], [-45, 315], atol=1)
        assert_allclose(reversal[[0, -1]], [-45, 135], atol=1)
    steep = bank[(t >= 84.5) & (t <= 102.5)]
    assert np.all((steep < -75) & (steep > -80))
    assert alpha[pivot].max() > 45 and np.max(np.abs(beta[pivot])) < 5
    assert elevation[pivot].max() > 70
    assert np.rad2deg((heading - course)[t == 124.5]).item() > 70
    assert_allclose(bank[-1], 0, atol=.5)
    assert_allclose(elevation[-1], elevation[0], atol=.1)
    assert_allclose(velocity[-1], 125 *
                    np.array([-1, 1, 0]) / np.sqrt(2), atol=.5)


def check_vectored_thrust(blocks, t, y, vector, attitude):
    """Reconstruct the moving nozzle, single exhaust and moments in body axes."""
    # Two real hinges carry both the nozzle mesh and its local thrust axis.
    for joint in ("NozzleYaw", "NozzlePitch"):
        rate = y[joint + "Drive_w0"]
        assert np.abs(rate).max() <= np.deg2rad(120) + 1e-10
        assert_allclose(np.diff(y[joint + "_phi"]),
                        rate[:-1] * np.diff(t), atol=1e-12)
    yaw, pitch = y["NozzleYaw_phi"], y["NozzlePitch_phi"]
    gimbal = Rotation.from_euler("ZY", np.column_stack([yaw, pitch]))
    nozzle = Rotation.from_quat(vector("NozzleBody_q", "xyzw"))
    assert_allclose(((attitude * gimbal).inv() *
                    nozzle).magnitude(), 0, atol=1e-10)
    offset = attitude.inv().apply(vector("NozzleBody_") - vector("Airframe_"))
    assert_allclose(offset - [-6.22, 0, 0], 0, atol=1e-9)
    direction = gimbal.apply([1, 0, 0])
    assert np.all(direction[:, 0] >= np.cos(np.deg2rad(30)) - 1e-10)
    local = attitude.inv().apply(vector("Jet_f"))
    assert_allclose(local, direction * y["Jet_f"][:, None], atol=1e-8)

    # The force follows the moving FBX body, including when the aircraft
    # is inverted. A centreline nozzle cannot directly produce roll.
    world = nozzle.apply([1, 0, 0]) * y["Jet_f"][:, None]
    assert_allclose(vector("Jet_f"), world, atol=1e-8)
    moments = np.cross(offset, local)
    assert_allclose(moments[:, 0], 0, atol=1e-6)
    assert np.abs(pitch[t <= 31]).max() > np.deg2rad(10)
    assert yaw.min() < np.deg2rad(-1) and yaw.max() > np.deg2rad(1)
    assert np.all(moments[:, 1:].min(axis=0) < -5000)
    assert np.all(moments[:, 1:].max(axis=0) > 5000)

    # The entire plenum outflow goes through this fixed-area nozzle.
    for quantity in ("m", "H"):
        flow = y["Jet_" + quantity + "A"]
        assert_allclose(
            flow, -y["Turbine_" + quantity + "B"] - y["ExhaustVolume_" + quantity + "A"])
        assert_allclose(flow, y["Ambient_" + quantity + "A"])
    area = blocks["Jet"]["parameters"]["area"]
    thrust = y["Jet_mA"] * y["Jet_exitVelocity"] + \
        area * (y["Jet_exitPressure"] - y["Ambient_pA"])
    assert_allclose(y["Jet_thrust"], thrust)
    assert_allclose(y["Jet_f"], thrust)


def test_fighter_flies_loop_roll_banked_turn_and_j_turn_with_one_nozzle(tmp_path):
    diagram = _load_example("fighter")
    assert diagram["settings"]["simulation_mode"] == "cpp"
    blocks = {b["name"]: b for b in diagram["blocks"]}
    assert [b["name"] for b in physical_blocks(
        diagram) if b["type"] == "JetForce"] == ["Jet"]
    assert blocks["Jet"]["parameters"]["intakeDrag"] == 0
    assert not blocks["Jet"]["controller"].get("write")
    assert blocks["Ram"]["type"] == "IntakeDrag"
    assert blocks["Ram"]["controller"] == {"read": ["axialDrag"], "write": []}
    assert "Compressor_mA" not in diagram["controller_code"]
    assert "Jet_intakeDrag" not in diagram["controller_code"]
    assert blocks["NozzleBody"]["mesh"].endswith("24_Nozzle.fbx")
    assert not any(b["type"] in ("GasNozzle", "WorldForce", "WorldTorque", "ForceSource")
                   for b in physical_blocks(diagram))
    # Exercise the full controller without requiring a native toolchain.
    diagram["settings"]["simulation_mode"] = "numba"
    ProjectStore(tmp_path).create("", "flight", diagram)
    result = runner.run(tmp_path / "flight")
    t, y = result.time, result.variables
    assert_allclose(t, np.linspace(0, 158.5, 7926), atol=1e-12)
    assert all(np.isfinite(signal).all() for signal in y.values())

    def vector(prefix, keys="xyz"):
        return np.column_stack([y[prefix + k] for k in keys])

    quat = vector("Airframe_q", "xyzw")
    assert_allclose(np.linalg.norm(quat, axis=1), 1, atol=1e-12)
    attitude = Rotation.from_quat(quat)
    check_display_sequence(t, y, vector, attitude)
    check_vectored_thrust(blocks, t, y, vector, attitude)

    # Resolve main thrust along the airframe axis for the fuel feedback.
    thrust = vector("Jet_f")
    axial = y["Jet_f"] * np.cos(y["NozzleYaw_phi"]) * \
        np.cos(y["NozzlePitch_phi"])
    assert np.all((axial >= 0) & (axial <= 190000))
    assert axial[t == 4].item() > axial[0] > axial.min()
    # The metered Jet A supplies heat and mass. Propulsion comes from the
    # nozzle momentum and pressure thrust less the intake momentum.
    fuel = y["Burner_fuelRate"]
    assert_allclose(fuel, 801.7 * y["MeteringPump_flowRate"])
    assert np.all(fuel > 0) and fuel.max() > 5 * fuel.min()
    assert_allclose(y["Burner_heatRate"], .98 * 43e6 * fuel)
    assert_allclose(y["Shaft_w"], y["Turbine_w"])
    assert_allclose(y["Shaft_w"], y["Compressor_w"])
    assert_allclose(y["Turbine_power"], -y["Shaft_w"] * y["Turbine_tau"])
    assert_allclose(y["Compressor_power"], y["Shaft_w"] * y["Compressor_tau"])
    # The intake is ahead of the origin, so pitch and yaw contribute to
    # airspeed there. Check its separate world load and the axial feedback.
    assert_allclose(y["Ram_mA"], y["Compressor_mA"])
    arm = attitude.apply([2.5, 0, 0])
    velocity = vector("Airframe_v") + np.cross(vector("Airframe_w"), arm)
    ram = vector("Ram_f")
    assert_allclose(ram, -velocity * y["Ram_mA"][:, None], atol=1e-9)
    assert_allclose(y["Ram_speed"], np.linalg.norm(velocity, axis=1))
    assert_allclose(y["Ram_drag"], np.linalg.norm(ram, axis=1))
    assert_allclose(y["Ram_axialDrag"], -attitude.inv().apply(ram)[:, 0])
    assert_allclose(attitude.inv().apply(thrust + ram)[:, 0],
                    axial - y["Ram_axialDrag"], atol=1e-8)
    assert y["Burner_T"].max() > 1000
    assert y["Jet_exitPressure"].max() > y["Ambient_pA"].max()
    wings = [b for b in physical_blocks(
        diagram) if b["type"] == "FixedWingForce"]
    assert len(wings) == 10
    for wing in wings:
        assert wing["parameters"]["incidence"] == 0
        assert not wing.get("controller", {}).get("write")
    air = sum(vector(wing["name"] + "_f") for wing in wings)
    assert_allclose(air[0] + thrust[0] + ram[0],
                    [0, 0, 16000 * 9.80665], atol=100)
    check_control_surfaces(diagram, t, y, vector, attitude)
