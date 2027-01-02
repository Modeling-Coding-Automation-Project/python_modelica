"""Route links to existing desktop windows without discarding edits."""

from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")
from PySide6.QtCore import Qt, QUrl

from src.python_modelica.desktop import Desktop, HelpWindow


@pytest.fixture
def desktop():
    window = Mock(editor_port=5000)
    window.viewers = {5001: window.viewer, 5002: window.mechanism}
    window.help_window = None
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


def test_help_reuses_its_own_window_from_all_screens(desktop, monkeypatch):
    factory = Mock()
    monkeypatch.setattr("src.python_modelica.desktop.HelpWindow", factory)
    help_view = factory.return_value
    help_view.isMinimized.return_value = False
    for port in (5000, 5001, 5002):
        follow(desktop, f"http://127.0.0.1:{port}/help/documents/README.html")
    factory.assert_called_once_with(5000)
    assert help_view.go_home.call_count == help_view.activateWindow.call_count == 3
    for view in (desktop.editor, desktop.viewer, desktop.mechanism):
        view.load.assert_not_called()
    desktop._closing = True
    Desktop.closeEvent(desktop, Mock())
    help_view.close.assert_called_once()


def test_block_references_reuse_help_window_and_preserve_editor(desktop, monkeypatch):
    factory = Mock()
    monkeypatch.setattr("src.python_modelica.desktop.HelpWindow", factory)
    help_view = factory.return_value
    help_view.isMinimized.return_value = False
    help_view.url.return_value = QUrl()
    root = "http://127.0.0.1:5000/help/documents/reference/blocks/"
    for path in ("Electrical/Analog/Basic/Resistor.html", "Blocks/Routing/Port.html",
                 "Blocks/Subsystems/Subsystem.html"):
        follow(desktop, root + path)
        help_view.load.assert_called_once_with(QUrl(root + path))
        help_view.url.return_value = QUrl(root + path)
        help_view.load.reset_mock()
        # Returning to the same page must keep the user's scroll position.
        follow(desktop, root + path)
        help_view.load.assert_not_called()
    help_view.go_home.assert_not_called()
    follow(desktop, "http://127.0.0.1:5000/help/documents/README.html")
    help_view.go_home.assert_called_once()
    factory.assert_called_once_with(5000)
    desktop.editor.load.assert_not_called()


@pytest.mark.parametrize("address,allowed", [
    ("http://127.0.0.1:5000/help/documents/guides/editor.html#操作", True),
    ("http://127.0.0.1:5000/help/documents/guides/contact.json", True),
    ("http://127.0.0.1:5000/api/projects", False),
    ("http://127.0.0.1:5000/help/%2e%2e/api/projects", False),
    ("http://127.0.0.1:5001/help/documents/README.html", False),
    ("https://example.com/help/documents/README.html", False),
    ("file:///help/documents/README.html", False),
])
def test_help_only_navigates_inside_manual(address, allowed):
    window = Mock(base=QUrl("http://127.0.0.1:5000/help/"))
    request = Mock()
    request.url.return_value = QUrl(address)
    HelpWindow.check_navigation(window, request)
    assert request.reject.called == (not allowed)


@pytest.mark.parametrize("address", [
    "https://127.0.0.1:5001/",
    "http://localhost:5001/",
    "http://127.0.0.1:5003/",
    "http://127.0.0.1:5000/?path=other",
    "http://127.0.0.1:5001/api/results",
    "http://127.0.0.1:5002/?path=one&path=two",
    "http://127.0.0.1:5002/?unexpected=1",
    "http://127.0.0.1:5003/help/documents/README.html",
    "http://127.0.0.1:5000/help/documents/README.html?path=x",
    "http://127.0.0.1:5001/help/documents/README.html#fragment",
    "http://127.0.0.1:5002/help/documents/guides/editor.html",
    "http://127.0.0.1:5000/help/documents/reference/blocks/Unknown.html",
    "http://127.0.0.1:5000/help/documents/reference/blocks/Blocks/Routing/Port.html?path=x",
    "http://127.0.0.1:5000/help/documents/reference/blocks/Blocks/Routing/Port.html#fragment",
    "http://127.0.0.1:5001/help/documents/reference/blocks/Blocks/Routing/Port.html",
])
def test_ignore_unexpected_navigation(desktop, address):
    follow(desktop, address)
    assert not desktop.mock_calls
