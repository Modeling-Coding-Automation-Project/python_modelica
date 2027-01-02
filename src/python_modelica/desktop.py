"""Windows desktop host for the prebuilt editor and both viewers."""

from contextlib import ExitStack, contextmanager
import logging
from pathlib import Path
from queue import Queue
from secrets import token_hex
import sys
from threading import Thread
from urllib.parse import parse_qsl

from flask import request
from PySide6.QtCore import QFile, QSettings, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QIcon, QShortcut
from PySide6.QtNetwork import QNetworkCookie
from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow, QMessageBox
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineUrlRequestInterceptor
from PySide6.QtWebEngineWidgets import QWebEngineView
from werkzeug.serving import make_server

from . import desktop_debug
from .app import EDITOR_CATALOG, HERE, THEME_COOKIE, create_app, create_mechanism_app, create_viewer_app
from .editor import EditorBridge
from .i18n import COOKIE, DEFAULT, LANGUAGES, tr, use_language
from .projects import DesktopProjectStore

HELP_PATH = "/help/documents/README.html"
BLOCK_HELP_PATHS = frozenset(block["helpPath"] for block in EDITOR_CATALOG)


class LocalRequests(QWebEngineUrlRequestInterceptor):
    """Only this process's WebEngine windows can use the local servers."""

    def __init__(self, ports, token, parent):
        super().__init__(parent)
        self.ports = ports
        self.token = token.encode("ascii")

    def interceptRequest(self, info):
        url = info.requestUrl()
        if url.scheme() == "http" and url.host() == "127.0.0.1" and url.port() in self.ports:
            info.setHttpHeader(b"X-Modelica-Session", self.token)
        elif url.scheme() not in ("about", "blob", "data"):
            info.block(True)


@contextmanager
def serve(store, token, *, debug=False):
    """Bind private ports first so multiple desktop instances can coexist."""
    bridge = EditorBridge()

    def authorize():
        if request.headers.get("X-Modelica-Session") != token:
            return "", 403

    def javascript_type(response):
        # An association in the Windows registry can override the .js MIME type.
        if request.path.endswith(".js") and response.status_code == 200:
            response.mimetype = "text/javascript"
        return response

    def start(stack, name, app):
        app.config["TRUSTED_HOSTS"] = ["127.0.0.1"]
        app.before_request(authorize)
        app.after_request(javascript_type)
        if debug:
            app.config["DESKTOP_DIAGNOSTICS"] = True
            desktop_debug.trace_requests(app, name)
        server = stack.enter_context(make_server(
            "127.0.0.1", 0, app, threaded=True))
        thread = Thread(target=server.serve_forever, args=(0.1,), daemon=True)
        thread.start()
        stack.callback(thread.join)
        stack.callback(server.shutdown)
        return server.server_port

    with ExitStack() as stack:
        viewer_port = start(stack, "viewer", create_viewer_app(
            store, build=False, bridge=bridge))
        mechanism_port = start(stack, "mechanism", create_mechanism_app(
            store, build=False, bridge=bridge))
        editor_port = start(stack, "editor", create_app(
            store, viewer_port, mechanism_port=mechanism_port, bridge=bridge))
        bridge.ports.update(editor=editor_port,
                            viewer=viewer_port, mechanism=mechanism_port)
        yield editor_port, viewer_port, mechanism_port


def _viewer_project(url: QUrl) -> str | None:
    """Accept only the viewer's optional path, decoded as in URLSearchParams."""
    query = parse_qsl(url.query(QUrl.FullyEncoded), keep_blank_values=True)
    if not query:
        return ""
    if len(query) == 1 and query[0][0] == "path":
        return query[0][1]
    return None


def _move_to_trash(folder: Path) -> bool:
    """Ask the OS to recycle the entire project, with no permanent-delete fallback."""
    return QFile(folder.as_posix()).moveToTrash()


class EditorPage(QWebEnginePage):
    def chooseFiles(self, mode, old_files, mime_types):
        # Use the same starting folder for the editor's JSON input and native dialogs.
        if mode != QWebEnginePage.FileSelectionMode.FileSelectOpen or "application/json" not in mime_types:
            return super().chooseFiles(mode, old_files, mime_types)
        window = self.parent()
        with use_language(window.locale):
            selected, _ = QFileDialog.getOpenFileName(
                window, tr("editor.import"), str(window.directory), "JSON (*.json)")
        if not selected:
            return []
        window.directory = Path(selected).parent
        return [selected]


