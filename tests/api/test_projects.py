import json

import pytest
from flask import Flask

from src.python_modelica import projects
from tests.support.circuits import circuit

MODULE = "diagram_to_sympy_physical.py"
RUNNER = "run.py"
EMPTY = circuit()
CIRCUIT = {
    **EMPTY,
    "blocks": [
        {"type": "Resistor", "id": "r1", "name": "R1", "parameters": {"R": 100},
         "x": 50, "y": 50, "rotation": 90}
    ],
}


@pytest.fixture
def client(tmp_path):
    app = Flask(__name__)
    app.testing = True
    app.register_blueprint(
        projects.create_projects_blueprint(tmp_path / "work"))
    return app.test_client()


def assert_project_files(folder, expected):
    diagram = json.loads((folder / "diagram.json").read_bytes())
    assert diagram == expected
    source = projects.render_physical_module(diagram, project_name=folder.name)
    assert (folder / MODULE).read_bytes() == source.encode("utf-8")
    runner = (folder / RUNNER).read_bytes()
    assert runner.strip()
    compile(runner, RUNNER, "exec")


def contents(folder):
    return {path.name: path.read_bytes() for path in folder.iterdir()}


def test_round_trip_and_stale_revision(client, tmp_path):
    (tmp_path / "work/lab").mkdir()
    body = {"parent": "lab", "name": "回路 A", "diagram": EMPTY}
    created = client.post("/api/projects", json=body)
    assert created.status_code == 201
    assert created.json["path"] == "lab/回路 A"
    folder = tmp_path / "work/lab/回路 A"
    assert_project_files(folder, EMPTY)
    assert client.get("/api/folders?path=lab").json == {
        "path": "lab", "root": str(tmp_path / "work"), "project": False,
        "folders": [{"name": "回路 A", "project": True}],
    }
    listing = client.get(
        "/api/folders", query_string={"path": created.json["path"]})
    assert listing.json["project"] is True
    assert listing.cache_control.no_store

    (folder / RUNNER).write_bytes(b"")
    update = {**created.json, "diagram": CIRCUIT}
    saved = client.put("/api/projects", json=update)
    assert saved.status_code == 200
    assert saved.json["revision"] != created.json["revision"]
    assert_project_files(folder, CIRCUIT)
    assert client.post("/api/projects", json=body).status_code == 409
    assert client.put("/api/projects", json=created.json).status_code == 409
    assert_project_files(folder, CIRCUIT)
    assert client.get(
        "/api/projects", query_string={"path": "lab/回路 A"}).json == saved.json


def test_settings_and_initial_values_round_trip(tmp_path):
    store = projects.ProjectStore(tmp_path)
    settings = {"time_step": 1e-4, "end_time": 1.5, "solver": "euler"}
    block = {**CIRCUIT["blocks"][0], "initial": {"v": 1.25, "i": -0.25}}
    diagram = {**CIRCUIT, "settings": settings, "blocks": [block]}
    created = store.create("", "設定", diagram)
    assert store.load("設定")["diagram"] == diagram
    assert_project_files(tmp_path / "設定", diagram)
    invalid = {**diagram, "settings": {**settings, "time_step": 0}}
    with pytest.raises(ValueError):
        store.save("設定", invalid, created["revision"])
    assert_project_files(tmp_path / "設定", diagram)


def test_delete_project_removes_its_files_and_releases_the_name(client, tmp_path):
    parent = tmp_path / "work/lab"
    parent.mkdir()
    target = {"parent": "lab", "name": "回路 A"}
    body = {**target, "diagram": EMPTY}
    assert client.post("/api/projects", json=body).status_code == 201
    assert client.post(
        "/api/projects", json={**body, "name": "keep"}).status_code == 201
    folder = parent / target["name"]
    (folder / "build").mkdir()
    (folder / "build/model.so").touch()
    (folder / "result.npz").touch()

    response = client.delete("/api/projects", json=target)
    assert response.status_code == 200 and response.json == {"deleted": True}
    assert not folder.exists()
    assert_project_files(parent / "keep", EMPTY)
    assert client.get(
        "/api/folders?path=lab").json["folders"] == [{"name": "keep", "project": True}]
    assert client.post("/api/projects", json=body).status_code == 201


