import json
from threading import Thread

import pytest
from flask import Flask
from werkzeug.serving import make_server

from src.python_modelica.editor import Editor, create_editor_blueprint


@pytest.fixture
def app():
    app = Flask(__name__)
    app.register_blueprint(create_editor_blueprint())
    return app


def test_python_commands_reach_live_tabs_only(app):
    client = app.test_client()
    with make_server("127.0.0.1", 0, app) as server:
        thread = Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        try:
            editor = Editor(f"http://127.0.0.1:{server.server_port}/")
            assert editor.fit() == 0
            with client.get("/api/events") as first:
                assert first.mimetype == "text/event-stream"
                assert next(first.response).startswith(b":")
                with client.get("/api/events") as second:
                    next(second.response)
                    for name in ("R1", "Load.Cell.R1"):
                        assert editor.select(name) == 2
                        for stream in (first, second):
                            event = next(stream.response)
                            assert event.startswith(
                                b"data: ") and event.endswith(b"\n\n")
                            assert json.loads(event[6:]) == {
                                "action": "select", "name": name}
                assert editor.set_tool("wire") == 1
                assert json.loads(next(first.response)[6:]) == {
                    "action": "tool", "tool": "wire"}
                assert editor.fit() == 1
                assert json.loads(next(first.response)[6:]) == {
                    "action": "fit"}
            assert editor.fit() == 0
        finally:
            server.shutdown()
            thread.join()


@pytest.mark.parametrize("command", [
    [], {"action": "save"}, {"action": "fit", "code": "x"},
    {"action": "select", "name": "invalid\nname"}, {
        "action": "tool", "tool": "delete"},
    {"action": "select", "name": "Load..R1"}, {
        "action": "select", "name": "Load.1R"},
    {"action": "select", "name": ".R1"}, {"action": "select", "name": "Load."},
])
def test_disallowed_commands(app, command):
    result = app.test_client().post("/api/commands", json=command)
    assert result.status_code == 400
    assert result.json["error"]


def test_slow_client_does_not_block_other_tabs(app):
    client = app.test_client()

    def fit():
        return client.post("/api/commands", json={"action": "fit"}).json["recipients"]

    with client.get("/api/events"):
        for _ in range(32):
            assert fit() == 1
        with client.get("/api/events") as ready:
            next(ready.response)
            assert fit() == 1
            assert next(ready.response).startswith(b"data: ")
