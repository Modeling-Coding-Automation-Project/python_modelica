"""Ground contact, wheel axes, slip and six-axis transmission through a hub."""

from math import atan, atan2, cos, hypot, sin, tanh

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.blocks.physical import physical_parts
from src.python_modelica.meshes import load_mesh
from src.python_modelica.projects import ProjectStore
from src.python_modelica.simulations import runner
from src.python_modelica.simulations.multibody import MultibodySystem
from tests.simulations.test_multibody import part, run
from tests.simulations.test_multibody_interfaces import simulate
from tests.support.circuits import circuit


def wheel(initial, **parameters):
    body = part("Body", 1, m=20, initial={"z": .28, **initial})
    tire = part("MagicFormulaTire3D", 1, name="Wheel", **parameters)
    return MultibodySystem([body, tire], 0.)


def wheel_on_box(hub, road=None, *, fixed=True):
    parts = [
        part("Body", 1, name="Hub", m=20, initial=hub),
        part("MagicFormulaTire3D", 1, parent=2, name="Wheel", groundZ=2.),
        part("Body", 2, name="Road", lengthX=4.,
             lengthY=3., lengthZ=.2, initial=road),
    ]
    if fixed:
        parts.append(part("Fixed", 2))
    return MultibodySystem(parts, 0.)


def test_inclined_road_load_is_normal_to_the_translated_top_face():
    angle = .35
    c, s = cos(angle), sin(angle)
    rotation = dict(qw=cos(angle / 2), qx=sin(angle / 2))
    road = dict(x=5., y=-4., z=3., **rotation)
    # Local hub position (2, 1, .48) is .28 m above the top of the box.
    hub = dict(x=7., y=-4. + c - .48 * s, z=3. + s + .48 * c, **rotation)
    model = wheel_on_box(hub, road)
    y = model.sample()
    assert_allclose([y["Wheel_gap"], y["Wheel_camber"],
                    y["Wheel_fz"]], [-.02, 0, 4000], atol=1e-12)
    model.step(.001, "euler", {})
    y = model.sample()
    assert_allclose([y["Hub_vx"], y["Hub_vy"], y["Hub_vz"]],
                    [0, -.2 * s, .2 * c], atol=1e-12)


@pytest.mark.parametrize("v,w,slip", [(0., 0., 0.), (10., 40., .12)])
def test_rolling_uses_velocity_and_spin_relative_to_the_moving_road(v, w, slip):
    velocity = np.array([3., -1., .5])
    omega = np.array([.25, .5, 2.])
    road = dict(zip(("vx", "vy", "vz", "wx", "wy", "wz"), (*velocity, *omega)))
    # Superimpose a rigid motion on the road and wheel together.
    vx, vy, vz = velocity + np.cross(omega, [2., 1., .48]) + [v, 0, 0]
    hub = dict(road, x=2., y=1., z=.48, vx=vx, vy=vy, vz=vz, wy=omega[1] + w)
    y = wheel_on_box(hub, road, fixed=False).sample()
    assert_allclose([y["Wheel_" + key] for key in ("v", "w", "slip", "alpha", "fz")],
                    [v, w, slip, 0, 4000], atol=1e-12)
    if not v:
        assert_allclose([y["Wheel_" + key]
                        for key in ("fx", "fy", "mx", "my", "mz")], 0, atol=1e-9)


@pytest.mark.parametrize("x,y,z", [
    (-1., 1., .48), (5., 1., .48), (2., -1., .48), (2., 4., .48), (2., 1., .51),
])
def test_no_road_load_outside_box_or_above_its_surface(x, y, z):
    signals = wheel_on_box(
        dict(x=x, y=y, z=z, vx=10., vy=1., vz=-2., wy=40.)).sample()
    assert_allclose([signals["Wheel_" + key]
                    for key in ("fx", "fy", "fz", "mx", "my", "mz")], 0)
    assert signals["Wheel_gap"] > 0


