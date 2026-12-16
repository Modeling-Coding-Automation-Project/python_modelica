"""Exercise Python execution through the same project endpoint as the editor."""

import subprocess
from pathlib import Path

import numpy as np
import pytest
from flask import Flask

from src.python_modelica import projects
from src.python_modelica.simulations import progress
from tests.support.circuits import circuit


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "work"
    store = projects.ProjectStore(root)
    data = circuit("V1", "R1", "GND1", "GND2", wires=[
        ("V1.p", "R1.p"), ("V1.n", "GND1.p"), ("GND2.p", "R1.n"),
    ])
    data["settings"] = {"time_step": 0.001, "end_time": 0.002, "solver": "euler"}
    saved = store.create("", "接地 回路", data)
    app = Flask(__name__)
    app.testing = True
    app.register_blueprint(projects.create_projects_blueprint(root))
    body = {"path": saved["path"], "revision": saved["revision"]}
    return app.test_client(), root / saved["path"], body


def test_run_grounded_project(project):
    client, folder, body = project
    response = client.post("/api/projects/run", json=body)
    assert response.status_code == 200
    assert response.json == {"result": "result.npz"}
    with np.load(folder / response.json["result"], allow_pickle=False) as result:
        np.testing.assert_allclose(result["time"], [0, 0.001, 0.002])
        for key, value in {"GND1_v": 0, "GND2_v": 0, "GND1_i": -0.12,
                           "GND2_i": 0.12, "R1_i": 0.12, "R1_v": 12}.items():
            np.testing.assert_allclose(result[key], value)


def test_progress_is_scoped_to_running_project_and_removed_on_failure(project, monkeypatch):
    client, folder, body = project
    (folder.parent / "other").mkdir()
    snapshot = None

    def read(path=body["path"]):
        response = client.get("/api/projects/progress", query_string={"path": path})
        assert response.status_code == 200 and response.cache_control.no_store
        return response.json["progress"]

    def failed_run(args, *, env, **kwargs):
        nonlocal snapshot
        snapshot = Path(env[progress.PROGRESS_ENV])
        assert read() is None
        progress.RunProgress(snapshot).report(25, 100)
        assert read() == {"completed": 25, "total": 100}
        assert read("other") is None
        return subprocess.CompletedProcess(args, 1, "", "Failed")

    monkeypatch.setattr(projects.subprocess, "run", failed_run)
    assert read() is None
    assert client.post("/api/projects/run", json=body).status_code == 422
    assert read() is None
    assert snapshot is not None and not snapshot.exists()
    assert client.get("/api/projects/progress?path=..").status_code == 400


def test_progress_throttles_updates_and_always_reports_the_last_step(tmp_path, monkeypatch):
    clock = iter([0.0, 0.01, 1.0, 1.01, 1.02])
    monkeypatch.setattr(progress, "monotonic", lambda: next(clock))
    state = progress.RunProgress(tmp_path / "progress.json")
    state.report(0, 10)
    state.report(1, 10)
    assert state.read() == {"completed": 0, "total": 10}
    state.report(9, 10)
    assert state.read() == {"completed": 9, "total": 10}
    state.report(10, 10)
    assert state.read() == {"completed": 10, "total": 10}
    state.report(0, 0)
    assert state.read() == {"completed": 0, "total": 0}


def test_run_rejects_stale_revisions_and_invalid_paths(project, monkeypatch):
    client, folder, body = project

    def unexpected_run(*args, **kwargs):
        pytest.fail("Invalid project reached the Python process")

    monkeypatch.setattr(projects.subprocess, "run", unexpected_run)
    url = "/api/projects/run"
    assert client.post(url, json={**body, "revision": "old"}).status_code == 409
    (folder.parent / "alias").symlink_to(folder, target_is_directory=True)
    for path in ["", "..", "alias", str(folder), "name/../other"]:
        assert client.post(url, json={**body, "path": path}).status_code in (400, 404)
    for name in ("run.py", "diagram_to_sympy_physical.py"):
        script = folder / name
        backup = script.rename(script.with_suffix(".old"))
        assert client.post(url, json=body).status_code == 400
        script.symlink_to(backup)
        assert client.post(url, json=body).status_code == 400
        backup.replace(script)


def test_run_reports_stderr_and_releases_project(project, monkeypatch):
    client, folder, body = project
    url = "/api/projects/run"
    message = "Traceback ...\nValueError: 電圧を確認してください"

    def fail_run(args, *, cwd, **kwargs):
        assert args[-1] == "run.py" and cwd == folder
        assert client.post(url, json=body).status_code == 409
        current = client.get("/api/projects", query_string={"path": body["path"]}).json
        assert client.put("/api/projects", json=current).status_code == 409
        return subprocess.CompletedProcess(args, 1, "", message + "\n")

    monkeypatch.setattr(projects.subprocess, "run", fail_run)
    response = client.post(url, json=body)
    assert response.status_code == 422 and response.json == {"error": message}
    current = client.get("/api/projects", query_string={"path": body["path"]}).json
    assert client.put("/api/projects", json=current).status_code == 200


def test_previous_output_does_not_count_as_a_successful_run(project):
    client, folder, body = project
    (folder / "run.py").write_text("print('old runner')")
    (folder / "result.npz").write_bytes(b"previous")
    response = client.post("/api/projects/run", json=body)
    assert response.status_code == 422
    assert "保存し直して" in response.json["error"]