class HelpWindow(QWebEngineView):
    """Keep the manual on the editor's authenticated local server."""

    def __init__(self, port):
        super().__init__()
        self.base = QUrl(f"http://127.0.0.1:{port}/help/")
        self.resize(1100, 820)
        self.titleChanged.connect(self.setWindowTitle)
        self.page().navigationRequested.connect(self.check_navigation)
        QShortcut("Alt+Left", self, self.back)
        QShortcut("Alt+Right", self, self.forward)
        QShortcut("Alt+Home", self, self.go_home)

    def go_home(self):
        self.load(self.base.resolved(QUrl(HELP_PATH)))

    def check_navigation(self, request):
        url = request.url()
        if (not self.base.isParentOf(url) or ".." in url.path().split("/")
                or "\\" in url.path()):
            request.reject()


class Desktop(QMainWindow):
    folder_requested = Signal(str, str, object)

    def __init__(self, *, debug=False):
        super().__init__()
        self.setWindowTitle("Python Modelica")
        self.resize(1440, 920)
        # Launcher.cs starts Python in the folder containing python_modelica.exe.
        self.directory = Path.cwd()
        self.editor = QWebEngineView(EditorPage(self), self)
        self.setCentralWidget(self.editor)
        self.viewer = QWebEngineView()
        self.viewer.resize(1280, 800)
        self.viewer.titleChanged.connect(self.viewer.setWindowTitle)
        self.mechanism = QWebEngineView()
        self.mechanism.resize(1280, 800)
        self.mechanism.titleChanged.connect(self.mechanism.setWindowTitle)
        self.help_window = None
        for name in ("editor", "viewer", "mechanism"):
            view = getattr(self, name)
            view.page().newWindowRequested.connect(self.open_window)
            if debug:
                desktop_debug.trace_view(view, name)
        self.editor.titleChanged.connect(self.setWindowTitle)
        self.folder_requested.connect(self.select_folder)
        self._closing = False
        self.settings = None if "--smoke-test" in sys.argv else QSettings(
            "Python Modelica", "Python Modelica")
        self.locale = self.settings.value(
            "language", DEFAULT) if self.settings else DEFAULT

    def start(self, editor_port, viewer_port, mechanism_port, token):
        self.editor_port = editor_port
        self.viewers = {viewer_port: self.viewer,
                        mechanism_port: self.mechanism}
        profile = QWebEngineProfile.defaultProfile()
        self._requests = LocalRequests(
            (editor_port, *self.viewers), token, self)
        profile.setUrlRequestInterceptor(self._requests)
        profile.downloadRequested.connect(self.download)
        url = QUrl(f"http://127.0.0.1:{editor_port}/")
        # The default WebEngine profile is temporary. Restore the user's UI preferences.
        cookies = profile.cookieStore()
        cookies.cookieAdded.connect(self.cookie_added)

        def restore(name, value):
            cookie = QNetworkCookie(name.encode(), value.encode())
            cookie.setPath("/")
            cookies.setCookie(cookie, url)

        if self.locale in LANGUAGES and self.locale != DEFAULT:
            restore(COOKIE, self.locale)
        if self.settings and self.settings.value("theme") == "dark":
            restore(THEME_COOKIE, "dark")
        self.editor.loadFinished.connect(
            self.show_editor, Qt.ConnectionType.SingleShotConnection)
        self.editor.load(url)

    @Slot(bool)
    def show_editor(self, ok):
        if not ok:
            print("Could not load the editor", file=sys.stderr, flush=True)
            QApplication.exit(1)
            return
        self.show()
        # The Windows launcher reads this line from the redirected stdout pipe.
        print("Python Modelica editor shown", flush=True)

    def cookie_added(self, cookie):
        name = bytes(cookie.name())
        code = bytes(cookie.value()).decode("ascii", errors="replace")
        if name == COOKIE.encode() and code in LANGUAGES:
            self.locale = code
            if self.settings:
                self.settings.setValue("language", code)
        elif name == THEME_COOKIE.encode() and code in ("light", "dark") and self.settings:
            self.settings.setValue("theme", code)

    def open_window(self, event):
        url = event.requestedUrl()
        if (url.scheme() != "http" or url.host() != "127.0.0.1" or url.userInfo()
                or url.port() not in (self.editor_port, *self.viewers) or url.hasFragment()):
            return
        # Only the editor's inspector can request an individual catalog page.
        block_help = url.port() == self.editor_port and url.path() in BLOCK_HELP_PATHS
        if not url.hasQuery() and (url.path() == HELP_PATH or block_help):
            if self.help_window is None:
                self.help_window = HelpWindow(self.editor_port)
            window = self.help_window
            if not block_help:
                window.go_home()
            elif window.url() != url:
                window.load(url)
        elif url.path() != "/":
            return
        elif url.port() == self.editor_port and not url.hasQuery():
            # The editor owns unsaved changes. Returning to it must never navigate.
            window = self
        elif url.port() in self.viewers:
            project = _viewer_project(url)
            if project is None:
                return
            window = self.viewers[url.port()]
            current = window.url()
            if current.port() != url.port() or _viewer_project(current) != project:
                window.load(url)
        else:
            return
        if window.isMinimized():
            window.setWindowState(window.windowState() & ~Qt.WindowMinimized)
        window.show()
        window.raise_()
        window.activateWindow()

    def download(self, item):
        parent = next((view for view in self.viewers.values()
                      if view.isActiveWindow()), self)
        extensions = {"video/mp4": ".mp4", "video/x-msvideo": ".avi"}
        suffix = extensions.get(item.mimeType())
        with use_language(self.locale):
            destination, _ = QFileDialog.getSaveFileName(
                parent, tr("app.saveFile"), str(
                    self.directory / item.downloadFileName()),
                f"{suffix[1:].upper()} (*{suffix})" if suffix else "")
            if destination and suffix and not destination.lower().endswith(suffix):
                # The file is already encoded. Correct the other video extension
                # but keep ordinary dots in names such as flight.v2.
                if Path(destination).suffix.lower() in extensions.values():
                    destination = str(Path(destination).with_suffix(suffix))
                else:
                    destination += suffix
                # The dialog's overwrite check covered the original name only.
                if Path(destination).exists():
                    replace = tr("mechanism.videoReplace",
                                 name=Path(destination).name)
                    if QMessageBox.question(parent, tr("app.saveFile"), replace) != QMessageBox.Yes:
                        return
        if destination:
            self.directory = Path(destination).parent
            item.setDownloadDirectory(str(self.directory))
            item.setDownloadFileName(Path(destination).name)
            item.accept()

    def pick_folder(self, mode):
        # The Flask worker waits for the native dialog on the Qt GUI thread.
        reply = Queue(maxsize=1)
        title = tr("app.openFolder" if mode == "open" else "app.chooseParent")
        self.folder_requested.emit(mode, title, reply)
        return reply.get()

    @Slot(str, str, object)
    def select_folder(self, mode, title, reply):
        selected = QFileDialog.getExistingDirectory(
            self, title, str(self.directory))
        if selected:
            self.directory = Path(
                selected).parent if mode == "open" else Path(selected)
        reply.put(Path(selected) if selected else None)

    def closeEvent(self, event):
        if self._closing:
            self.viewer.close()
            self.mechanism.close()
            if self.help_window is not None:
                self.help_window.close()
            return
        event.ignore()
        self.editor.page().runJavaScript("""(() => {
            if (document.querySelector('#compile[aria-busy=true]')) return 'compiling'
            if (document.querySelector('#run[aria-busy=true]')) return 'running'
            const field = document.querySelector('#inspector input:focus')
            return document.querySelector('#status.dirty, #inspector input:invalid') ||
                (field && field.value !== field.defaultValue) ? 'dirty' : 'ready'
        })()""", self.confirm_close)

    def confirm_close(self, status):
        with use_language(self.locale):
            if status == "compiling":
                QMessageBox.information(
                    self, tr("app.compiling"), tr("app.waitCompile"))
                return
            if status == "running":
                QMessageBox.information(
                    self, tr("app.running"), tr("app.wait"))
                return
            if status == "dirty":
                question = QMessageBox(QMessageBox.Question, tr(
                    "app.unsaved"), tr("app.discard"), parent=self)
                discard = question.addButton(
                    tr("app.quit"), QMessageBox.DestructiveRole)
                cancel = question.addButton(
                    tr("app.cancel"), QMessageBox.RejectRole)
                question.setDefaultButton(cancel)
                question.exec()
                if question.clickedButton() != discard:
                    return
        self._closing = True
        self.close()


def main():
    logging.getLogger("werkzeug").setLevel(logging.WARNING)
    debug = "--debug" in sys.argv
    if debug:
        desktop_debug.start_logging()
    app = QApplication([sys.argv[0]])
    app.setApplicationName("Python Modelica")
    app.setWindowIcon(QIcon(str(HERE / "static" / "logo.jpeg")))
    window = Desktop(debug=debug)
    with ExitStack() as stack:
        pick_folder = window.pick_folder
        if "--smoke-test" in sys.argv:
            from .desktop_smoke import SmokeTest
            check = stack.enter_context(SmokeTest(window))
            pick_folder = check.pick_folder
        token = token_hex(32)
        store = DesktopProjectStore(
            pick_folder, move_to_trash=_move_to_trash, debug=debug)
        ports = stack.enter_context(serve(store, token, debug=debug))
        window.start(*ports, token)
        return app.exec()


if __name__ == "__main__":
    sys.exit(main())
