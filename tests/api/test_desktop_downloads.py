"""Check the native save dialog with the desktop dependencies installed."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")
from src.python_modelica import desktop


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
    item.downloadDirectory.return_value = str(tmp_path)
    item.downloadFileName.return_value = expected
    desktop.Desktop.download(SimpleNamespace(viewers={}, locale="ja"), item)
    assert save.call_args.args[-1] == dialog_filter
    item.setDownloadDirectory.assert_called_once_with(str(tmp_path))
    item.setDownloadFileName.assert_called_once_with(expected)
    item.accept.assert_called_once()


def test_avi_overwrite_can_be_declined_after_extension_is_added(tmp_path, monkeypatch):
    existing = tmp_path / "flight.avi"
    existing.touch()
    monkeypatch.setattr(desktop.QFileDialog, "getSaveFileName", lambda *_: (str(tmp_path / "flight"), ""))
    confirm = Mock(return_value=desktop.QMessageBox.No)
    monkeypatch.setattr(desktop.QMessageBox, "question", confirm)
    item = Mock()
    item.mimeType.return_value = "video/x-msvideo"
    item.downloadDirectory.return_value = str(tmp_path)
    item.downloadFileName.return_value = existing.name
    desktop.Desktop.download(SimpleNamespace(viewers={}, locale="en"), item)
    assert existing.name in confirm.call_args.args[-1]
    item.accept.assert_not_called()
