"""Body file boundaries, SI conversion and mesh transport to the 3D viewer."""

from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
import gzip
from queue import Queue
from threading import Event

from flask import Flask
import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica import meshes, projects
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
            assert_allclose(np.linalg.norm(
                mesh.positions[:, :2], axis=1).max(), .0735, atol=1e-6)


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
    assert_allclose(np.frombuffer(
        response.data, dtype="<f4").reshape(-1, 9)[:, 6:], [[0, 0, 1]] * 3)
    signature = project_signature(folder)
    obj.write_text(tri.replace("v 2 0 0", "v 3.5 0 0"), encoding="utf-8")
    after = client.get(
        "/api/mechanism", query_string={"revision": before["revision"]}).json
    assert after["bodies"][0]["size"][0] == 3.5
    assert after["bodies"][0]["mesh"] != body["mesh"]
    assert project_signature(folder) != signature
    copy = store.create("", "copy", saved["diagram"], source_path="model")
    assert copy["diagram"]["blocks"][0]["parameters"]["lengthX"] == 3.5
    for file in obj.parent.iterdir():
        assert (tmp_path / "copy/形状" /
                file.name).read_bytes() == file.read_bytes()


def test_hand_carries_unused_finger_files_through_save_and_save_as(tmp_path):
    store = ProjectStore(tmp_path)
    directory = "RobotArm_3D_model/Exports"
    exports = ROOT / "src/python_modelica/examples" / directory
    saved = store.create("", "arm", imported(f"./{directory}/hand.fbx"))
    local = tmp_path / "arm" / directory
    for finger in ("leftfinger.fbx", "rightfinger.fbx"):
        assert (local / finger).read_bytes() == (exports / finger).read_bytes()

    # A spare part can be edited locally without entering the mesh decoder.
    (local / "leftfinger.fbx").write_bytes(b"local replacement")
    saved = store.save("arm", saved["diagram"], saved["revision"])
    store.create("", "copy", saved["diagram"], source_path="arm")
    assert (local / "leftfinger.fbx").read_bytes() == b"local replacement"
    for finger in ("leftfinger.fbx", "rightfinger.fbx"):
        assert (tmp_path / "copy" / directory /
                finger).read_bytes() == (local / finger).read_bytes()


def test_editor_prepares_compressed_geometry_for_saved_projects(tmp_path, monkeypatch):
    store = ProjectStore(tmp_path)
    app = Flask(__name__)
    app.register_blueprint(projects.create_projects_blueprint(store))
    editor = app.test_client()
    viewer = create_mechanism_app(store, build=False).test_client()
    ready = Queue()

    def record(file, *, compress):
        ready.put((file, meshes.viewer_vertices(file, compress=compress)))

    monkeypatch.setattr(projects, "viewer_vertices", record)
    name = "./Quadcopter_3D_model/Exports/Prop_FL_CW.fbx"
    created = editor.post(
        "/api/projects", json=dict(parent="", name="rotor", diagram=imported(name)))
    assert created.status_code == 201
    file = tmp_path / "rotor" / name
    path, payload = ready.get(timeout=10)
    assert path == file
    assert payload is load_mesh(file).compressed_vertices
    body, = viewer.get("/api/mechanism?path=rotor").json["bodies"]
    compressed = viewer.get(body["mesh"], headers={"Accept-Encoding": "gzip"})
    assert compressed.content_encoding == "gzip" and "Accept-Encoding" in compressed.vary
    assert compressed.data == payload
    plain = viewer.get(body["mesh"], headers={"Accept-Encoding": "identity"})
    assert len(payload) < len(plain.data)
    assert gzip.decompress(payload) == plain.data

    # Saving a new reference prepares the new geometry, including its material.
    obj = tmp_path / "rotor" / "panel.obj"
    obj.write_text(
        "mtllib panel.mtl\nv 0 0 0\nv 1 0 0\nv 0 1 0\nusemtl paint\nf 1 2 3\n")
    paint = obj.with_suffix(".mtl")
    paint.write_text("newmtl paint\nKd 0 1 0\n")
    saved = editor.put(
        "/api/projects", json={**created.json, "diagram": imported("./panel.obj")})
    assert saved.status_code == 200
    path, green = ready.get(timeout=10)
    assert path == obj
    paint.write_text("newmtl paint\nKd 1 0 0\n# red\n")
    assert editor.get("/api/projects?path=rotor").status_code == 200
    path, red = ready.get(timeout=10)
    assert path == obj and red != green
    assert gzip.decompress(red) == load_mesh(obj).vertices


