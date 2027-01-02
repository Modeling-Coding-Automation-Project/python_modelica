"""Rotor diameter is a property of the connected geometry on the rotating side."""

import math

import pytest

from src.python_modelica.blocks.physical import physical_parts
from src.python_modelica.meshes import project_meshes
from tests.support.circuits import circuit


def test_empty_shaft_ignores_base_and_other_joints():
    data = circuit("PropellerForce1", "Body1", "Revolute1", "Body2", wires=[
        ("PropellerForce1.frame_a", "Body1.frame_a"),
        ("PropellerForce1.frame_b", "Revolute1.frame_a"),
        ("Revolute1.frame_b", "Body2.frame_a"),
    ])
    parts, _ = physical_parts(data)
    assert parts[0]["diameter"] == 0


@pytest.mark.parametrize("shape", [0, 1, 2])
def test_primitive_span_excludes_axial_dimension(shape):
    data = circuit("PropellerForce1", "Body1", wires=[
                   ("PropellerForce1.frame_b", "Body1.frame_a")])
    prop, body = data["blocks"]
    prop["parameters"].update(nz=-2)
    body["parameters"].update(shape=shape, lengthX=.25, lengthY=.2, lengthZ=.5)
    parts, _ = physical_parts(data)
    assert parts[0]["diameter"] == .25


@pytest.mark.parametrize("shape", [1, 2])
def test_circular_span_stays_constant_about_an_oblique_axis(shape):
    data = circuit("PropellerForce1", "Body1", wires=[
                   ("PropellerForce1.frame_b", "Body1.frame_a")])
    prop, body = data["blocks"]
    prop["parameters"].update(nx=1, ny=2, nz=3)
    body["parameters"].update(shape=shape, lengthX=.4,
                              lengthY=.4, lengthZ=.01 if shape == 1 else .4)
    parts, _ = physical_parts(data)
    assert parts[0]["diameter"] == pytest.approx(.4)


@pytest.mark.parametrize("a, b, sign", [("a", "b", 1), ("b", "a", -1)])
def test_offset_import_measured_about_hub_after_rigid_transforms(tmp_path, a, b, sign):
    data = circuit("PropellerForce1", "FixedTranslation1", "FixedRotation1", "Body1", wires=[
        ("PropellerForce1.frame_b", f"FixedTranslation1.frame_{a}"),
        (f"FixedTranslation1.frame_{b}", f"FixedRotation1.frame_{a}"),
        (f"FixedRotation1.frame_{b}", "Body1.frame_a"),
    ])
    _, translation, rotation, body = data["blocks"]
    translation["parameters"].update(
        offset_x=sign, offset_y=2 * sign, offset_z=3 * sign)
    rotation["parameters"].update(ny=1, nz=0, angle=sign * math.pi / 2)
    body["parameters"]["shape"] = 3
    body["mesh"] = "./blade.obj"
    # The tip (10, -2, 3) in body coordinates maps to (4, 0, -7) at
    # the hub. The large axial displacement must not inflate its radius.
    (tmp_path / "blade.obj").write_text("v 10 3 2\nv 10 -1 1\nv -20 0 2\nf 1 2 3\n")
    parts, _ = physical_parts(data, meshes=project_meshes(data, tmp_path))
    assert parts[0]["diameter"] == 8.
