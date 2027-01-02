"""Opt-in desktop diagnostics. The launcher timestamps and persists stderr."""

import faulthandler
import logging
import platform
import sys
from time import perf_counter

from flask import g, request

log = logging.getLogger("python_modelica.desktop")


def start_logging():
    from PySide6 import __version__ as pyside_version
    from PySide6.QtCore import qVersion
    from PySide6.QtWebEngineCore import qWebEngineChromiumVersion, qWebEngineVersion

    logging.basicConfig(format="%(levelname)s [%(threadName)s] %(message)s")
    log.setLevel(logging.INFO)
    log.info("Desktop debug mode: Python %s, %s, faulthandler=%s", sys.version, platform.platform(),
             faulthandler.is_enabled())
    log.info("PySide6 %s, Qt %s, Qt WebEngine %s, Chromium %s", pyside_version, qVersion(),
             qWebEngineVersion(), qWebEngineChromiumVersion())


def trace_requests(app, name):
    # Only record route templates. URLs can contain project paths, and headers
    # include the desktop session credential.
    @app.before_request
    def begin():
        rule = request.url_rule.rule if request.url_rule else "<unmatched>"
        g.trace = (perf_counter(), f"{name} {request.method} {rule}")
        log.info("Begin %s", g.trace[1])

    @app.after_request
    def end(response):
        if "trace" in g:
            started, route = g.trace
            log.info("End %s status=%d %.1f ms", route,
                     response.status_code, (perf_counter() - started) * 1000)
        return response


def trace_view(view, name):
    from PySide6.QtWebEngineCore import QWebEngineScript

    page = view.page()
    view.loadStarted.connect(lambda: log.info("%s load started", name))
    view.loadFinished.connect(lambda ok: log.info("%s load finished ok=%s renderer pid=%d",
                                                  name, ok, page.renderProcessPid()))
    page.renderProcessTerminated.connect(
        lambda status, code: log.error("%s renderer terminated: %s code=%d (0x%08X)",
                                       name, status, code, code & 0xFFFFFFFF))
    # Qt forwards console messages to stderr. Record UI command names, never
    # typed text, element contents or project names.
    script = QWebEngineScript()
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
    script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
    script.setSourceCode("""
        (() => {
            const report = (...args) => console.info('[%s]', ...args);
            addEventListener('click', event => {
                const button = event.target.closest?.('button, #mechanism-link, #viewer-link');
                const action = button?.dataset.example || button?.dataset.action || button?.id;
                if (action && /^[a-zA-Z0-9_-]{1,64}$/.test(action)) report('click', action);
            }, true);
            addEventListener('error', e => report('error', e.error?.stack || e.message), true);
            addEventListener('unhandledrejection', e => report('rejection', e.reason?.stack || e.reason));
            for (const type of ['webglcontextlost', 'webglcontextrestored', 'webglcontextcreationerror'])
                addEventListener(type, e => report(type, e.statusMessage), true);
        })();
    """ % name)
    page.scripts().insert(script)
