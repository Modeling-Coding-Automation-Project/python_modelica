"""Exercise the native folder picker contract without needing a GUI."""

from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock

import numpy as np
import pytest
from flask import Flask

from src.python_modelica import codegen
from src.python_modelica.desktop_debug import trace_requests
from src.python_modelica.editor import EditorBridge
from src.python_modelica.projects import DesktopProjectStore, ProjectStore, create_projects_blueprint
from src.python_modelica.simulations.progress import RESULT_ENV
from src.python_modelica.simulations.results import create_results_blueprint
from src.python_modelica.simulations.solver import generate_simulator
from tests import ROOT
from tests.support.circuits import circuit, series

EMPTY = circuit()


def test_desktop_can_move_project_and_replace_source_checkout_paths(tmp_path, monkeypatch):
    # Start with a checkout-generated project even when testing the packaged runtime.
    monkeypatch.setattr(codegen, "EMBEDDED", False)
    diagram = series("R1")
    diagram["settings"] = {"time_step": 1e-5,
                           "end_time": 5e-5, "solver": "rk4"}
    diagram["blocks"][0]["controller"] = {"write": ["v"]}
    folder = tmp_path / "回路 1"
    ProjectStore(tmp_path).create("", folder.name, diagram)
    simulator = generate_simulator(folder)
    assert "ROOT =" in simulator.read_text(encoding="utf-8")

    monkeypatch.setattr(codegen, "EMBEDDED", True)
    store = DesktopProjectStore(lambda mode: folder)
    path = store.pick("open")
    store.save(path, diagram, store.load(path)["revision"])
    moved = folder.rename(tmp_path / "別フォルダ")
    (moved / "user_logic.py").write_text("def voltage(): return 10.0\n", encoding="utf-8")
    script = moved / "controller.py"
    marker = "        # <<< 制御処理"
    logic = "        from user_logic import voltage\n        V1_v = voltage()\n"
    script.write_text(script.read_text(
        encoding="utf-8").replace(marker, logic + marker), encoding="utf-8")
    # The embedded Python already has the application on sys.path via its ._pth.
    bootstrap = """
import runpy, sys
sys.path.insert(0, sys.argv[1])
from src.python_modelica import codegen
codegen.EMBEDDED = True
runpy.run_path('run.py', run_name='__main__')
"""
    subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", bootstrap, ROOT],
                   cwd=moved, check=True)
    with np.load(moved / "result.npz") as result:
        assert np.allclose(result["V1_v"], 10.0)
    for name in ("run.py", simulator.name):
        assert "ROOT =" not in (moved / name).read_text(encoding="utf-8")


def clients(store, bridge=None):
    editor, viewer = Flask("editor"), Flask("viewer")
    editor.testing = viewer.testing = True
    editor.register_blueprint(create_projects_blueprint(store, bridge=bridge))
    viewer.register_blueprint(create_results_blueprint(store, bridge))
    return editor.test_client(), viewer.test_client()


def pick(editor, mode):
    response = editor.post("/api/desktop/pick", json={"mode": mode})
    assert response.status_code == 200
    return response.json["path"]


def test_desktop_request_log_uses_route_templates_only(caplog):
    app = Flask(__name__)
    app.add_url_rule("/api/<name>", "example",
                     lambda name: ("", 204), methods=["POST"])
    trace_requests(app, "mechanism")
    with caplog.at_level("INFO", logger="python_modelica.desktop"):
        response = app.test_client().post(
            "/api/private-name?path=private-query", json={"project": "private-body"},
            headers={"X-Modelica-Session": "private-token"})
    assert response.status_code == 204
    assert "Begin mechanism POST /api/<name>" in caplog.text
    assert "End mechanism POST /api/<name> status=204" in caplog.text
    assert "private-" not in caplog.text


