"""Run an end-to-end check inside the packaged application on Windows CI."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication


class SmokeTest:
    def __init__(self, window):
        self.window = window
        self.timer = QTimer(window)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(lambda: self.finish("画面の確認がタイムアウトしました。"))
        self.temp = TemporaryDirectory(prefix="Python Modelica ")
        self.folder = Path(self.temp.name) / "動作確認"
        self.folder.mkdir()

    def __enter__(self):
        print(
            f"Initial file dialog directory={self.window.directory}", file=sys.stderr, flush=True)
        self.timer.start(90000)
        self.window.editor.loadFinished.connect(self.editor_loaded)
        self.window.viewer.loadFinished.connect(self.viewer_loaded)
        return self

    def __exit__(self, *_):
        self.temp.cleanup()

    def pick_folder(self, mode):
        return self.folder if mode == "parent" else None

    def editor_loaded(self, ok):
        if not ok:
            return self.finish("エディターを起動できません。")
        self.window.editor.page().runJavaScript("""(() => {
            document.querySelector('#lang-toggle').click()
            document.querySelector('[data-lang=en]').click()
            document.querySelector('[data-menu=View]').click()
            document.querySelector('[data-action=darkMode]').click()
            document.querySelector('[data-action=examples]').click()
            document.querySelector('#dialog[open] [data-example=boost]').click()
            document.querySelector('#run').click()
            const save = setInterval(() => {
                const input = document.querySelector('#dirname')
                if (!input) return
                clearInterval(save)
                input.value = '昇圧 回路'
                document.querySelector('#submit').click()
            }, 100)
        })()""")
        self.poll_editor()

    def poll_editor(self):
        self.window.editor.page().runJavaScript("""
            document.querySelector('#run-error, #error')?.textContent ||
            (document.querySelector('#status').innerText.includes('Run complete') ? 'done' : '')
        """, self.editor_status)

    def editor_status(self, status):
        if status == "done":
            if not (self.folder / "昇圧 回路" / "result.npz").is_file():
                return self.finish("result.npz がありません。")
            self.window.editor.page().runJavaScript(
                "document.querySelector('#viewer-link').click()")
        elif status:
            self.finish(status)
        else:
            QTimer.singleShot(200, self.poll_editor)

    def viewer_loaded(self, ok):
        if not ok:
            return self.finish("可視化画面を起動できません。")
        self.poll_viewer()

    def poll_viewer(self):
        self.window.viewer.page().runJavaScript("""(() => {
            if (document.documentElement.lang !== 'en') return false
            if (document.documentElement.dataset.theme !== 'dark') return false
            const signal = document.querySelector('#list input[value="R1_v"]')
            if (signal && !signal.checked) signal.click()
            return !!document.querySelector('#graphs .plot')?.data?.[0]?.y?.length
        })()""", self.viewer_status)

    def viewer_status(self, plotted):
        if not plotted:
            QTimer.singleShot(200, self.poll_viewer)
            return
        self.window.viewer.page().runJavaScript(
            """document.querySelector('a[href="/help/documents/README.html"]').click()""")
        self.poll_help()

    def poll_help(self):
        view = self.window.help_window
        if view is None or not view.isVisible():
            QTimer.singleShot(200, self.poll_help)
            return
        view.page().runJavaScript(
            """Boolean(document.querySelector('a[href$="guides/editor.html"]'))""", self.help_status)

    def help_status(self, ready):
        if ready:
            self.finish()
        else:
            QTimer.singleShot(200, self.poll_help)

    def finish(self, error=None):
        self.timer.stop()
        print(error or "Desktop smoke test passed", file=sys.stderr, flush=True)
        QApplication.exit(1 if error else 0)
