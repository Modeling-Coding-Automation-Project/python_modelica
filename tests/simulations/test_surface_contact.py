"""Finite, nonconvex contact surfaces on imported Body blocks."""

import math

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.blocks.physical import physical_parts
from src.python_modelica.meshes import load_mesh
from src.python_modelica.projects import ProjectStore
from src.python_modelica.simulations import runner
from src.python_modelica.simulations.multibody import MultibodySystem
from tests.simulations.test_contact import pair


# Y-up OBJ. The two faces share a diagonal but have opposite winding.
DECK = "v -2 0 2\nv 2 0 2\nv 2 0 -2\nv -2 0 -2\nf 1 2 3\nf 1 4 3\n"
WALL = "v 0 -2 2\nv 0 -2 -2\nv 0 2 -2\nv 0 2 2\nf 1 2 3\nf 1 4 3\n"
SLOT = ("v -3 0 2\nv -1 0 2\nv -1 0 -2\nv -3 0 -2\nf 1 2 3\nf 1 3 4\n"
        "v 1 0 2\nv 3 0 2\nv 3 0 -2\nv 1 0 -2\nf 5 6 7\nf 5 7 8\n")
TETRAHEDRON = ("v 3 1 0\nv 3 1.5 0.25\nv 3.5 1.5 0\nv 3 1.5 -0.25\n"
               "f 1 2 3\nf 1 3 4\nf 1 4 2\nf 2 3 4\n")


def surface_model(tmp_path, *, mode=1, obj=DECK, shape=2, reverse=False, initial=None, ground=None,
                  partner=None, other_mode=2, size=(1., 1., 1.)):
    data = pair(shape, "Body2")
    body, floor, _ = data["blocks"]
    body["initial"] = initial or dict(x=-.4, y=-.5, z=-.1)
    body["parameters"].update(zip(("lengthX", "lengthY", "lengthZ"), size))
    floor["initial"] = ground or {}
    meshes = {}
    for block, source, choice in [(floor, obj, mode), (body, partner, other_mode)]:
        if source is None:
            continue
        path = tmp_path / f"{block['name']}_{hash(source)}.obj"
        path.write_text(source)
        block["mesh"] = "./" + path.name
        block["parameters"].update(shape=3, contactShape=choice)
        meshes[block["mesh"]] = load_mesh(path)
    if reverse:
        for wire in data["connections"]:
            wire["to"]["pin"] = "frame_b" if wire["to"]["pin"] == "frame_a" else "frame_a"
    parts, _ = physical_parts(data, meshes=meshes)
    return MultibodySystem(parts, 0.)


def result(system):
    row = system.sample()
    return [row["ContactForce1_" + key] for key in ("gap", "fn", "fx", "fy", "fz")]


@pytest.mark.parametrize("mode", [1, 2])
def test_slot_is_open_only_when_actual_faces_are_used(tmp_path, mode):
    assert result(surface_model(tmp_path, obj=SLOT, mode=0))[1] > 0
    gap, *forces = result(surface_model(tmp_path, obj=SLOT, mode=mode))
    assert_allclose(gap, math.hypot(.9, .4) - .5)
    assert_allclose(forces, 0.)


@pytest.mark.parametrize("mode", [1, 2])
@pytest.mark.parametrize("shape,count", [(0, 4), (1, 4), (2, 1)])
def test_no_extra_spring_or_side_load_at_a_diagonal(tmp_path, shape, count, mode):
    for x in (-.4, -.5, -.6):
        model = surface_model(tmp_path, mode=mode,
                              shape=shape, initial=dict(x=x, y=-.5, z=-.1))
        assert_allclose(
            result(model), [-.1, 1000 * count, 0, 0, 1000 * count], atol=1e-10)
        model.step(.0001, "euler", {})
        assert_allclose([model.sample()["Body1_w" + k]
                        for k in "xyz"], 0., atol=1e-12)