@pytest.mark.parametrize(("debug", "code"), [(False, 7), (True, 7), (True, 0)])
def test_runner_diagnostics_only_log_stderr_on_debug_failure(tmp_path, caplog, debug, code):
    folder = tmp_path / "demo"
    ProjectStore(tmp_path).create("", folder.name, EMPTY)
    store = DesktopProjectStore(lambda mode: folder, debug=debug)
    editor, _ = clients(store)
    path = pick(editor, "open")
    (folder / "run.py").write_text(
        "import faulthandler, os, sys\n"
        "from pathlib import Path\n"
        f"assert faulthandler.is_enabled() is {debug}\n"
        f"assert sys.stdout.write_through is {debug}\n"
        "print('controller stdout')\n"
        "print('runner stderr', file=sys.stderr)\n"
        f"Path(os.environ[{RESULT_ENV!r}]).touch()\n"
        f"raise SystemExit({code})\n"
    )
    with caplog.at_level("INFO", logger="python_modelica.desktop"):
        response = editor.post("/api/projects/run", json=store.load(path))
    assert response.status_code == (422 if code else 200)
    if code:
        assert response.json["error"] == "runner stderr"
    assert "controller stdout" not in caplog.text
    assert ("runner stderr" in caplog.text) == (debug and bool(code))
    assert ("run.py started pid=" in caplog.text) == debug
    assert (f"returncode={code} (0x{code:08X})" in caplog.text) == debug


def test_open_save_run_progress_and_view_only_registered_projects(tmp_path, monkeypatch):
    disk = ProjectStore(tmp_path)
    disk.create("", "回路 A", EMPTY)
    disk.create("", "other", EMPTY)
    np.savez(tmp_path / "other/result.npz", time=[0])
    folder = tmp_path / "回路 A"
    store = DesktopProjectStore(lambda mode: folder)
    bridge = EditorBridge()
    editor, viewer = clients(store, bridge)
    monkeypatch.setattr(
        Path, "rglob", lambda *_: pytest.fail("unexpected drive scan"))
    assert viewer.get("/api/results").json == {"projects": []}
    path = pick(editor, "open")
    assert path == folder.as_posix()
    project = editor.get("/api/projects", query_string={"path": path}).json
    project["diagram"]["settings"] = {
        "time_step": 0.1, "end_time": 1, "solver": "euler"}
    saved = editor.put("/api/projects", json=project)
    assert saved.status_code == 200 and saved.json["revision"] != project["revision"]
    assert editor.put("/api/projects", json=project).status_code == 409

    def execute(directory, active):
        assert directory == folder
        active.progress.report(1, 2)
        response = editor.get("/api/projects/progress",
                              query_string={"path": path})
        assert response.json["progress"] == {"completed": 1, "total": 2}
        np.savez(directory / "result.npz", time=[0, 1])
        return {"result": "result.npz"}

    monkeypatch.setattr(store, "_execute", execute)
    assert editor.post("/api/projects/run", json=saved.json).status_code == 200
    assert store.progress(path) is None
    info, = viewer.get("/api/results").json["projects"]
    assert info["path"] == path
    data = viewer.get("/api/results/data", query_string={"path": path}).json
    assert data["samples"] == 2 and data["revision"] == info["revision"]
    series = viewer.get("/api/results/series", query_string={
        "path": path, "key": "time", "revision": info["revision"]})
    assert np.frombuffer(series.data, dtype="<f8").tolist() == [0, 1]
    reply = {"path": path, "running": False, "dirty": False}
    monkeypatch.setattr(bridge, "current_project", lambda: reply)
    assert viewer.get(
        "/api/results/editor").json["result"] == f"{path}/result.npz"
    reply["path"] = (tmp_path / "other").as_posix()
    assert viewer.get("/api/results/editor").json["path"] is None


def test_parent_and_project_permissions_are_separate_for_create_and_save_as(tmp_path):
    diagram = {**EMPTY, "blocks": [
        {"type": "ConstantVoltage", "id": "v", "name": "V1", "parameters": {"V": 2},
         "x": 0, "y": 0, "rotation": 90, "controller": {"write": ["v"]}},
    ]}
    disk = ProjectStore(tmp_path)
    disk.create("", "original", diagram)
    disk.create("", "parent", EMPTY)
    script = tmp_path / "original/controller.py"
    script.write_text(script.read_text(encoding="utf-8") +
                      "# user code\n", encoding="utf-8")
    choices = {"open": script.parent, "parent": tmp_path / "parent"}
    editor, viewer = clients(DesktopProjectStore(choices.get))
    parent = pick(editor, "parent")
    assert editor.get(
        "/api/projects", query_string={"path": parent}).status_code == 403
    body = {"parent": parent, "name": "回路", "diagram": diagram}
    first = editor.post("/api/projects", json=body)
    assert first.status_code == 201 and first.json["path"] == f"{parent}/回路"
    assert editor.post("/api/projects", json=body).status_code == 409
    body.update(name="copy", sourcePath=script.parent.as_posix())
    assert editor.post("/api/projects", json=body).status_code == 403
    original = pick(editor, "open")
    assert original == body["sourcePath"]
    assert editor.post(
        "/api/projects", json={**body, "parent": original}).status_code == 403
    copied = editor.post("/api/projects", json=body)
    assert copied.status_code == 201
    assert editor.get(
        "/api/projects", query_string={"path": copied.json["path"]}).json == copied.json
    assert (tmp_path / "parent/copy/controller.py").read_bytes() == script.read_bytes()
    np.savez(tmp_path / "parent/copy/result.npz", time=[0])
    info, = viewer.get("/api/results").json["projects"]
    assert info["path"] == copied.json["path"]