def test_delete_checks_project_and_parent_before_removing_anything(client, tmp_path):
    root = tmp_path / "work"
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "diagram.json").write_text(json.dumps(EMPTY))
    (root / "alias").symlink_to(outside, target_is_directory=True)
    (root / "linked").mkdir()
    (root / "linked/diagram.json").symlink_to(outside / "diagram.json")
    (root / "notes").mkdir()
    (root / "notes/diagram.json").write_text('{"unrelated": true}')
    (root / "empty").mkdir()
    (root / "library").mkdir()
    (root / "library/diagram.json").write_text(json.dumps(
        {k: v for k, v in EMPTY.items() if k != "settings"}))
    for body in ([], {}, {"path": str(outside)}, {"parent": "..", "name": "outside"}, {"parent": "", "name": "../outside"},
                 {"parent": "", "name": "."}, {"parent": "", "name": ""}):
        assert client.delete("/api/projects", json=body).status_code == 400
    for name in ("alias", "linked", "empty", "notes", "library"):
        response = client.delete(
            "/api/projects", json={"parent": "", "name": name})
        assert 400 <= response.status_code < 500 and response.json["error"]
        assert (root / name).is_dir()
    assert (outside / "diagram.json").is_file()


@pytest.mark.parametrize("action", ["run", "compile"])
def test_delete_rejects_active_project_and_its_parent(client, monkeypatch, action):
    outer = {"parent": "", "name": "outer"}
    inner = {"parent": "outer", "name": "inner"}
    assert client.post(
        "/api/projects", json={**outer, "diagram": EMPTY}).status_code == 201
    project = client.post(
        "/api/projects", json={**inner, "diagram": EMPTY}).json

    def execute(store, folder, active):
        for target in (inner, outer):
            assert client.delete(
                "/api/projects", json=target).status_code == 409
        return {"cancelled": True}

    monkeypatch.setattr(projects.ProjectStore, "_execute", execute)
    assert client.post("/api/projects/" + action,
                       json=project).json == {"cancelled": True}
    assert client.delete("/api/projects", json=inner).status_code == 200


@pytest.mark.parametrize("path", ["..", "/tmp", "a/b", "a\\b", "", ".", "a\x00b", None])
def test_invalid_name(client, path):
    result = client.post(
        "/api/projects", json={"parent": "", "name": path, "diagram": EMPTY})
    assert result.status_code == 400
    assert result.json["error"]
    assert client.get("/api/folders").json["folders"] == []


def test_root_confinement(client, tmp_path):
    root = tmp_path / "work"
    (tmp_path / "diagram.json").write_text(json.dumps(EMPTY))
    (root / "escape").symlink_to(tmp_path, target_is_directory=True)
    (root / "linked").mkdir()
    (root / "linked/diagram.json").symlink_to(tmp_path / "diagram.json")
    assert client.get(
        "/api/folders").json["folders"] == [{"name": "linked", "project": False}]
    assert client.get("/api/folders?path=..").status_code == 400
    for path in ["escape", "linked"]:
        assert client.get(
            "/api/projects", query_string={"path": path}).status_code == 404
    body = {"parent": "escape", "name": "outside", "diagram": EMPTY}
    assert client.post("/api/projects", json=body).status_code == 404
    assert not (tmp_path / "outside").exists()


def test_malformed_project(client, tmp_path):
    assert client.post("/api/projects", data="oops").status_code == 400
    body = {"parent": "", "name": "bad", "diagram": {}}
    assert client.post("/api/projects", json=body).status_code == 400
    folder = tmp_path / "work/bad"
    folder.mkdir()
    (folder / "diagram.json").write_text("{")
    result = client.get("/api/projects?path=bad")
    assert result.status_code == 400
    assert "diagram.json" in result.json["error"]


def test_disk_size_limit(client, tmp_path, monkeypatch):
    monkeypatch.setattr(projects, "MAX_DIAGRAM_BYTES", 100)
    body = {"parent": "", "name": "big", "diagram": CIRCUIT}
    assert client.post("/api/projects", json=body).status_code == 400
    folder = tmp_path / "work/big"
    folder.mkdir()
    (folder / "diagram.json").write_text(json.dumps(CIRCUIT))
    assert client.get("/api/projects?path=big").status_code == 400