def test_mesh_tail_is_versioned_and_offsets_use_decoded_bytes(tmp_path):
    store = ProjectStore(tmp_path)
    name = "./Quadcopter_3D_model/Exports/Prop_FL_CW.fbx"
    store.create("", "blade", imported(name))
    viewer = create_mechanism_app(store, build=False).test_client()
    url = viewer.get("/api/mechanism?path=blade").json["bodies"][0]["mesh"]
    vertices = load_mesh(tmp_path / "blade" / name).vertices
    prefix = 113  # An interrupted transfer need not end at a vertex boundary.
    tail = bytearray()
    while prefix + len(tail) < len(vertices):
        part = viewer.get(f"{url}&offset={prefix + len(tail)}",
                          headers={"Accept-Encoding": "gzip"})
        assert part.status_code == 200 and part.content_encoding == "gzip"
        assert int(part.headers["X-Mesh-Bytes"]) == len(vertices)
        piece = gzip.decompress(part.data)
        assert 0 < len(piece) <= 512 * 1024
        tail.extend(piece)
    assert tail == vertices[prefix:]
    for offset in ("", -1, len(vertices), "bad"):
        assert viewer.get(f"{url}&offset={offset}").status_code == 400
    assert viewer.get(url.replace("&v=", "&v=outdated-") +
                      "&offset=113").status_code == 409


def test_open_does_not_wait_for_import_and_viewer_joins_inflight_work(tmp_path, monkeypatch):
    store = ProjectStore(tmp_path)
    saved = store.create("", "model", circuit("Body1"))
    file = tmp_path / "model" / "panel.obj"
    file.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
    store.save("model", imported("./panel.obj"), saved["revision"])
    file.write_text("v 0 0 0\nv 3.5 0 0\nv 0 1 0\nf 1 2 3\n")
    app = Flask(__name__)
    app.register_blueprint(projects.create_projects_blueprint(store))
    viewer = create_mechanism_app(store, build=False).test_client()
    started, release, requested = Event(), Event(), Event()
    imports = []
    original = meshes._import

    def delayed(path, material):
        imports.append(path)
        started.set()
        assert release.wait(10)
        return original(path, material)

    def observe_load(path):
        if started.is_set():
            requested.set()
        return load_mesh(path)

    monkeypatch.setattr(meshes, "_import", delayed)
    monkeypatch.setattr(meshes, "load_mesh", observe_load)
    with ThreadPoolExecutor(max_workers=2) as pool:
        try:
            opening = pool.submit(app.test_client().get,
                                  "/api/projects?path=model")
            assert opening.result(timeout=5).status_code == 200
            assert started.wait(5)
            viewing = pool.submit(viewer.get, "/api/mechanism?path=model")
            assert requested.wait(5)
        finally:
            release.set()
        assert viewing.result(timeout=5).json["bodies"][0]["size"][0] == 3.5
    assert imports == [file]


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


def test_mesh_cache_evicts_by_decoded_vertex_bytes(tmp_path, monkeypatch):
    monkeypatch.setattr(meshes, "_cache", OrderedDict())
    paths = [tmp_path / f"{i}.obj" for i in range(3)]
    for path in paths:
        path.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
    first, second = map(load_mesh, paths[:2])
    monkeypatch.setattr(meshes, "_CACHE_BYTES", 2 * len(first.vertices))
    assert load_mesh(paths[0]) is first
    load_mesh(paths[2])
    assert load_mesh(paths[0]) is first
    assert load_mesh(paths[1]) is not second