def test_desktop_delete_only_lists_and_trashes_projects_in_selected_parent(tmp_path):
    disk = ProjectStore(tmp_path)
    parent = tmp_path / "parent"
    parent.mkdir()
    disk.create("", "outside", EMPTY)
    disk.create("parent", "回路 A", EMPTY)
    disk.create("parent", "keep", EMPTY)
    (parent / "notes").mkdir()
    disk.create("parent/notes", "nested", EMPTY)
    (parent / "alias").symlink_to(tmp_path / "outside", target_is_directory=True)
    folder = parent / "回路 A"
    (folder / "result.npz").write_bytes(b"results")
    trash = tmp_path / "trash"

    def move_to_trash(path):
        assert path == folder
        path.rename(trash)
        return True

    choices = {"parent": parent, "open": folder}
    editor, _ = clients(DesktopProjectStore(
        choices.get, move_to_trash=move_to_trash))
    listing = "/api/desktop/projects"
    query = {"parent": parent.as_posix()}
    target = {**query, "name": folder.name}
    assert editor.get(listing, query_string=query).status_code == 403
    assert editor.delete("/api/projects", json=target).status_code == 403
    assert pick(editor, "parent") == query["parent"]
    assert editor.get(listing, query_string=query).json == {
        "projects": ["keep", "回路 A"]}
    assert editor.get(
        "/api/projects", query_string={"path": folder.as_posix()}).status_code == 403
    assert editor.get(listing, query_string={"parent": (
        parent / "notes").as_posix()}).status_code == 403
    for name in ("alias", "notes", "notes/nested", "../outside"):
        assert 400 <= editor.delete(
            "/api/projects", json={**query, "name": name}).status_code < 500

    path = pick(editor, "open")
    assert editor.delete(
        "/api/projects", json=target).json == {"deleted": True}
    assert (trash / "result.npz").read_bytes() == b"results"
    assert editor.get(listing, query_string=query).json == {
        "projects": ["keep"]}
    # Another project at the same path must not inherit the previous open grant.
    disk.create("parent", folder.name, EMPTY)
    assert editor.get(
        "/api/projects", query_string={"path": path}).status_code == 403


def test_desktop_open_grants_delete_only_for_picked_project(tmp_path):
    disk = ProjectStore(tmp_path)
    disk.create("", "picked", EMPTY)
    disk.create("", "other", EMPTY)
    chosen = tmp_path / "picked"
    trash = tmp_path / "trash"

    def move_to_trash(folder):
        folder.rename(trash)
        return True

    editor, _ = clients(DesktopProjectStore(
        lambda mode: chosen, move_to_trash=move_to_trash))
    path = pick(editor, "open")
    parent = {"parent": tmp_path.as_posix()}
    assert editor.get("/api/desktop/projects",
                      query_string=parent).status_code == 403
    assert editor.delete(
        "/api/projects", json={**parent, "name": "other"}).status_code == 403
    for other in ((tmp_path / "other").as_posix(), path + "/../other", parent["parent"]):
        assert editor.delete(
            "/api/projects", json={"path": other}).status_code == 403
    assert editor.delete(
        "/api/projects", json={"path": path}).json == {"deleted": True}
    assert (trash / "diagram.json").is_file()
    assert (tmp_path / "other/diagram.json").is_file()
    disk.create("", "picked", EMPTY)
    assert editor.delete(
        "/api/projects", json={"path": path}).status_code == 403


def test_desktop_trash_failure_keeps_project_and_access(tmp_path):
    disk = ProjectStore(tmp_path)
    disk.create("", "demo", EMPTY)
    folder = tmp_path / "demo"
    choices = {"parent": tmp_path, "open": folder}
    trash = Mock(return_value=False)
    editor, _ = clients(DesktopProjectStore(choices.get, move_to_trash=trash))
    path = pick(editor, "open")
    target = {"parent": pick(editor, "parent"), "name": folder.name}
    response = editor.delete("/api/projects", json=target)
    assert response.status_code >= 400 and response.json["error"]
    trash.assert_called_once_with(folder)
    assert editor.get(
        "/api/projects", query_string={"path": path}).status_code == 200