def test_camber_moves_the_contact_point_off_the_edge():
    hub = dict(x=1, y=2.99, z=.48, qw=cos(.05), qx=sin(.05))
    assert wheel_on_box(hub).sample()["Wheel_fz"] == 0
    hub["qx"] *= -1
    assert wheel_on_box(hub).sample()["Wheel_fz"] > 0


def test_cylinder_uses_the_elliptical_top_and_not_its_bounding_box():
    hub = part("Body", 1, initial=dict(x=.1, y=.1, z=.48))
    tire = part("MagicFormulaTire3D", 1, parent=2)
    drum = part("Body", 2, name="Drum", shape=1,
                lengthX=4, lengthY=2, lengthZ=.2)
    parts = [hub, tire, drum, part("Fixed", 2)]
    assert MultibodySystem(parts, 0).sample()["MagicFormulaTire3D_fz"] == 0
    hub["initial"]["x"] = 2
    assert_allclose(MultibodySystem(parts, 0).sample()
                    ["MagicFormulaTire3D_fz"], 4000)


def test_imported_road_uses_the_broad_face_in_its_own_frame(tmp_path):
    # Y-up OBJ. A raised marking must not lift the triangular driving surface.
    path = tmp_path / "road.obj"
    path.write_text("v 0 0.2 0\nv 4 0.2 0\nv 0 0.2 -4\nf 1 2 3\n"
                    "v 0 0.4 0\nv 0.1 0.4 0\nv 0 0.4 -0.1\nf 4 5 6\n")
    data = circuit("Body1", "MagicFormulaTire3D1", "Body2", "Fixed1", "FixedTranslation1", wires=[
        ("Body1.frame_a", "MagicFormulaTire3D1.frame_b"), ("Body2.frame_a", "Fixed1.frame_b"),
        ("Body2.frame_a", "FixedTranslation1.frame_a"), ("FixedTranslation1.frame_b",
                                                         "MagicFormulaTire3D1.frame_a"),
    ])
    hub, _, road, _, shift = data["blocks"]
    hub["initial"] = dict(x=1., y=1., z=.48)
    road["mesh"] = "./road.obj"
    road["parameters"]["shape"] = 3
    shift["parameters"]["offset_z"] = 2.
    parts, _ = physical_parts(data, meshes={road["mesh"]: load_mesh(path)})
    assert_allclose(MultibodySystem(parts, 0).sample()
                    ["MagicFormulaTire3D1_fz"], 4000)
    # Still inside the bounding rectangle, beyond the diagonal deck edge.
    parts[0]["initial"].update(x=3., y=3.)
    assert MultibodySystem(parts, 0).sample()["MagicFormulaTire3D1_fz"] == 0


def test_generated_model_rolls_on_a_moving_imported_ramp(tmp_path):
    store = ProjectStore(tmp_path)
    saved = store.create("", "car", circuit("Body1"))
    # Z = X/4 in Body axes. The triangles have opposite winding.
    (tmp_path / "car/ramp.obj").write_text("v 0 0 0\nv 4 1 0\nv 4 1 -3\nv 0 0 -3\nf 1 2 3\nf 1 4 3\n")
    data = circuit("Body1", "MagicFormulaTire3D1", "Body2", wires=[
        ("Body1.frame_a", "MagicFormulaTire3D1.frame_b"), ("Body2.frame_a",
                                                           "MagicFormulaTire3D1.frame_a"),
    ])
    data["settings"].update(gravity=0., time_step=.001,
                            end_time=.001, solver="euler")
    hub, _, road = data["blocks"]
    road["mesh"] = "./ramp.obj"
    road["parameters"]["shape"] = 3
    for body in (hub, road):
        body["parameters"].update(m=20., r_CM_x=0, r_CM_y=0, r_CM_z=0)
    c, s = 4 / hypot(4, 1), 1 / hypot(4, 1)
    road["initial"] = dict(x=5., y=-2., z=1., vx=3., vz=.5)
    hub["initial"] = dict(x=7., y=-1., z=1.5 + .28 / c,
                          vx=3. + 10 * c, vz=.5 + 10 * s, wy=40.)
    store.save("car", data, saved["revision"])
    y = runner.run(tmp_path / "car").variables
    keys = ("gap", "v", "w", "slip", "fz")
    assert_allclose([y["MagicFormulaTire3D1_" + k][0]
                    for k in keys], [-.02, 10., 40., .12, 4000.])
    fx = y["MagicFormulaTire3D1_fx"][0]
    force = np.array([c * fx - s * 4000, 0, s * fx + c * 4000])
    for name, sign in (("Body1", 1), ("Body2", -1)):
        speeds = np.array([y[name + "_v" + axis] for axis in "xyz"])
        assert_allclose((speeds[:, 1] - speeds[:, 0]) / .001,
                        sign * force / 20, atol=1e-10)


