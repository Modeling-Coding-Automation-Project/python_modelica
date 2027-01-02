"""Exercise Python execution through the same project endpoint as the editor."""

from concurrent.futures import ThreadPoolExecutor
from importlib.util import cache_from_source
import os
from pathlib import Path
from time import monotonic, sleep

import numpy as np
import pytest
from flask import Flask

from src.python_modelica import projects
from src.python_modelica.simulations import progress
from tests.support.circuits import circuit, series


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "work"
    store = projects.ProjectStore(root)
    data = circuit("V1", "R1", "GND1", "GND2", wires=[
        ("V1.p", "R1.p"), ("V1.n", "GND1.p"), ("GND2.p", "R1.n"),
    ])
    data["settings"] = {"time_step": 0.001,
                        "end_time": 0.002, "solver": "euler"}
    saved = store.create("", "接地 回路", data)
    app = Flask(__name__)
    app.testing = True
    app.register_blueprint(projects.create_projects_blueprint(root))
    body = {"path": saved["path"], "revision": saved["revision"]}
    return app.test_client(), root / saved["path"], body


def test_compile_prepares_scripts_and_keeps_last_result(project):
    client, folder, body = project
    result = folder / "result.npz"
    result.write_bytes(b"last result")
    endpoint = "/api/projects/compile"
    assert client.post(
        endpoint, json={**body, "revision": "old"}).status_code == 409
    response = client.post(endpoint, json={**body, "runId": "compile"})
    assert response.status_code == 200 and response.json["compiled"]
    assert response.json["elapsedSeconds"] > 0
    assert result.read_bytes() == b"last result"
    for name in ("run.py", "diagram_to_sympy_physical.py", "sympy_physical_simulator.py"):
        assert Path(cache_from_source(str(folder / name))).is_file()
    simulator = folder / "sympy_physical_simulator.py"
    stamp = simulator.stat().st_mtime_ns
    assert client.post("/api/projects/run", json=body).status_code == 200
    assert simulator.stat().st_mtime_ns == stamp
    with np.load(result) as data:
        np.testing.assert_allclose(data["R1_v"], 12)


def test_compile_rejects_legacy_runner_that_ignores_arguments(project):
    client, folder, body = project
    (folder / "run.py").write_text("from pathlib import Path\nPath('started').touch()\n")
    assert client.post("/api/projects/compile", json=body).status_code == 400
    assert not (folder / "started").exists()


