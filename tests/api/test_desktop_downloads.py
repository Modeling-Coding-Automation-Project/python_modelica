"""Check the native file dialogs with the desktop dependencies installed."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")
from src.python_modelica import desktop


@pytest.mark.parametrize("mode", ["open", "parent"])
def test_project_picker_remembers_directory_and_ignores_cancel(tmp_path, monkeypatch, mode):
    window = SimpleNamespace(directory=tmp_path)
    folder = tmp_path / "試作"
    selected = folder / "回路" if mode == "open" else folder
    picker = Mock(side_effect=[str(selected), ""])
    monkeypatch.setattr(desktop.QFileDialog, "getExistingDirectory", picker)
    reply = Mock()
    desktop.Desktop.select_folder(window, mode, "title", reply)
    picker.assert_called_once_with(window, "title", str(tmp_path))
    reply.put.assert_called_once_with(selected)
    desktop.Desktop.select_folder(window, mode, "title", reply)
    picker.assert_called_with(window, "title", str(folder))
    reply.put.assert_called_with(None)
    assert window.directory == folder


def test_import_json_uses_session_directory(tmp_path, monkeypatch):
    window = SimpleNamespace(directory=tmp_path, locale="en")
    page = Mock()
    page.parent.return_value = window
    selected = tmp_path / "試作" / "diagram.json"
    picker = Mock(side_effect=[(str(selected), ""), ("", "")])
    monkeypatch.setattr(desktop.QFileDialog, "getOpenFileName", picker)
    args = (page, desktop.QWebEnginePage.FileSelectionMode.FileSelectOpen, [], [
            "application/json", ".json"])
    assert desktop.EditorPage.chooseFiles(*args) == [str(selected)]
    picker.assert_called_once_with(
        window, "Import JSON", str(tmp_path), "JSON (*.json)")
    assert desktop.EditorPage.chooseFiles(*args) == []
    assert picker.call_args.args[2] == str(selected.parent)
    assert window.directory == selected.parent


@pytest.mark.parametrize("mime,dialog_filter,name,expected", [
    ("video/x-msvideo", "AVI (*.avi)", "機構", "機構.avi"),
    ("video/x-msvideo", "AVI (*.avi)", "機構.AVI", "機構.AVI"),
    ("video/x-msvideo", "AVI (*.avi)", "flight.mp4", "flight.avi"),
    ("video/mp4", "MP4 (*.mp4)", "flight", "flight.mp4"),
    ("video/mp4", "MP4 (*.mp4)", "flight.v2", "flight.v2.mp4"),
    ("application/json", "", "diagram.json", "diagram.json"),
])
def test_download_format(tmp_path, monkeypatch, mime, dialog_filter, name, expected):
    save = Mock(return_value=(str(tmp_path / name), dialog_filter))
    monkeypatch.setattr(desktop.QFileDialog, "getSaveFileName", save)
    item = Mock()
    item.mimeType.return_value = mime
    item.downloadFileName.return_value = expected
    window = SimpleNamespace(viewers={}, locale="ja",
                             directory=tmp_path / "bin")
    desktop.Desktop.download(window, item)
    assert save.call_args.args[2] == str(tmp_path / "bin" / expected)
    assert save.call_args.args[-1] == dialog_filter
    assert window.directory == tmp_path
    item.setDownloadDirectory.assert_called_once_with(str(tmp_path))
    item.setDownloadFileName.assert_called_once_with(expected)
    item.accept.assert_called_once()


def test_avi_overwrite_can_be_declined_after_extension_is_added(tmp_path, monkeypatch):
    existing = tmp_path / "flight.avi"
    existing.touch()
    monkeypatch.setattr(desktop.QFileDialog, "getSaveFileName",
                        lambda *_: (str(tmp_path / "flight"), ""))
    confirm = Mock(return_value=desktop.QMessageBox.No)
    monkeypatch.setattr(desktop.QMessageBox, "question", confirm)
    item = Mock()
    item.mimeType.return_value = "video/x-msvideo"
    item.downloadFileName.return_value = existing.name
    window = SimpleNamespace(viewers={}, locale="en",
                             directory=tmp_path / "bin")
    desktop.Desktop.download(window, item)
    assert existing.name in confirm.call_args.args[-1]
    assert window.directory == tmp_path / "bin"
    item.accept.assert_not_called()
