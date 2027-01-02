"""Exercise the viewer and editor through their separate HTTP interfaces."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack

import pytest
from flask import Flask

from src.python_modelica.editor import EditorBridge, create_editor_blueprint
from src.python_modelica.projects import create_projects_blueprint
from src.python_modelica.simulations.results import create_results_blueprint
from tests.support.circuits import circuit
from tests.support.results import project

PROJECT = "実験/回路 A"
ANSWER = {"path": PROJECT, "active": 1000, "dirty": False, "running": False}


@pytest.fixture
def clients(tmp_path):
    bridge = EditorBridge()
    editor, viewer = Flask("editor"), Flask("viewer")
    editor.testing = viewer.testing = True
    editor.register_blueprint(create_editor_blueprint(bridge=bridge))
    editor.register_blueprint(
        create_projects_blueprint(tmp_path, bridge=bridge))
    viewer.register_blueprint(
        create_results_blueprint(tmp_path, bridge=bridge))
    project(tmp_path / PROJECT)
    return editor.test_client(), viewer.test_client()


def read_event(stream):
    fields = dict(line.split(": ", 1) for line in next(
        stream.response).decode().strip().splitlines())
    return fields["id"], fields["event"], json.loads(fields["data"])


def test_simulation_notifies_all_viewers_and_replays_missed_result(clients):
    editor, viewer = clients
    diagram = circuit("V1", "R1", "GND1", wires=[
        ("V1.p", "R1.p"), ("V1.n", "R1.n"), ("V1.n", "GND1.p"),
    ])
    diagram["settings"] = {"time_step": 0.001,
                           "end_time": 0.002, "solver": "euler"}
    project = editor.get("/api/projects", query_string={"path": PROJECT}).json
    saved = editor.put(
        "/api/projects", json={**project, "diagram": diagram}).json
    url = "/api/results/events"
    with viewer.get(url) as first, viewer.get(url) as second:
        assert first.mimetype == "text/event-stream"
        initial, event, _ = read_event(first)
        assert event == "ready" and read_event(second)[0] == initial
        assert editor.post("/api/projects/run", json=saved).status_code == 200
        current, event, data = read_event(first)
        assert current != initial and event == "simulation-complete" and data == {
            "path": PROJECT}
        assert read_event(second) == (current, event, data)

    with viewer.get(url, headers={"Last-Event-ID": initial}) as reconnect:
        assert read_event(reconnect) == (current, event, data)
    # No replay when opening a new tab or reconnecting after receipt.
    for headers in ({}, {"Last-Event-ID": current}):
        with viewer.get(url, headers=headers) as stream:
            assert read_event(stream) == (current, "ready", {})


@pytest.mark.parametrize("script", ["raise SystemExit(1)", "print('no new result')"])
def test_unsuccessful_run_does_not_notify_viewer(clients, tmp_path, script):
    editor, viewer = clients
    url = "/api/results/events"
    with viewer.get(url) as stream:
        before = read_event(stream)
    saved = editor.get("/api/projects", query_string={"path": PROJECT}).json
    (tmp_path / PROJECT / "diagram_to_sympy_physical.py").touch()
    (tmp_path / PROJECT / "run.py").write_text(script)
    assert editor.post("/api/projects/run", json=saved).status_code == 422
    with viewer.get(url, headers={"Last-Event-ID": before[0]}) as reconnect:
        assert read_event(reconnect) == before


@pytest.mark.parametrize("action, output", [
    ("run", {"cancelled": True}),
    ("compile", {"compiled": True}),
])
def test_no_result_does_not_notify_viewer(clients, monkeypatch, action, output):
    editor, viewer = clients
    url = "/api/results/events"
    with viewer.get(url) as stream:
        before = read_event(stream)

    def execute(*args, compile_only):
        assert compile_only == (action == "compile")
        return output

    monkeypatch.setattr(
        "src.python_modelica.projects.ProjectStore.run", execute)
    response = editor.post(
        f"/api/projects/{action}", json={"path": PROJECT, "runId": "test"})
    assert response.json == output
    with viewer.get(url, headers={"Last-Event-ID": before[0]}) as reconnect:
        assert read_event(reconnect) == before


def query(clients, *answers):
    editor, viewer = clients
    with ExitStack() as stack, ThreadPoolExecutor(max_workers=1) as pool:
        tabs = [stack.enter_context(editor.get("/api/events"))
                for _ in answers]
        for tab in tabs:
            assert next(tab.response).startswith(b":")
        pending = pool.submit(viewer.get, "/api/results/editor")
        for tab, answer in zip(tabs, answers):
            event = next(tab.response)
            assert event.startswith(b"event: result-request\ndata: ")
            request_id = json.loads(event.split(b"data: ", 1)[1])["id"]
            assert isinstance(request_id, str) and request_id
            response = editor.post("/api/editor/result",
                                   json={"id": request_id, **answer})
            assert response.status_code == 204
        response = pending.result(timeout=3)
        assert response.status_code == 200
        return response.json


def test_current_project_and_disconnected_editor(clients):
    assert query(clients, ANSWER) == {
        "path": PROJECT, "result": PROJECT + "/result.npz", "dirty": False, "running": False,
    }
    disconnected = query(clients)
    assert disconnected["path"] is None and disconnected["result"] is None


def test_late_reply_cannot_replace_the_next_result():
    bridge = EditorBridge()
    with ExitStack() as stack, ThreadPoolExecutor(max_workers=1) as pool:
        stream = bridge.stream()
        stack.callback(stream.close)
        next(stream)
        assert bridge.current_project(timeout=0) is None
        expired = json.loads(next(stream).split("data: ", 1)[1])["id"]
        pending = pool.submit(bridge.current_project)
        current = json.loads(next(stream).split("data: ", 1)[1])["id"]
        bridge.reply(dict(ANSWER, id=expired, path="old", active=2000))
        bridge.reply(dict(ANSWER, id=current))
        assert pending.result(timeout=2)["path"] == PROJECT


def test_camera_selection_is_scoped_to_the_saved_project():
    cameras = EditorBridge().cameras
    with ExitStack() as stack, ThreadPoolExecutor(max_workers=1) as pool:
        tabs = [cameras.stream() for _ in range(3)]
        for tab in tabs:
            stack.callback(tab.close)
            next(tab)
        pending = pool.submit(cameras.latest, "camera-request", path="model")
        for tab, path, active in zip(tabs, ["model", "other", "model"], [10, 30, 20], strict=True):
            token = json.loads(next(tab).split("data: ", 1)[1])["id"]
            cameras.reply(dict(id=token, path=path, active=active))
        assert pending.result(timeout=2)["active"] == 20


@pytest.mark.parametrize("latest_first", [False, True])
def test_last_active_tab_wins_independently_of_reply_order(clients, tmp_path, latest_first):
    project(tmp_path / "other")
    latest = dict(ANSWER, path="other", active=2000, dirty=True, running=True)
    replies = [latest, ANSWER] if latest_first else [ANSWER, latest]
    assert query(clients, *replies) == {
        "path": "other", "result": "other/result.npz", "dirty": True, "running": True,
    }


@pytest.mark.parametrize("path", [None, "pending", "pending/../" + PROJECT])
def test_no_result_for_unsaved_missing_or_unsafe_path(clients, tmp_path, path):
    (project(tmp_path / "pending") / "result.npz").unlink()
    assert query(clients, dict(ANSWER, path=path))["result"] is None


def test_unknown_request_is_ignored_but_malformed_replies_are_rejected(clients):
    editor, _ = clients
    reply = dict(ANSWER, id="0" * 32)
    assert editor.post("/api/editor/result", json=reply).status_code == 204
    for invalid in (ANSWER, dict(reply, active=True), dict(reply, dirty=1), dict(reply, path=[])):
        assert editor.post("/api/editor/result",
                           json=invalid).status_code == 400


def test_save_uses_latest_loaded_waveform_view_for_this_project(clients):
    editor, viewer = clients
    saved = editor.get("/api/projects", query_string={"path": PROJECT}).json
    settings = dict(active=1, phasors=False, sheets=[
                    dict(index=1, x="time", layout="side", selected=[])])
    other = dict(settings, phasors=True)
    views = [(PROJECT, settings), (PROJECT, other),
             ("other", other), (PROJECT, None)]
    with ExitStack() as stack, ThreadPoolExecutor(max_workers=1) as pool:
        tabs = [stack.enter_context(viewer.get(
            "/api/results/events")) for _ in views]
        for tab in tabs:
            assert read_event(tab)[1] == "ready"
        # A save made automatically to run an edited model leaves viewer edits alone.
        auto = editor.put(
            "/api/projects", json={**saved, "beforeRun": True}).json
        assert "waveforms" not in auto["diagram"]
        pending = pool.submit(editor.put, "/api/projects", json=auto)
        for tab, (path, waveforms), active in zip(tabs, views, [20, 10, 30, 40], strict=True):
            event, data = next(tab.response).decode().strip().splitlines()
            assert event == "event: waveform-request"
            token = json.loads(data.removeprefix("data: "))["id"]
            reply = dict(id=token, path=path,
                         active=active, waveforms=waveforms)
            assert viewer.post("/api/results/waveforms/reply",
                               json=reply).status_code == 204
        assert pending.result(
            timeout=2).json["diagram"]["waveforms"] == settings
