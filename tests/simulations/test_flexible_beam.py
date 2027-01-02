"""Frame coupling, initial conditions and section dynamics of a Cosserat rod."""

import math

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.simulations.multibody import MultibodySystem
from tests.simulations.test_multibody import part
from tests.simulations.test_multibody_interfaces import simulate
from tests.support.circuits import circuit
from tests.support.models import load_model


def test_generated_section_inertias_use_half_weights_at_ends(tmp_path):
    data = circuit("FlexibleBeam1")
    data["blocks"][0]["parameters"].update(
        length=2, massPerLength=3, elements=2, radius=.1)
    laws = load_model(tmp_path, data).generate_multibody()
    for i, mass in enumerate((1.5, 3., 1.5)):
        matrix, _ = laws[f"FlexibleBeam1.node{i}"]
        j = mass * .1**2 / 4
        assert_allclose(np.asarray(matrix, dtype=float),
                        np.diag([mass, mass, mass, j, j, 2 * j]))


@pytest.mark.parametrize("count", [1, 6])
def test_cantilever_compliance_and_no_shear_locking(count):
    # Linearize the actual spatial residual at the undeformed configuration.
    # No time discretization or dynamic settling enters the compliance check.
    beam = part("FlexibleBeam", 1, elements=count,
                length=2., EA=120., GA1=1e5, EI2=3., GJ=4.)
    model = MultibodySystem([part("Fixed", 0), beam], 0)
    state = model.state

    def rhs(delta):
        y = state.y.copy()
        state.displace(y, delta)
        return model.dynamics(y, {})[1]

    step = 1e-6
    stiffness = np.array([(rhs(-d) - rhs(d)) / (2 * step)
                         for d in step * model.identity]).T
    assert_allclose(stiffness, stiffness.T, atol=1e-6)
    tip = model.motions(state.y)[1]
    # Unit transverse force, tension, and axial torque.
    loads = np.vstack((tip.linear[0], tip.linear[2], tip.angular[2]))
    compliance = loads @ np.linalg.solve(stiffness, loads.T)
    # The element integrates the bending moment at the midpoint.
    bending = 2**3 / (3 * 3) * (1 - 1 / (4 * count**2))
    assert_allclose(compliance, np.diag(
        [bending + 2 / 1e5, 2 / 120, 2 / 4]), rtol=1e-7, atol=1e-10)


def test_free_curved_cable_translates_without_strain_in_gravity():
    m = MultibodySystem(
        [part("FlexibleBeam", 1, length=1.4, kappa1=2., kappa3=1., elements=7)], 9.81)
    initial = m.sample()
    assert initial["FlexibleBeam_arcLength"] == pytest.approx(1.4)
    assert initial["FlexibleBeam_energy"] < 1e-24
    assert sum(b["parameters"]["m"]
               for b in m.beams[0].bodies) == pytest.approx(1.4)
    for _ in range(20):
        m.step(.001, "rk4", {})
    after = m.sample()
    for name in m.beams[0].names:
        assert after[name +
                     "_z"] == pytest.approx(initial[name + "_z"] - 9.81 * .02**2 / 2)
        assert after[name + "_vz"] == pytest.approx(-9.81 * .02)
    assert after["FlexibleBeam_energy"] < 1e-22


def test_reverse_mount_and_chain_start_in_natural_shape():
    # The support is on B. Resolve the bend back through a second beam.
    first = part("FlexibleBeam", 1, name="A", length=.4,
                 elements=3, kappa1=1.2, kappa3=-2.)
    second = part("FlexibleBeam", 2, parent=1, name="B", length=.7, kappa2=.8)
    result = MultibodySystem([first, second, part("Fixed", 2)], 0).sample()
    for axis in ("x", "y", "z", "qw", "qx", "qy", "qz"):
        assert result["A.node3_" + axis] == result["B.node0_" + axis]
    assert result["B.node6_z"] == 0
    assert result["A_energy"] + result["B_energy"] < 1e-24


