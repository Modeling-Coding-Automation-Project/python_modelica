"""The excavator opens as a self-contained project with one FBX per part."""

from collections import Counter
from pathlib import Path

import numpy as np

from src.python_modelica import ProjectStore, meshes
from src.python_modelica.app import _load_example, create_mechanism_app
from src.python_modelica.blocks.electrical import physical_blocks
from tests import ROOT


def test_bucket_rod_stays_inside_barrel_at_full_extension():
    blocks = {b["name"]: b for b in physical_blocks(
        _load_example("excavator"))}
    slide = blocks["Bucket.Drive.Slide"]["parameters"]
    axis = np.array([slide["n" + a] for a in "xyz"])
    closed = blocks["Bucket.Drive.ClosedLength"]["parameters"]
    stroke = blocks["Bucket.Drive.Cylinder"]["parameters"]["strokeLength"]
    separation = np.linalg.norm([closed["offset_" + a]
                                for a in "xyz"]) + stroke

    # Both meshes are expressed relative to their respective mounting pins.
    def extent(part):
        path = ROOT / "src/python_modelica/examples" / blocks[part]["mesh"]
        return meshes.load_mesh(path).positions @ axis

    assert extent("Bucket.Bucket_Cylinder").max() - \
        extent("Bucket.Bucket_Rod").min() > separation


def test_excavator_copies_all_parts_and_reuses_decoded_geometry(tmp_path, monkeypatch):
    example = _load_example("excavator")
    directory = Path("Excavator_3D_model/FBX")
    exports = ROOT / "src/python_modelica/examples" / directory
    parts = {directory / f.name for f in exports.glob("*.fbx")}
    assert len(parts) == 20
    assert {b["mesh"] for b in meshes.mesh_blocks(example)} == {
        f"./{p.as_posix()}" for p in parts}

    store = ProjectStore(tmp_path)
    store.create("", "dig", example)
    folder = tmp_path / "dig"
    assert {p.relative_to(folder) for p in (
        folder / directory.parent).rglob("*") if p.is_file()} == parts
    for part in parts:
        assert (folder / part).read_bytes() == (exports / part.name).read_bytes()

    # Both track assemblies use the same saved library, with independent joints.
    assert (folder / "RollerDrive/diagram.json").is_file()
    assert store.load("dig")["diagram"] == example
    # The viewer describes the bodies, then downloads the 20 imported meshes separately.
    # Only the first pass should parse the project files.
    imports = Counter()
    original = meshes._import

    def record(path, material):
        imports[path] += 1
        return original(path, material)

    monkeypatch.setattr(meshes, "_import", record)
    viewer = create_mechanism_app(store, build=False).test_client()
    scene = viewer.get("/api/mechanism?path=dig").get_json()
    rollers = {
        f"Chassis.Rollers_{side}.Roller{i}" for side in "LR" for i in range(1, 6)}
    assert {b["name"] for b in scene["bodies"] if not b["visible"]} == rollers
    assert {b["name"]
            for b in scene["bodies"] if b["shape"] == "cylinder"} == rollers
    contacts = {scene["bodies"][proxy["body"]]["name"]
                for proxy in scene["proxies"]}
    # Roller loads come from hub tires. Only the bucket uses solid contact proxies.
    assert contacts == {"Bucket.Bucket", "Ground.Floor"}
    urls = [b["mesh"] for b in scene["bodies"] if b["shape"] == "import"]
    assert len(set(urls)) == 20
    for url in urls:
        response = viewer.get(url)
        assert response.status_code == 200
        assert len(response.data) == int(response.headers["X-Mesh-Bytes"]) > 0
    assert imports == Counter(folder / part for part in parts)
