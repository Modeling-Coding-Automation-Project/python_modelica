"""Body file boundaries, SI conversion and mesh transport to the 3D viewer."""

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica.app import create_mechanism_app
from src.python_modelica.blocks.electrical import validate_diagram
from src.python_modelica.meshes import load_mesh
from src.python_modelica.projects import ProjectStore
from src.python_modelica.simulations.runner import project_signature
from tests import ROOT
from tests.support.circuits import circuit


@pytest.mark.parametrize("ext", ["obj", "stl", "fbx", "glb"])
def test_exports_use_metres_z_up_and_local_mount_origins(ext):
    folder = ROOT / "src/python_modelica/examples/Quadcopter_3D_model/Exports"
    for name in ("Body", "Prop_FL_CW", "Prop_FR_CCW", "Prop_RL_CCW", "Prop_RR_CW"):
        mesh = load_mesh(folder / f"{name}.{ext}")
        rows = np.frombuffer(mesh.vertices, dtype="<f4").reshape(-1, 9)
        assert len(rows) % 3 == 0 and len(rows) > 3000
        assert np.isfinite(rows).all()
        assert_allclose(np.ptp(rows[:, :3], axis=0), mesh.size, atol=1e-7)
        assert len(mesh.points) <= 128
        if name == "Body":
            assert_allclose(mesh.size, [.186735, .186735, .0694], atol=1.1e-6)
            assert_allclose(mesh.center, [0, 0, .0347], atol=1e-6)
            assert np.min(np.asarray(mesh.points)[:, 2]) == 0
            if ext == "stl":
                assert np.all(rows[:, 6:] == -1)
            else:
                assert np.ptp(rows[:, 6]) > .5
        else:
            # The shaft passes through the local origin. The bounding box
            # extends from -4 to +7.5 mm along it. OBJ rounds vertices to µm.
            assert_allclose(mesh.center, [0, 0, .00175], atol=1e-6)
            assert_allclose(np.linalg.norm(mesh.positions[:, :2], axis=1).max(), .0735, atol=1e-6)


def imported(name):
    diagram = circuit("Body1")
    body, = diagram["blocks"]
    body["parameters"]["shape"] = 3
    body["mesh"] = name
    return diagram


@pytest.mark.parametrize("name", [None, 9, "", "model.gltf", "../bad.obj", r"X:\bad.fbx",
                                  "/a.stl", r"models\..\bad.glb", "./a:/bad.obj", "sub//a.fbx"])
def test_reject_invalid_asset_references(name):
    with pytest.raises(ValueError):
        validate_diagram(imported(name))


def test_import_update_and_save_as(tmp_path):
    store = ProjectStore(tmp_path)
    saved = store.create("", "model", circuit("Body1"))
    folder = tmp_path / "model"
    obj = folder / "形状/板.obj"
    obj.parent.mkdir()
    tri = "mtllib 板.mtl\nv 0 0 0\nv 2 0 0\nv 0 1 0\nusemtl Blue\nf 1 2 3\n"
    obj.write_text(tri, encoding="utf-8")
    obj.with_suffix(".mtl").write_text("newmtl Blue\nKd 0 0 1\n")
    saved = store.save("model", imported("./形状/板.obj"), saved["revision"])
    assert saved["diagram"]["blocks"][0]["parameters"]["lengthX"] == 2
    assert store.load("model") == saved
    client = create_mechanism_app(store, build=False).test_client()
    before = client.get("/api/mechanism").json
    body, = before["bodies"]
    assert body["shape"] == "import"
    assert body["centerOffset"] == [1, 0, .5]
    response = client.get(body["mesh"])
    assert response.mimetype == "application/octet-stream"
    assert_allclose(np.frombuffer(response.data, dtype="<f4").reshape(-1, 9)[:, 6:], [[0, 0, 1]] * 3)
    signature = project_signature(folder)
    obj.write_text(tri.replace("v 2 0 0", "v 3.5 0 0"), encoding="utf-8")
    after = client.get("/api/mechanism", query_string={"revision": before["revision"]}).json
    assert after["bodies"][0]["size"][0] == 3.5
    assert after["bodies"][0]["mesh"] != body["mesh"]
    assert project_signature(folder) != signature
    copy = store.create("", "copy", saved["diagram"], source_path="model")
    assert copy["diagram"]["blocks"][0]["parameters"]["lengthX"] == 3.5
    for file in obj.parent.iterdir():
        assert (tmp_path / "copy/形状" / file.name).read_bytes() == file.read_bytes()


def test_failed_mesh_save_preserves_previous_revision(tmp_path):
    store = ProjectStore(tmp_path)
    saved = store.create("", "demo", circuit("Body1"))
    folder = tmp_path / "demo"
    outside = tmp_path / "elsewhere.obj"
    outside.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
    (folder / "link.obj").symlink_to(outside)
    (folder / "linked").symlink_to(tmp_path, target_is_directory=True)
    (folder / "bad.glb").write_text("{}")
    for name in ("missing.fbx", "bad.glb", "link.obj", "linked/elsewhere.obj"):
        with pytest.raises(ValueError):
            store.save("demo", imported(name), saved["revision"])
        assert store.load("demo") == saved
    with pytest.raises(ValueError):
        store.create("", "missing", imported("./missing.fbx"))
    assert not (tmp_path / "missing").exists()
