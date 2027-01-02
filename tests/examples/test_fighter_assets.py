"""Check the fighter's FBX assembly in its body frame, independent of the initial attitude."""

import numpy as np
from numpy.testing import assert_allclose
from scipy.spatial.transform import Rotation

from src.python_modelica import ProjectStore
from src.python_modelica.app import _load_example, create_mechanism_app
from src.python_modelica.blocks.electrical import physical_blocks
from src.python_modelica.meshes import load_mesh
from tests import ROOT


def test_fighter_copies_and_assembles_local_parts_about_the_mass_center(tmp_path):
    diagram = _load_example("fighter")
    store = ProjectStore(tmp_path)
    store.create("", "jet", diagram)
    folder = tmp_path / "jet"
    examples = ROOT / "src/python_modelica/examples"
    blocks = {b["name"]: b for b in physical_blocks(diagram)}
    parts = {name: b for name, b in blocks.items() if "mesh" in b}
    assets = {f"./{f.relative_to(examples).as_posix()}"
              for f in (examples / "Fighter_3D_model/Exports").glob("*.fbx")}
    assert len(assets) == len(parts) == 40
    assert {b["mesh"] for b in parts.values()} == assets
    for asset in assets:
        assert (folder / asset).read_bytes() == (examples / asset).read_bytes()

    viewer = create_mechanism_app(store, build=False).test_client()
    scene = viewer.get("/api/mechanism?path=jet").get_json()
    bodies = {b["name"]: b for b in scene["bodies"] if b["shape"] == "import"}
    assert bodies.keys() == parts.keys()
    assert len({b["mesh"] for b in bodies.values()}) == 40
    fuselage = bodies["Airframe"]
    attitude = Rotation.from_quat(np.roll(fuselage["quaternion"], -1))
    positions = {}
    mass, first, inertia = 0., np.zeros(3), np.zeros((3, 3))
    vertices = []
    for name, part in parts.items():
        body = bodies[name]
        # Each servo owns its hinge's initial angle, including the tail trim.
        relative = attitude.inv() * \
            Rotation.from_quat(np.roll(body["quaternion"], -1))
        expected = np.zeros(3)
        if name + "_Hinge" in blocks:
            axis = np.array(
                [blocks[name + "_Hinge"]["parameters"]["n" + a] for a in "xyz"])
            angle = blocks[name + "_Drive"].get("initial", {}).get("phi", 0.)
            expected = angle * axis / np.linalg.norm(axis)
        assert_allclose(relative.as_rotvec(), expected,
                        atol=1e-12, err_msg=name)
        # Landing gear and its open doors are hidden while the closed covers remain visible.
        index = int(part["mesh"].split("/")[-1][:2])
        assert body["visible"] == (index not in range(27, 37))
        origin = attitude.inv().apply(np.subtract(
            body["position"], fuselage["position"]))
        positions[index] = origin
        if body["visible"]:
            # Measure the aircraft with the control surfaces in neutral.
            vertices.append(
                origin + load_mesh(folder / part["mesh"]).positions)
        p = part["parameters"]
        center = origin + relative.apply([p[f"r_CM_{a}"] for a in "xyz"])
        mass += p["m"]
        first += p["m"] * center
        tensor = np.array([[p["I_11"], p["I_21"], p["I_31"]],
                           [p["I_21"], p["I_22"], p["I_32"]],
                           [p["I_31"], p["I_32"], p["I_33"]]])
        rotation = relative.as_matrix()
        inertia += rotation @ tensor @ rotation.T
        inertia += p["m"] * ((center @ center) *
                             np.eye(3) - np.outer(center, center))

    # Forward is +X, port is +Y, up is +Z. The span and length include the tail.
    assert positions[2][0] > 0 > positions[24][0]
    assert positions[3][1] > 0 > positions[4][1]
    assert positions[17][2] > 0 > positions[19][2]
    assert_allclose(np.ptp(np.vstack(vertices), axis=0)
                    [:2], [15.534, 10.7], atol=1e-4)
    assert_allclose(mass, 16_000, rtol=1e-12)
    # The nominal centre and principal moments are specified at neutral.
    # Trimming the two 1 g tails shifts the centre by ~1e-11 m and Ixz by ~1e-6 kg m².
    assert_allclose(first / mass, 0, atol=1e-9)
    assert_allclose(inertia, np.diag(
        [35_000, 180_000, 205_000]), rtol=0, atol=1e-5)