def test_only_triangle_mesh_has_back_faces_and_walls(tmp_path):
    underside = dict(x=-.4, y=-.5, z=-.9)
    assert result(surface_model(tmp_path, initial=underside))[1] == 0.
    assert_allclose(result(surface_model(tmp_path, mode=2, initial=underside)),
                    [-.1, 1000, 0, 0, -1000], atol=1e-10)
    with pytest.raises(ValueError, match="Body2"):
        surface_model(tmp_path, obj=WALL)
    for side in (-1, 1):
        wall = surface_model(tmp_path, obj=WALL, mode=2,
                             initial=dict(x=.4 * side - .5, y=-.5, z=-.5))
        assert_allclose(
            result(wall), [-.1, 1000, 1000 * side, 0, 0], atol=1e-10)


def test_sphere_can_touch_two_perpendicular_faces_at_once(tmp_path):
    corner = DECK + WALL.split("f ")[0] + "f 5 6 7\nf 5 8 7\n"
    model = surface_model(tmp_path, obj=corner, mode=2,
                          initial=dict(x=-.1, y=-.5, z=-.1))
    assert_allclose(result(model), [-.1, 2000, 1000, 0, 1000], atol=1e-10)


def test_banked_road_uses_upward_face_normal_and_preserves_winding_independence(tmp_path):
    ramp = "v -2 -1 2\nv 2 1 2\nv 2 1 -2\nv -2 -1 -2\nf 1 2 3\nf 1 4 3\n"
    normal = np.array([-1., 0., 2.]) / math.sqrt(5.)
    for y in (-1., 1.):
        x, _, z = .4 * normal - .5
        model = surface_model(tmp_path, obj=ramp,
                              initial=dict(x=x, y=y - .5, z=z))
        assert_allclose(
            result(model), [-.1, 1000., *(1000 * normal)], atol=1e-10)


def test_convex_import_keeps_its_file_offset_against_a_mesh(tmp_path):
    model = surface_model(tmp_path, partner=TETRAHEDRON,
                          other_mode=0, initial=dict(x=-3., z=-1.1))
    assert_allclose(result(model), [-.1, 1000., 0, 0, 1000], atol=1e-10)


def test_tiny_triangle_supports_box_without_any_corner_inside(tmp_path):
    obj = "v 0 0 0\nv 0.1 0 0\nv 0 0 -0.1\nf 1 2 3\n"
    model = surface_model(tmp_path, shape=0, obj=obj)
    gap, load, fx, fy, fz = result(model)
    assert_allclose([gap, fx, fy, fz], [-.1, 0, 0, load], atol=1e-9)
    assert load > 0


def test_crossing_triangle_meshes_use_actual_faces(tmp_path):
    fin = "v 0 0 -0.1\nv 0 0 0.1\nv 0 1 0\nf 1 2 3\n"
    params = dict(partner=fin, initial=dict(z=-.1))
    assert_allclose(result(surface_model(tmp_path, **params)),
                    [-.1, 2000, 0, 0, 2000], atol=1e-10)
    assert result(surface_model(tmp_path, obj=SLOT, **params))[1] == 0


def test_generated_model_rotated_moving_road_reacts_on_both_frames(tmp_path):
    store = ProjectStore(tmp_path)
    saved = store.create("", "drop", pair())
    (tmp_path / "drop/deck.obj").write_text(DECK)
    data = pair(2, "Body2")
    data["settings"].update(gravity=0., time_step=.001,
                            end_time=.001, solver="euler")
    ball, floor, _ = data["blocks"]
    angle = .42
    normal = np.array([0., -math.sin(angle), math.cos(angle)])
    offset = np.array([2., -1., 3.])
    x, y, z = (offset + .4 * normal - .5).tolist()
    ball["initial"] = dict(x=x, y=y, z=z, vx=.25)
    floor["mesh"] = "./deck.obj"
    floor["parameters"].update(
        shape=3, contactShape=1, r_CM_x=0., r_CM_y=0., r_CM_z=0.)
    floor["initial"] = dict(
        x=2., y=-1., z=3., qw=math.cos(angle / 2), qx=math.sin(angle / 2), vx=.25)
    store.save("drop", data, saved["revision"])
    values = runner.run(tmp_path / "drop").variables
    assert_allclose(values["ContactForce1_gap"][0], -.1)
    for name, sign in (("Body1", 1), ("Body2", -1)):
        v = np.array([values[name + "_v" + axis] for axis in "xyz"])
        assert_allclose(v[:, 1] - v[:, 0], sign * normal, atol=1e-10)