def imported_road(tmp_path, obj):
    path = tmp_path / "road.obj"
    path.write_text(obj)
    data = circuit("Body1", "MagicFormulaTire3D1", "Body2", "Fixed1", wires=[
        ("Body1.frame_a", "MagicFormulaTire3D1.frame_b"), ("Body2.frame_a",
                                                           "MagicFormulaTire3D1.frame_a"),
        ("Body2.frame_a", "Fixed1.frame_b"),
    ])
    road = data["blocks"][2]
    road["mesh"] = "./road.obj"
    road["parameters"]["shape"] = 3
    parts, _ = physical_parts(data, meshes={road["mesh"]: load_mesh(path)})
    return parts


def test_imported_road_follows_a_crest_and_the_actual_triangle_edges(tmp_path):
    # Two grades meet at X = 0. The normal varies continuously at the seam.
    parts = imported_road(
        tmp_path, "v -2 0 0\nv 0 0.5 2\nv 0 0.5 -2\nv 2 0 0\nf 1 2 3\nf 2 4 3\n")
    for x in (-1e-7, 0., 1e-7):
        parts[0]["initial"].update(x=x, z=.78, vx=20.)
        y = MultibodySystem(parts, 0).sample()
        assert_allclose(y["MagicFormulaTire3D1_fz"], 4000., atol=.01)
    parts[0]["initial"].update(x=1., y=1.6, z=.5)
    y = MultibodySystem(parts, 0).sample()
    assert y["MagicFormulaTire3D1_gap"] > 0 and y["MagicFormulaTire3D1_fz"] == 0


def test_slope_moves_the_patch_across_both_edges_of_a_ramp(tmp_path):
    parts = imported_road(
        tmp_path, "v 0 0 0\nv 4 1 0\nv 4 1 -3\nv 0 0 -3\nf 1 2 3\nf 1 3 4\n")
    # The point directly under the hub is outside at entry and inside at
    # exit. Its projection along the surface normal gives the opposite.
    for x, fz in [(-.05, 4000.), (3.95, 0.)]:
        parts[0]["initial"].update(x=x, y=1., z=.25 * x + .28 * hypot(1, .25))
        y = MultibodySystem(parts, 0).sample()
        assert_allclose(y["MagicFormulaTire3D1_fz"], fz)
        if not fz:
            assert_allclose(
                y["MagicFormulaTire3D1_gap"], .28 / hypot(4, 1) - .05)


def test_flat_import_does_not_fill_a_gap_between_two_road_sections(tmp_path):
    parts = imported_road(tmp_path, "v -3 0 0\nv -1 0 2\nv -1 0 -2\nf 1 2 3\n"
                                    "v 3 0 0\nv 1 0 2\nv 1 0 -2\nf 4 5 6\n")
    parts[0]["initial"].update(x=0., z=.28)
    y = MultibodySystem(parts, 0).sample()
    assert_allclose([y["MagicFormulaTire3D1_fz"],
                    y["MagicFormulaTire3D1_gap"]], [0., 1.])