def test_unregistered_paths_never_reach_project_or_viewer_operations(tmp_path):
    ProjectStore(tmp_path).create("", "selected", EMPTY)
    editor, viewer = clients(DesktopProjectStore(
        lambda mode: tmp_path / "selected"))
    path = pick(editor, "open")
    assert editor.get(
        "/api/folders", query_string={"path": path}).status_code == 403
    for other in ("selected", ".", path + "/.", path + "/../selected", path.upper(),
                  path + "/child", tmp_path.as_posix(), "C:/other", "//server/share"):
        query = {"path": other}
        for endpoint in ("/api/projects", "/api/projects/progress"):
            assert editor.get(endpoint, query_string=query).status_code == 403
        assert editor.put(
            "/api/projects", json={**query, "diagram": EMPTY}).status_code == 403
        assert editor.post("/api/projects/run", json=query).status_code == 403
        assert viewer.get("/api/results/data",
                          query_string=query).status_code == 403
        assert viewer.get("/api/results/series", query_string={
            **query, "key": "time", "revision": "fake"}).status_code == 403


def test_replaced_directory_does_not_redirect_registered_access(tmp_path):
    disk = ProjectStore(tmp_path)
    disk.create("", "allowed", EMPTY)
    disk.create("", "other", EMPTY)
    np.savez(tmp_path / "other/result.npz", time=[0])
    folder = tmp_path / "allowed"
    editor, viewer = clients(DesktopProjectStore(lambda mode: folder))
    path = pick(editor, "open")
    assert pick(editor, "parent") == path
    folder.rename(tmp_path / "old")
    folder.symlink_to(tmp_path / "other", target_is_directory=True)
    assert editor.get(
        "/api/projects", query_string={"path": path}).status_code == 404
    body = {"parent": path, "name": "child", "diagram": EMPTY}
    assert editor.post("/api/projects", json=body).status_code == 404
    assert not (tmp_path / "other/child").exists()
    assert viewer.get("/api/results").json["projects"] == []


def test_picker_cancel_invalid_mode_and_failed_open(tmp_path):
    calls = []

    def choose(mode):
        calls.append(mode)
        return tmp_path if mode == "open" else None

    editor, viewer = clients(DesktopProjectStore(choose))
    for body in ({}, {"mode": "delete"}, {"mode": "open", "path": "C:/"}):
        assert editor.post("/api/desktop/pick", json=body).status_code == 400
    assert pick(editor, "parent") is None
    assert editor.post("/api/desktop/pick",
                       json={"mode": "open"}).status_code == 404
    assert calls == ["parent", "open"]
    assert editor.get(
        "/api/projects", query_string={"path": tmp_path.as_posix()}).status_code == 403
    assert viewer.post("/api/desktop/pick",
                       json={"mode": "open"}).status_code == 404


@pytest.mark.parametrize("name", [
    "con", "AUX.json", "nul .xml", "PRN", "LPT8", "CoM1.data", "COM²", "CONOUT$",
    "demo.", "demo ", "a*b", 'a"b', "a?b", "a|b", "<demo>", "../outside", "C:demo",
])
def test_reject_invalid_windows_folder_names(tmp_path, name):
    store = DesktopProjectStore(lambda mode: tmp_path)
    parent = store.pick("parent")
    with pytest.raises(ValueError):
        store.create(parent, name, EMPTY)
    assert not list(tmp_path.iterdir())


def test_shared_browser_store_keeps_relative_paths_and_no_native_picker(tmp_path):
    store = ProjectStore(tmp_path)
    saved = store.create("", "demo", EMPTY)
    np.savez(tmp_path / "demo/result.npz", time=[0])
    editor, viewer = clients(store)
    assert editor.post("/api/desktop/pick",
                       json={"mode": "parent"}).status_code == 404
    assert editor.get("/api/projects?path=demo").json == saved
    assert editor.get(
        "/api/folders").json["folders"] == [{"name": "demo", "project": True}]
    info, = viewer.get("/api/results").json["projects"]
    assert info["path"] == "demo"
    absolute = {"path": (tmp_path / "demo").as_posix()}
    assert editor.get(
        "/api/projects", query_string=absolute).status_code == 400
    assert viewer.get("/api/results/data",
                      query_string=absolute).status_code == 400