@pytest.mark.parametrize("failed_target", [MODULE, RUNNER, "diagram.json"])
def test_failed_replace_preserves_project(tmp_path, monkeypatch, failed_target):
    store = projects.ProjectStore(tmp_path)
    camera = dict(target=[1, 2, 3], distance=5, yaw=1.5, pitch=0.3)
    created = store.create("", "demo", EMPTY, camera=camera)
    folder = tmp_path / "demo"
    (folder / RUNNER).write_text("# previous version")
    before = contents(folder)
    replace = projects.os.replace

    def fail_replace(source, target):
        if target.name == failed_target:
            raise OSError("disk failure")
        replace(source, target)

    monkeypatch.setattr(projects.os, "replace", fail_replace)
    with pytest.raises(OSError, match="disk failure"):
        store.save("demo", CIRCUIT, created["revision"], camera={
                   **camera, "yaw": 0})
    assert store.load("demo") == created
    assert contents(folder) == before
    with pytest.raises(OSError, match="disk failure"):
        store.create("", "new", CIRCUIT, camera=camera)
    assert not (tmp_path / "new").exists()


def test_generation_failure_and_read_only_operations(tmp_path, monkeypatch):
    store = projects.ProjectStore(tmp_path)
    created = store.create("", "demo", EMPTY)
    folder = tmp_path / "demo"
    (folder / RUNNER).write_text("# previous version")
    before = contents(folder)
    attempts = []

    def fail_generation(_, *, project_name, meshes):
        attempts.append(project_name)
        raise ValueError("generation failed")

    monkeypatch.setattr(projects, "render_physical_module", fail_generation)
    with pytest.raises(ValueError, match="generation failed"):
        store.create("", "new", CIRCUIT)
    assert not (tmp_path / "new").exists()
    with pytest.raises(ValueError, match="generation failed"):
        store.save("demo", CIRCUIT, created["revision"])
    with pytest.raises(projects.RevisionConflict):
        store.save("demo", CIRCUIT, "stale")
    assert store.load("demo") == created
    assert contents(folder) == before
    assert attempts == ["new", "demo"]


def test_missing_settings_rejected_without_changing_files(tmp_path):
    store = projects.ProjectStore(tmp_path)
    diagram = CIRCUIT.copy()
    del diagram["settings"]
    folder = tmp_path / "incomplete"
    folder.mkdir()
    (folder / "diagram.json").write_text(json.dumps(diagram))
    before = contents(folder)
    with pytest.raises(ValueError, match="settings"):
        store.load("incomplete")
    assert contents(folder) == before
    with pytest.raises(ValueError, match="settings"):
        store.create("", "new", diagram)
    assert not (tmp_path / "new").exists()
    saved = store.create("", "valid", CIRCUIT)
    with pytest.raises(ValueError, match="settings"):
        store.save("valid", diagram, saved["revision"])
    assert_project_files(tmp_path / "valid", CIRCUIT)


def test_loading_a_current_diagram_does_not_generate_files_until_save(tmp_path):
    store = projects.ProjectStore(tmp_path)
    folder = tmp_path / "demo"
    folder.mkdir()
    (folder / "diagram.json").write_text(json.dumps(CIRCUIT))
    before = contents(folder)
    loaded = store.load("demo")
    assert contents(folder) == before
    store.save(**loaded)
    assert_project_files(folder, CIRCUIT)


@pytest.mark.parametrize("name", [MODULE, RUNNER])
def test_generated_python_must_be_regular_file(tmp_path, name):
    store = projects.ProjectStore(tmp_path / "work")
    created = store.create("", "demo", EMPTY)
    folder = tmp_path / "work/demo"
    target = folder / name
    other = folder / (MODULE if name == RUNNER else RUNNER)
    other.write_text("# previous version")
    outside = tmp_path / "outside.py"
    outside.write_text("original")
    target.unlink()
    target.symlink_to(outside)
    with pytest.raises(ValueError):
        store.save("demo", CIRCUIT, created["revision"])
    assert target.is_symlink() and outside.read_text() == "original"
    target.unlink()
    target.mkdir()
    with pytest.raises(ValueError):
        store.save("demo", CIRCUIT, created["revision"])
    assert target.is_dir()
    assert other.read_text() == "# previous version"
    assert store.load("demo") == created
