"""The browser CLI opens one saved project without extending the workspace."""

import gzip
import sys
from pathlib import Path

import pytest

from src.python_modelica import app
from src.python_modelica.i18n import tr
from src.python_modelica.projects import ProjectStore
from tests.support.circuits import circuit


def test_editor_startup_compresses_the_same_page_when_gzip_is_accepted(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "build_frontend", lambda: None)
    client = app.create_app(tmp_path, initial_project="実験/回路 A").test_client()
    plain = client.get("/")
    compressed = client.get(
        "/", headers={"Accept-Encoding": "gzip, deflate, br"})
    assert plain.status_code == compressed.status_code == 200
    assert not plain.content_encoding and compressed.content_encoding == "gzip"
    assert "Accept-Encoding" in plain.vary and "Accept-Encoding" in compressed.vary
    assert "Cookie" in compressed.vary
    assert compressed.content_length == len(compressed.data) < len(plain.data)
    assert gzip.decompress(compressed.data) == plain.data
    declined = client.get(
        "/", headers={"Accept-Encoding": "gzip;q=0, identity"})
    assert not declined.content_encoding and declined.data == plain.data


def test_relative_project_keeps_workspace_and_nested_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    root = tmp_path / "work"
    monkeypatch.setattr(app, "DEFAULT_ROOT", root)
    (root / "実験").mkdir(parents=True)
    saved = ProjectStore(root).create("実験", "回路 A", circuit("R1"))
    for workspace in (None, root):
        empty, path = app._startup_project(workspace, None)
        assert empty.root == root and path is None
        store, path = app._startup_project(workspace, Path("work/実験/回路 A"))
        assert store.root == root and path == saved["path"]
        assert store.load(path) == saved


def test_external_project_limits_all_three_screens_to_its_folder(tmp_path):
    parent = ProjectStore(tmp_path)
    for name in ("回路", "other"):
        parent.create("", name, circuit())
        (tmp_path / name / "result.npz").touch()
    store, path = app._startup_project(None, tmp_path / "回路")
    assert store.folders()["path"] == path == "回路"
    assert list(store.diagram_folders()) == list(
        store.result_folders()) == [(path, tmp_path / path)]
    with pytest.raises(PermissionError):
        store.load("other")
    with pytest.raises(PermissionError):
        store.delete("", "other")
    with pytest.raises(PermissionError):
        store.create("", "outside", circuit())
    child = store.create(path, "child", circuit())
    assert child["path"] == "回路/child"
    store.delete(path, "child")
    assert not (tmp_path / path / "child").exists()


@pytest.mark.parametrize("contents, message", [
    (None, "server.folderMissing"), ("{",
                                     "server.diagramRead"), ("{}", "server.diagramArrays"),
])
def test_cli_rejects_missing_or_invalid_diagram_before_serving(tmp_path, monkeypatch, capsys, contents, message):
    if contents is not None:
        (tmp_path / "diagram.json").write_text(contents)
    monkeypatch.setattr(sys, "argv", ["run_python_modelica.py", str(tmp_path)])
    with pytest.raises(SystemExit) as error:
        app.main()
    assert error.value.code == 2
    assert tr(message) in capsys.readouterr().err
    assert not (tmp_path / "run.py").exists()


def test_cli_respects_explicit_root(tmp_path, monkeypatch, capsys):
    ProjectStore(tmp_path).create("", "outside", circuit())
    root = tmp_path / "work"
    monkeypatch.setattr(sys, "argv", [
        "run_python_modelica.py", "--root", str(
            root), str(tmp_path / "outside"),
    ])
    with pytest.raises(SystemExit) as error:
        app.main()
    assert error.value.code == 2
    assert str(root) in capsys.readouterr().err