def test_connected_tire_rejects_same_frame_and_sphere():
    hub = part("Body", 1)
    tire = part("MagicFormulaTire3D", 1, name="Wheel", parent=1)
    with pytest.raises(ValueError, match="Wheel"):
        MultibodySystem([hub, tire], 0)
    tire["pins"]["frame_a"] = 2
    with pytest.raises(ValueError, match="Wheel"):
        MultibodySystem([hub, tire, part("Body", 2, name="Ball", shape=2)], 0)


@pytest.mark.parametrize("z,vz,fz", [(.31, -10., 0.), (.28, 3., 0.), (.28, -1., 5500.)])
def test_contact_gives_no_tension_and_no_traction_in_air(z, vz, fz):
    y = wheel(dict(z=1 + z, vz=vz, vx=10., vy=.5, wy=45.), groundZ=1).sample()
    assert_allclose(y["Wheel_gap"], z - .3)
    assert_allclose(y["Wheel_fz"], fz)
    if not fz:
        assert_allclose([y["Wheel_" + key]
                        for key in ("fx", "fy", "mx", "my", "mz")], 0.)


def test_vertical_rebound_refreshes_the_spring_force_at_each_stage():
    # The 20 kg wheel rebounds at sqrt(k/m) = 100 rad/s until it loses contact.
    model = wheel({}, c=0)
    y = run(model, steps=20, h=.0005)
    assert_allclose(y["Body_z"], .3 - .02 * cos(1.), atol=2e-9, rtol=0)
    assert_allclose(y["Body_vz"], 2 * sin(1.), atol=2e-7, rtol=0)
    y = run(model, steps=10, h=.001)
    assert y["Wheel_gap"] > 0 and y["Wheel_fz"] == 0
    assert_allclose(run(model, steps=10, h=.001)["Body_vz"], y["Body_vz"])


@pytest.mark.parametrize("v,w,slip", [(0., 0., 0.), (14., 50., 0.), (14., 0., -1.),
                                      (-14., 0., 1.), (14., 55., .1), (0., -80., -1.5)])
def test_longitudinal_slip_and_reaction_about_loaded_radius(v, w, slip):
    # The wheel can be anywhere in a revolution without changing its heading.
    y = wheel(dict(vx=v, wy=w, qw=.6, qy=.8)).sample()
    x = 10 * slip
    fx = 4000 * sin(1.9 * atan(x - .97 * (x - atan(x))))
    torque = -.28 * (fx + .012 * 4000 * tanh(.28 * w))
    assert_allclose([y["Wheel_slip"], y["Wheel_fx"], y["Wheel_my"]], [
                    slip, fx, torque], atol=3e-11)
    assert v * y["Wheel_fx"] + w * y["Wheel_my"] <= 1e-10


def test_combined_slip_limited_by_friction_ellipse():
    y = wheel(dict(vx=10., vy=2., wy=42.), D=.8, Dy=1.2).sample()
    assert_allclose(hypot(y["Wheel_fx"] / .8, y["Wheel_fy"] / 1.2), 4000.)
    assert_allclose(y["Wheel_alpha"], atan2(2., 10.))
    assert y["Wheel_fx"] > 0 > y["Wheel_fy"]
    assert_allclose(y["Wheel_mx"], .28 * y["Wheel_fy"])
    assert_allclose(y["Wheel_mz"], -.045 * tanh(10.) * y["Wheel_fy"])


def test_camber_shifts_the_patch_and_affects_the_normal_load():
    gamma = .1
    z = .3 * cos(gamma) - .02
    y = wheel(dict(z=z, qw=cos(gamma / 2), qx=sin(gamma / 2))).sample()
    assert_allclose([y["Wheel_camber"], y["Wheel_fz"]], [gamma, 4000.])
    assert_allclose(y["Wheel_mx"], 4000 * z * sin(gamma) / cos(gamma))