@pytest.mark.parametrize("side, angle", [(1, -math.pi), (-1, math.pi)])
def test_initial_straight_ends_wrap_toward_attachment_without_permanent_curvature(side, angle):
    # Two straight elements, four chords of a semicircle and one straight element.
    # Rotate the entire assembly so the bend is in the world YZ plane.
    h = .2
    radius = h / (2 * math.sin(math.pi / 8))
    model = MultibodySystem([
        part("Fixed", 0),
        part("FixedRotation", 1, angle=math.pi / 2),
        part("FixedTranslation", 2, parent=1,
             offset_x=side * 2 * radius, offset_z=h),
        part("FixedRotation", 3, parent=2, name="End", ny=1, nz=0, angle=angle),
        part("FlexibleBeam", 3, parent=1, length=7 * h, elements=7, EI2=2.,
             initialStraightA=2, initialStraightB=1),
    ], 0.)
    y = model.sample()
    positions = np.array([[y[f"{name}_{c}"] for c in "xyz"]
                         for name in model.beams[0].names])
    assert_allclose(positions[[2, 4, 6]], [
        [0, 0, 2 * h], [0, side * radius, 2 * h +
                        radius], [0, side * 2 * radius, 2 * h],
    ], atol=1e-12)
    assert_allclose(np.linalg.norm(np.diff(positions, axis=0), axis=1), h)
    # Pure bending energy: the initial wrap has not changed the material rest shape.
    assert_allclose(y["FlexibleBeam_energy"], .5 * 2. * math.pi**2 / (4 * h))


@pytest.mark.parametrize("support", [0, 1])
def test_table_rotations_follow_local_axes_from_either_attachment(support):
    # Twist the section so that a subsequent local X bend turns toward world X.
    angle = math.pi / 2
    rotations = [[0, 0, angle], [angle, 0, 0], [-angle, 0, 0], [0, 0, -angle]]
    beam = part("FlexibleBeam", 1, length=4.,
                elements=4, initialRotations=rotations)
    model = MultibodySystem([beam, part("Fixed", support)], 0.)
    y = model.sample()
    nodes = np.array([[y[f"{name}_{c}"] for c in "xyz"]
                     for name in model.beams[0].names])
    h = math.sqrt(.5)
    expected = np.array([[0., 0., 1.], [h, 0., h], [h, 0., h], [0., 0., 1.]])
    assert_allclose(np.diff(nodes, axis=0), expected, atol=1e-12)
    assert_allclose(nodes[4 * support], 0., atol=1e-12)
    # Shape is an initial condition. With zero rest curvature the rod uncoils.
    assert_allclose(y["FlexibleBeam_energy"], (.5 + .4) * angle**2)


@pytest.mark.parametrize("support", [0, 1])
def test_initial_strains_use_each_local_midpoint_and_store_elastic_energy(support):
    # Twist 90 degrees and back. Both element midpoints are rotated by 45 degrees.
    rotations = [[0, 0, math.pi / 2], [0, 0, -math.pi / 2]]
    strains = [[.04, 0, .02], [0, .03, -.01]]
    beam = part("FlexibleBeam", 1, length=2., elements=2,
                initialRotations=rotations, initialStrains=strains)
    model = MultibodySystem([beam, part("Fixed", support)], 0.)
    y = model.sample()
    nodes = np.array([[y[f"{name}_{c}"] for c in "xyz"]
                     for name in model.beams[0].names])
    s = math.sqrt(.5)
    assert_allclose(nodes[2 * support], 0., atol=1e-12)
    assert_allclose(np.diff(nodes, axis=0), [
                    [.04 * s, .04 * s, 1.02], [-.03 * s, .03 * s, .99]], atol=1e-12)
    assert_allclose(y["FlexibleBeam_energy"], .4 * (math.pi / 2)
                    ** 2 + .5 * (100 * .05**2 + 500 * (.02**2 + .01**2)))


def test_explicit_preload_balances_gravity_without_scaling_the_strain_gradient():
    # Two 1 m elements. The middle node weighs 10 N, so tension in the upper
    # element must be 10 N higher. The two extensions add up to the prescribed .06 m.
    beam = part("FlexibleBeam", 1, length=2., elements=2, initialRotations=[[0, 0, 0]] * 2,
                initialStrains=[[0, 0, .02], [0, 0, .04]])
    model = MultibodySystem([part("Fixed", 0), part(
        "FixedTranslation", 1, offset_z=2.06), beam], 10.)
    assert_allclose(model.sample()["FlexibleBeam.node1_z"], 1.02)
    assert_allclose(model.dynamics(model.state.y, {})[1], 0., atol=1e-11)


