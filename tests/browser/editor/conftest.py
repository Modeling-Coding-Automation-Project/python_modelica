"""Linked editor and viewer servers shared by the editor tests."""

from threading import Thread

import pytest
from werkzeug.serving import make_server

from src.python_modelica.app import create_app, create_mechanism_app, create_viewer_app
from src.python_modelica.editor import EditorBridge


@pytest.fixture(scope="package")
def server(tmp_path_factory):
    root = tmp_path_factory.mktemp("projects")
    (root / "作業").mkdir()
    bridge = EditorBridge()
    viewer_app = create_viewer_app(root, build=False, bridge=bridge)
    mechanism_app = create_mechanism_app(root, build=False, bridge=bridge)
    with make_server("127.0.0.1", 0, viewer_app, threaded=True) as viewer, \
            make_server("127.0.0.1", 0, mechanism_app, threaded=True) as mechanism:
        app = create_app(root, viewer_port=viewer.server_port,
                         mechanism_port=mechanism.server_port, bridge=bridge)
        with make_server("127.0.0.1", 0, app, threaded=True) as http:
            bridge.ports.update(
                editor=http.server_port, viewer=viewer.server_port, mechanism=mechanism.server_port)
            threads = [Thread(target=s.serve_forever, args=(0.05,))
                       for s in (http, viewer, mechanism)]
            for thread in threads:
                thread.start()
            try:
                yield (root, f"http://127.0.0.1:{http.server_port}", f"http://127.0.0.1:{viewer.server_port}/",
                       f"http://127.0.0.1:{mechanism.server_port}/")
            finally:
                http.shutdown()
                viewer.shutdown()
                mechanism.shutdown()
                for thread in threads:
                    thread.join()


@pytest.fixture
def page(server, chromium):
    context = chromium.new_context(viewport={"width": 1280, "height": 800})
    page = context.new_page()
    page.set_default_timeout(4000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    with page.expect_response("**/api/events"):
        page.goto(server[1])
    yield page
    assert not errors


@pytest.fixture
def place(page):
    canvas = page.locator("#canvas")
    blocks = canvas.locator(".block")

    def add_block(kind, x, y, rotate=False):
        page.locator(f"[data-type={kind}]").drag_to(canvas,
                                                    target_position={"x": x, "y": y})
        if rotate:
            canvas.focus()
            page.keyboard.press("r")
        return blocks.nth(blocks.count() - 1)

    return add_block
