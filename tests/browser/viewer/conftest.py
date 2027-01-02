"""Local projects and result server shared by viewer tests."""

from threading import Thread
from urllib.parse import urlencode

import pytest
from werkzeug.serving import make_server

from src.python_modelica import ProjectStore
from src.python_modelica.app import create_viewer_app
from tests.browser.viewer.helpers import PROJECT, signal
from tests.support.circuits import circuit


@pytest.fixture(scope="package")
def server(tmp_path_factory):
    root = tmp_path_factory.mktemp("viewer")
    (root / "実験").mkdir()
    store = ProjectStore(root)
    for parent, name, resistor in [("実験", "回路 A", "R1"), ("", "別回路", "R2")]:
        diagram = circuit("V1", resistor, "GND1", wires=[
            ("V1.p", f"{resistor}.p"), ("V1.n",
                                        f"{resistor}.n"), ("V1.n", "GND1.p"),
        ])
        diagram["settings"] = {"time_step": 0.001,
                               "end_time": 0.002, "solver": "euler"}
        project = store.create(parent, name, diagram)
        store.run(project["path"], project["revision"])

    app = create_viewer_app(root)
    with make_server("127.0.0.1", 0, app, threaded=True) as http:
        thread = Thread(target=http.serve_forever, args=(0.05,))
        thread.start()
        try:
            yield f"http://127.0.0.1:{http.server_port}/", store
        finally:
            http.shutdown()
            thread.join()


@pytest.fixture
def page(server, chromium):
    from tests.browser.helpers import expect

    page = chromium.new_page(viewport={"width": 1280, "height": 800})
    page.set_default_timeout(5000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(server[0] + "?" + urlencode({"path": PROJECT}))
    expect(page.locator("#project")).to_have_value(PROJECT)
    expect(signal(page, "R1_v")).to_have_count(1)
    yield page
    assert not errors