def test_table_closes_a_loop_without_scaling_away_the_shape():
    beam = part("FlexibleBeam", 1, elements=4,
                initialRotations=[[0., math.pi / 2, 0.]] * 4)
    model = MultibodySystem(
        [part("Fixed", 0), part("Fixed", 1, name="End"), beam], 0.)
    y = model.sample()
    assert_allclose(y["FlexibleBeam_arcLength"], 1.)
    assert_allclose(y["FlexibleBeam.node2_x"], math.sqrt(.125))


@pytest.mark.parametrize("stretch, tension_only, force", [(.05, 0, 25.), (-.1, 0, -50.), (-.1, 1, 0.)])
def test_prescribed_ends_transmit_axial_load_and_respect_slack(stretch, tension_only, force):
    parts = [part("Fixed", 0), part("FixedTranslation", 1, offset_z=1 + stretch),
             part("FlexibleBeam", 1, tensionOnly=tension_only)]
    m = MultibodySystem(parts, 0)
    y = m.sample()
    assert y["FlexibleBeam_fz"] == pytest.approx(force)
    assert y["FlexibleBeam_energy"] == pytest.approx(.5 * force * stretch)
    assert_allclose(m.dynamics(m.state.y, {})[1], 0., atol=2e-12)


def test_slack_rope_sags_then_takes_up_tension():
    # A 1 m rope spans supports only 0.9 m apart. Gravity takes up the slack.
    m = MultibodySystem([
        part("Fixed", 0), part("FixedRotation",
                               1, ny=1, nz=0, angle=math.pi / 2),
        part("FixedTranslation", 2, parent=1, offset_z=.9),
        part("FlexibleBeam", 2, parent=1, elements=8, tensionOnly=1, radius=.025,
             EI1=.002, EI2=.002, GJ=.001, EA=800, GA1=80, GA2=80, damping=.0006),
    ], 9.81)
    initial = m.sample()
    assert initial["FlexibleBeam_arcLength"] == pytest.approx(.9)
    assert initial["FlexibleBeam_energy"] < 1e-24
    for _ in range(200):
        m.step(.001, "rk4", {})
    y = m.sample()
    assert y["FlexibleBeam.node4_z"] < -.15
    assert y["FlexibleBeam_arcLength"] > 1
    assert y["FlexibleBeam_fx"] > 0


@pytest.mark.parametrize("sign", [1, -1])
def test_tip_body_shares_inertia_and_pose_under_force(sign):
    beam = part("FlexibleBeam", 1, elements=2, length=1, massPerLength=4.)
    tip = part("Body", 1, m=3., initial={"qw": sign})
    system = MultibodySystem(
        [tip, part("WorldForce", 1, fz=12), beam, part("Fixed", 0)], 0)
    assert system.sample()["Body_z"] == pytest.approx(1.)
    system.step(.001, "euler", {})
    y = system.sample()
    # Half an element mass (1 kg) adds to the attached 3 kg.
    assert y["Body_vz"] == y["FlexibleBeam.node2_vz"] == pytest.approx(.003)


def test_spatial_sample_is_invalidated_by_in_place_state_or_load_changes():
    system = MultibodySystem([
        part("Fixed", 0), part("FlexibleBeam", 1,
                               elements=2), part("WorldForce", 1),
    ], 0.)
    inputs = {"WorldForce_fx": 2.}
    sample = system.sample_dynamics(inputs, 0.)
    assert system.sample_dynamics(dict(inputs), 0., sample) is sample
    inputs["WorldForce_fx"] = 3.
    updated = system.sample_dynamics(inputs, 0., sample)
    assert not np.array_equal(updated.equations[1], sample.equations[1])
    system.state.y[-1] += .5
    assert system.sample_dynamics(inputs, 0., updated) is not updated


