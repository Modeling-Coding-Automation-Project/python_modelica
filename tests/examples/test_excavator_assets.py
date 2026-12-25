"""The excavator opens as a self-contained project with one FBX per part."""

from collections import Counter
from pathlib import Path

from src.python_modelica import ProjectStore, meshes
from src.python_modelica.app import _load_example, create_mechanism_app
from tests import ROOT


def test_excavator_copies_all_parts_and_reuses_decoded_geometry(tmp_path, monkeypatch):
    example = _load_example("excavator")
    directory = Path("Excavator_3D_model/FBX")
    exports = ROOT / "src/python_modelica/examples" / directory
    parts = {directory / f.name for f in exports.glob("*.fbx")}
    assert len(parts) == 20
    assert {b["mesh"] for b in meshes.mesh_blocks(example)} == {f"./{p.as_posix()}" for p in parts}

    store = ProjectStore(tmp_path)
    store.create("", "dig", example)
    folder = tmp_path / "dig"
    assert {p.relative_to(folder) for p in (folder / directory.parent).rglob("*") if p.is_file()} == parts
    for part in parts:
        assert (folder / part).read_bytes() == (exports / part.name).read_bytes()

    # The viewer describes all 20 bodies, then downloads their vertices separately.
    # Only the first pass should parse the project files.
    imports = Counter()
    original = meshes._import

    def record(path, material):
        imports[path] += 1
        return original(path, material)

    monkeypatch.setattr(meshes, "_import", record)
    viewer = create_mechanism_app(store, build=False).test_client()
    scene = viewer.get("/api/mechanism?path=dig").get_json()
    urls = [b["mesh"] for b in scene["bodies"] if b["shape"] == "import"]
    assert len(set(urls)) == 20
    for url in urls:
        response = viewer.get(url)
        assert response.status_code == 200
        assert len(response.data) == int(response.headers["X-Mesh-Bytes"]) > 0
    assert imports == Counter(folder / part for part in parts)
