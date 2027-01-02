"""Route links to existing desktop windows without discarding edits."""

from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")
from PySide6.QtCore import Qt, QUrl

from src.python_modelica.desktop import Desktop


@pytest.fixture
def desktop():
    window = Mock(editor_port=5000)
    window.viewers = {5001: window.viewer, 5002: window.mechanism}
    for view in window.viewers.values():
        view.isMinimized.return_value = False
        view.url.return_value = QUrl()
    return window


def follow(desktop, address):
    request = Mock()
    request.requestedUrl.return_value = QUrl(address)
    Desktop.open_window(desktop, request)


def test_failed_editor_load_exits_without_signaling_ready(desktop, monkeypatch, capsys):
    app = Mock()
    monkeypatch.setattr("src.python_modelica.desktop.QApplication", app)
    Desktop.show_editor(desktop, False)
    desktop.show.assert_not_called()
    assert not capsys.readouterr().out
    app.exit.assert_called_once_with(1)


def test_return_to_editor_restores_window_without_navigating(desktop):
    desktop.isMinimized.return_value = True
    desktop.windowState.return_value = Qt.WindowMinimized | Qt.WindowMaximized
    follow(desktop, "http://127.0.0.1:5000/")
    desktop.setWindowState.assert_called_once_with(Qt.WindowMaximized)
    desktop.activateWindow.assert_called_once()
    desktop.editor.load.assert_not_called()


def test_keep_editor_open_during_compile(desktop, monkeypatch):
    message = Mock()
    monkeypatch.setattr(
        "src.python_modelica.desktop.QMessageBox.information", message)
    desktop.locale = "ja"
    Desktop.confirm_close(desktop, "compiling")
    message.assert_called_once_with(desktop, "コンパイル中", "コンパイルの終了後に閉じてください。")
    desktop.close.assert_not_called()


@pytest.mark.parametrize("port", [5001, 5002])
def test_reuse_viewer_for_same_project(desktop, port):
    view = desktop.viewers[port]
    root = f"http://127.0.0.1:{port}/"
    follow(desktop, root)
    view.load.assert_called_once_with(QUrl(root))
    view.reset_mock()
    # The viewer updates its own URL when a different project is selected.
    view.url.return_value = QUrl(root + "?path=作業%2FA+B%26C")
    follow(desktop, root + "?path=作業%2FA%20B%26C")
    view.activateWindow.assert_called_once()
    view.load.assert_not_called()
    follow(desktop, root + "?path=other")
    view.load.assert_called_once_with(QUrl(root + "?path=other"))


@pytest.mark.parametrize("address", [
    "https://127.0.0.1:5001/",
    "http://localhost:5001/",
    "http://127.0.0.1:5003/",
    "http://127.0.0.1:5000/?path=other",
    "http://127.0.0.1:5001/api/results",
    "http://127.0.0.1:5002/?path=one&path=two",
    "http://127.0.0.1:5002/?unexpected=1",
])
def test_ignore_unexpected_navigation(desktop, address):
    follow(desktop, address)
    assert not desktop.mock_calls