def test_compile_checks_controller_without_running_it(tmp_path):
    store = projects.ProjectStore(tmp_path)
    diagram = series("R1", "C1")
    diagram["blocks"][0]["controller"] = {"write": ["V"]}
    saved = store.create("", "control", diagram)
    folder = tmp_path / "control"
    controller = folder / "controller.py"
    source = controller.read_bytes() + b"\nfrom pathlib import Path\nPath('first').touch()\n"
    controller.write_bytes(source)
    stamp = controller.stat()
    store.run("control", saved["revision"], compile_only=True)
    assert Path(cache_from_source(str(controller))).is_file()
    assert not (folder / "first").exists()
    # Even edits with unchanged mtime and size must supersede the cache.
    controller.write_bytes(source.replace(b"'first'", b"'other'"))
    os.utime(controller, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    store.run("control", saved["revision"])
    assert (folder / "other").exists() and not (folder / "first").exists()
    controller.write_bytes(b"invalid syntax\n")
    with pytest.raises(projects.SimulationError, match="controller.py"):
        store.run("control", saved["revision"], compile_only=True)


def test_run_grounded_project(project):
    client, folder, body = project
    response = client.post("/api/projects/run", json=body)
    assert response.status_code == 200
    assert response.json["result"] == "result.npz"
    assert response.json["elapsedSeconds"] > 0
    with np.load(folder / response.json["result"], allow_pickle=False) as result:
        np.testing.assert_allclose(result["time"], [0, 0.001, 0.002])
        for key, value in {"GND1_v": 0, "GND2_v": 0, "GND1_i": -0.12,
                           "GND2_i": 0.12, "R1_i": 0.12, "R1_v": 12}.items():
            np.testing.assert_allclose(result[key], value)


@pytest.mark.parametrize("threads", [None, "3"])
def test_existing_runner_inherits_openblas_default_only_in_child(project, monkeypatch, threads):
    client, folder, body = project
    if threads is None:
        monkeypatch.delenv("OPENBLAS_NUM_THREADS", raising=False)
    else:
        monkeypatch.setenv("OPENBLAS_NUM_THREADS", threads)
    # Simulate a project saved before run.py provided a default of its own.
    (folder / "run.py").write_text(
        "import os, numpy as np\n"
        f"np.savez(os.environ[{progress.RESULT_ENV!r}], time=[0.], threads=int(os.environ['OPENBLAS_NUM_THREADS']))\n"
    )
    response = client.post("/api/projects/run", json=body)
    assert response.status_code == 200
    with np.load(folder / response.json["result"]) as data:
        assert data["threads"] == int(threads or "1")
    assert os.environ.get("OPENBLAS_NUM_THREADS") == threads


def test_progress_is_scoped_to_running_project_and_removed_on_failure(project, monkeypatch):
    client, folder, body = project
    (folder.parent / "other").mkdir()
    (folder / "run.py").write_text("raise SystemExit('Failed')")
    spawn = projects.subprocess.Popen
    snapshot = None

    def read(path=body["path"]):
        response = client.get("/api/projects/progress",
                              query_string={"path": path})
        assert response.status_code == 200 and response.cache_control.no_store
        return response.json["progress"]

    def failed_run(args, *, env, **kwargs):
        nonlocal snapshot
        snapshot = Path(env[progress.PROGRESS_ENV])
        assert read() is None
        progress.RunProgress(snapshot).report(25, 100)
        assert read() == {"completed": 25, "total": 100}
        assert read("other") is None
        return spawn(args, env=env, **kwargs)

    monkeypatch.setattr(projects.subprocess, "Popen", failed_run)
    assert read() is None
    assert client.post("/api/projects/run", json=body).status_code == 422
    assert read() is None
    assert snapshot is not None and not snapshot.exists()
    assert client.get("/api/projects/progress?path=..").status_code == 400


def test_cancel_stops_only_the_matching_run_and_keeps_previous_result(project):
    client, folder, body = project
    cancel = "/api/projects/cancel"
    target = {"path": body["path"], "runId": "current"}
    assert client.post(cancel, json=target).json == {"cancelled": False}
    (folder.parent / "other").mkdir()
    archive = folder / "result.npz"
    archive.write_bytes(b"previous")
    (folder / "run.py").write_text(
        "from pathlib import Path\n"
        "import os, time\n"
        f"Path(os.environ[{progress.RESULT_ENV!r}]).write_bytes(b'partial')\n"
        "Path('running').touch()\n"
        "time.sleep(10)\n"
    )
    with ThreadPoolExecutor(max_workers=1) as pool:
        worker = client.application.test_client()
        pending = pool.submit(
            worker.post, "/api/projects/run", json={**body, **target})
        deadline = monotonic() + 5
        while not (folder / "running").exists():
            assert not pending.done() and monotonic() < deadline
            sleep(.01)
        assert client.get(
            "/api/folders", query_string={"path": body["path"]}).json["folders"] == []
        for other in ({**target, "path": "other"}, {**target, "runId": "previous"}):
            assert client.post(cancel, json=other).json == {"cancelled": False}
        response = client.post(cancel, json=target)
        assert response.status_code == 200 and response.json == {
            "cancelled": True}
        result = pending.result(timeout=3)
        assert result.status_code == 200 and result.json == {"cancelled": True}

    assert archive.read_bytes() == b"previous"
    assert not list(folder.glob(".pm-run-*"))
    assert client.post(cancel, json=target).json == {"cancelled": False}
    current = client.get(
        "/api/projects", query_string={"path": body["path"]}).json
    assert client.put("/api/projects", json=current).status_code == 200


def test_cancel_requires_project_and_run_id(project):
    client, _, body = project
    for invalid in ({"runId": "current"}, body, {**body, "runId": ""}, {**body, "runId": 1}):
        assert client.post("/api/projects/cancel",
                           json=invalid).status_code == 400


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

    monkeypatch.setattr(projects.subprocess, "Popen", unexpected_run)
    url = "/api/projects/run"
    assert client.post(
        url, json={**body, "revision": "old"}).status_code == 409
    (folder.parent / "alias").symlink_to(folder, target_is_directory=True)
    for path in ["", "..", "alias", str(folder), "name/../other"]:
        assert client.post(
            url, json={**body, "path": path}).status_code in (400, 404)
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
    (folder /
     "run.py").write_text(f"raise SystemExit({message!r})", encoding="utf-8")
    spawn = projects.subprocess.Popen

    def fail_run(args, *, cwd, **kwargs):
        assert args[-1] == "run.py" and cwd == folder
        assert client.post(url, json=body).status_code == 409
        current = client.get(
            "/api/projects", query_string={"path": body["path"]}).json
        assert client.put("/api/projects", json=current).status_code == 409
        return spawn(args, cwd=cwd, **kwargs)

    monkeypatch.setattr(projects.subprocess, "Popen", fail_run)
    response = client.post(url, json=body)
    assert response.status_code == 422 and response.json == {"error": message}
    current = client.get(
        "/api/projects", query_string={"path": body["path"]}).json
    assert client.put("/api/projects", json=current).status_code == 200


def test_previous_output_does_not_count_as_a_successful_run(project):
    client, folder, body = project
    (folder / "run.py").write_text("print('old runner')")
    (folder / "result.npz").write_bytes(b"previous")
    response = client.post("/api/projects/run", json=body)
    assert response.status_code == 422
    assert "保存し直して" in response.json["error"]


def test_isothermal_pressure_warning_reaches_editor_with_saved_results(tmp_path):
    data = circuit("Tank1")
    data["blocks"][0]["parameters"]["pressure"] = -101325
    data["settings"].update(end_time=0, isothermal_liquid={
                            "fluid": "Water", "pressure_check": "warning"})
    store = projects.ProjectStore(tmp_path)
    saved = store.create("", "water", data)
    result = store.run(saved["path"], saved["revision"])
    assert result["elapsedSeconds"] > 0
    assert "1.0 Pa" in result["warning"]
    with np.load(tmp_path / "water" / result["result"]) as measurements:
        assert measurements["Tank1_pA"][0] == -101325
