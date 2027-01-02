"""Infer a propeller's diameter once from the geometry rigidly attached to its hub."""

from collections import defaultdict

import numpy as np

from ..simulations.spatial import _axis_angle, _basis, _rotation, _unit
from .gas import FRAME_INPUTS
from .multibody import RIGID_LINKS


def _axis(part):
    return _unit(np.array([part["parameters"]["n" + a] for a in "xyz"]), part["name"])


def _span(body, hub, axis, meshes):
    plane = _basis(axis)
    if "mesh" not in body:
        # A primitive is specified by nominal lengths/diameters. Its local
        # origin is a corner of the bounding box, not the centre of the disk.
        params = body["parameters"]
        projected = plane * [params["length" + a] for a in "XYZ"]
        # The largest singular value gives the major diameter of a
        # projected ellipse or ellipsoid even for an oblique shaft.
        if params["shape"] == 2:
            return float(np.linalg.norm(projected, ord=2))
        if params["shape"] == 1:
            disk = np.linalg.norm(projected[:, :2], ord=2)
            return float(max(disk, np.linalg.norm(projected[:, 2])))
        return float(np.linalg.norm(projected, axis=0).max())

    # The mesh origin, like the hub, can be anywhere in the assembly. Use
    # actual blade tips rather than the contact proxy or axis-aligned bounds.
    xyz = meshes[body["mesh"]].positions
    radius_squared = 0.
    for start in range(0, len(xyz), 65536):
        xy = (xyz[start:start + 65536] - hub) @ plane.T
        radius_squared = max(
            radius_squared, np.einsum("ij,ij->i", xy, xy).max())
    # Discard digits beyond the precision of the float32 mesh coordinates.
    return float(f"{2 * np.sqrt(radius_squared):.7g}")


def diameter(part, parts, meshes):
    """Largest attached blade span in metres, or zero for an empty shaft."""
    bodies = defaultdict(list)
    links = defaultdict(list)
    for other in parts:
        kind, pins = other["type"], other["pins"]
        if kind == "Body":
            bodies[pins["frame_a"]].append(other)
        elif kind in RIGID_LINKS:
            a, b = pins["frame_a"], pins["frame_b"]
            links[a].append((b, other, 1))
            links[b].append((a, other, -1))

    # Carry the shaft origin and direction in each visited frame. Never
    # cross another joint, a contact, or the shaft's stationary side.
    seen = {part["pins"]["frame_a"]}
    pending = [(part["pins"]["frame_b"], np.zeros(3), _axis(part))]
    result = 0.
    while pending:
        node, hub, axis = pending.pop()
        if node in seen:
            continue
        seen.add(node)
        for body in bodies[node]:
            result = max(result, _span(body, hub, axis, meshes))
        for target, link, sign in links[node]:
            if target in seen:
                continue
            params = link["parameters"]
            if link["type"] in FRAME_INPUTS:
                pending.append((target, hub, axis))
            elif link["type"] == "FixedTranslation":
                shift = np.array([params["offset_" + a] for a in "xyz"])
                pending.append((target, hub - sign * shift, axis))
            else:
                rotation = _rotation(_axis_angle(
                    _axis(link), -sign * params["angle"]))
                pending.append((target, rotation @ hub, rotation @ axis))
    return result