def test_steered_tire_load_reaches_hub_and_sensor_in_world_axes(tmp_path):
    data = circuit("MagicFormulaTire3D1", "MBS1", "Body1", wires=[
        ("MagicFormulaTire3D1.frame_b", "MBS1.p"), ("MBS1.n", "Body1.frame_a"),
    ])
    tire, _, body = data["blocks"]
    data["settings"].update(gravity=0., time_step=.001,
                            end_time=.001, solver="euler")
    body["parameters"].update(
        m=20., r_CM_x=0, r_CM_y=0, r_CM_z=0, I_11=1, I_22=1, I_33=1)
    # Yaw by 90 degrees. The wheel heads towards world +Y and spins about -X.
    body["initial"] = dict(z=.28, qw=1., qz=1., vx=-1., vy=10., wx=-40.)
    tire["controller"] = {"read": ["slip", "fx", "fy", "fz", "mx", "my", "mz"]}
    _, y = simulate(tmp_path, data)
    keys = ("fx", "fy", "fz", "mx", "my", "mz")
    fx, fy, fz, mx, my, mz = (
        y["MagicFormulaTire3D1_" + key][0] for key in keys)
    assert_allclose(y["MagicFormulaTire3D1_slip"][0], .12)
    world_wrench = np.array([-fy, fx, fz, -my, mx, mz])
    assert np.all(abs(world_wrench) > .1)
    assert_allclose([y["MBS1_" + key][0]
                    for key in ("fx", "fy", "fz", "tx", "ty", "tz")], world_wrench)
    speeds = np.array([y["Body1_" + key]
                      for key in ("vx", "vy", "vz", "wx", "wy", "wz")])
    assert_allclose((speeds[:, 1] - speeds[:, 0]) / .001,
                    world_wrench / [20., 20., 20., 1., 1., 1.])


def test_road_body_and_sensor_receive_the_reaction_at_the_road_origin(tmp_path):
    data = circuit("MagicFormulaTire3D1", "MBS1", "Body1", "Body2", wires=[
        ("MagicFormulaTire3D1.frame_b", "Body1.frame_a"),
        ("Body2.frame_a", "MBS1.p"), ("MBS1.n", "MagicFormulaTire3D1.frame_a"),
    ])
    data["settings"].update(gravity=0., time_step=.001,
                            end_time=.001, solver="euler")
    _, _, hub, road = data["blocks"]
    for body, mass in ((hub, 20.), (road, 100.)):
        body["parameters"].update(
            m=mass, r_CM_x=0, r_CM_y=0, r_CM_z=0, I_11=1, I_22=1, I_33=1)
    road["parameters"].update(lengthX=4., lengthY=3., lengthZ=.2)
    road["initial"] = dict(x=4., y=-3., z=1.5)
    hub["initial"] = dict(x=6., y=-2., z=1.98, vx=10., vy=1., wy=40.)
    _, y = simulate(tmp_path, data)
    wrench = np.array([y["MagicFormulaTire3D1_" + key][0]
                      for key in ("fx", "fy", "fz", "mx", "my", "mz")])
    assert_allclose(wrench[2], 4000.)
    assert np.all(abs(wrench) > .1)
    reaction = -wrench
    reaction[3:] -= np.cross([2., 1., .48], wrench[:3])
    # The sensor's positive direction runs from the road to the tire.
    assert_allclose([y["MBS1_" + key][0]
                    for key in ("fx", "fy", "fz", "tx", "ty", "tz")], -reaction)
    for body, expected, mass in (("Body1", wrench, 20.), ("Body2", reaction, 100.)):
        speeds = np.array([y[body + "_" + key]
                          for key in ("vx", "vy", "vz", "wx", "wy", "wz")])
        assert_allclose((speeds[:, 1] - speeds[:, 0]) / .001,
                        expected / [mass, mass, mass, 1., 1., 1.])