def test_frame_sensor_includes_half_element_weight_and_beam_tension(tmp_path):
    data = circuit("Fixed1", "MBS1", "FlexibleBeam1", "FixedTranslation1", wires=[
        ("Fixed1.frame_b", "MBS1.p"), ("MBS1.n", "FlexibleBeam1.frame_a"),
        ("Fixed1.frame_b", "FixedTranslation1.frame_a"), ("FixedTranslation1.frame_b",
                                                          "FlexibleBeam1.frame_b"),
    ])
    data["blocks"][2]["parameters"]["elements"] = 1
    data["blocks"][3]["parameters"]["offset_z"] = 1.02
    data["settings"].update(gravity=10, end_time=.002)
    _, y = simulate(tmp_path, data)
    assert_allclose(y["FlexibleBeam1_fz"], 10)
    assert_allclose(y["MBS1_fz"], -10 + 5)


def test_beam_driven_by_rotational_interface_matches_generated_simulation(tmp_path):
    data = circuit("Fixed1", "RInterface1", "FlexibleBeam1", "J1", "Torque1", "RRef1", wires=[
        ("Fixed1.frame_b", "RInterface1.frame_a"), ("RInterface1.frame_b",
                                                    "FlexibleBeam1.frame_a"),
        ("RInterface1.p", "J1.p"), ("J1.n", "Torque1.p"),
        ("Torque1.n", "RRef1.p"), ("RRef1.p", "RInterface1.n"),
    ])
    data["settings"].update(gravity=0., end_time=.02)
    data["blocks"][2]["parameters"].update(elements=3, kappa3=math.pi)
    data["blocks"][3]["parameters"]["J"] = .01
    data["blocks"][4]["parameters"]["tau0"] = .5
    _, y = simulate(tmp_path, data)
    assert y["FlexibleBeam1.node0_wz"][-1] > 0
    assert_allclose(y["FlexibleBeam1.node0_wz"], y["RInterface1_w"])
    assert y["FlexibleBeam1_energy"].max() > 0.


@pytest.mark.parametrize("end", [1, 2])
def test_contact_on_free_tip_is_not_a_rigid_load_on_the_support(end):
    # ContactForce can be wired to either end. At t=0 the unstrained beam
    # transmits no force to its support, even though the tip touches the plane.
    downstream = [("FlexibleBeam", "frame_a")]
    if end == 1:
        downstream.append(("ContactForce", "frame_a"))
    parts = [
        part("Fixed", 0), part("FixedTranslation", 3, offset_z=1.029),
        part("FixedRotation", 1, parent=3, angle=math.pi, ny=1, nz=0),
        part("FlexibleBeam", 2, parent=1), part("Fixed", 4, name="Floor"),
        part("ContactForce", 4, parent=end),
        dict(name="Probe", type="MultiBodySensor",
             node=1, ref=None, downstream=downstream),
    ]
    initial = MultibodySystem(parts, 0).sample()
    assert initial["ContactForce_fn"] == pytest.approx(10.)
    assert initial["Probe_fz"] == pytest.approx(0., abs=1e-10)


@pytest.mark.parametrize("sign", [1, -1])
def test_pulley_drives_only_the_contacting_midspan_node(sign):
    # The beam lies along X. Only its midpoint overlaps the rim by 1 mm.
    model = MultibodySystem([
        part("Fixed", 0), part("FixedRotation",
                               1, ny=1, nz=0, angle=math.pi / 2),
        part("FlexibleBeam", 2, parent=1, elements=2, radius=.03),
        part("Revolute", 3, offset_x=.5, offset_y=-.229),
        part("WorldTorque", 3, tz=sign * 10),
        part("FixedTranslation", 4, parent=3,
             offset_x=-.2, offset_y=-.2, offset_z=-.1),
        part("Body", 4, shape=1, lengthX=.4, lengthY=.4, lengthZ=.2,
             r_CM_x=.2, r_CM_y=.2, r_CM_z=.1, I_33=.01),
        part("ContactForce", 4, parent=2),
    ], 0.)
    assert model.sample()["ContactForce_fn"] == pytest.approx(10.)
    # One explicit step isolates the normal impulse before friction acts.
    model.step(.0001, "euler", {})
    y = model.sample()
    assert y["FlexibleBeam.node1_vy"] == pytest.approx(.002)
    assert y["FlexibleBeam.node2_vy"] == pytest.approx(0.)
    assert sign * y["ContactForce_fx"] < 0
    model.step(.0001, "euler", {})
    assert sign * model.sample()["FlexibleBeam.node1_vx"] < 0
