"""Exchange commands and simulation updates with live editor and viewer tabs."""

import json
import re
import secrets
import threading
import time
from queue import Empty, Full, Queue
from urllib.request import Request, urlopen

from flask import Blueprint, Response, request

from .i18n import tr


def event_response(events) -> Response:
    return Response(events, mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _valid(command: object) -> bool:
    if not isinstance(command, dict):
        return False
    if command.get("action") == "select":
        name = command.get("name")
        return (command.keys() == {"action", "name"} and isinstance(name, str)
                and re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", name, re.ASCII) is not None)
    if command.get("action") == "tool":
        return (command.keys() == {"action", "tool"}
                and command["tool"] in ("select", "hand", "wire"))
    return command == {"action": "fit"}


class Editor:
    """Each method returns the number of browsers queued to receive the command."""

    def __init__(self, url: str = "http://127.0.0.1:5000"):
        self._endpoint = url.rstrip("/") + "/api/commands"

    def select(self, name: str) -> int:
        """Select a block by name or by its path, such as Load.Cell.R1."""
        return self._send(action="select", name=name)

    def fit(self) -> int:
        return self._send(action="fit")

    def set_tool(self, tool: str) -> int:
        return self._send(action="tool", tool=tool)

    def _send(self, **command: str) -> int:
        if not _valid(command):
            raise ValueError(tr("server.editorTool"))
        req = Request(self._endpoint, data=json.dumps(command).encode(),
                      headers={"Content-Type": "application/json"})
        with urlopen(req, timeout=5) as response:
            return json.load(response)["recipients"]


class TabChannel:
    """Request a snapshot from open tabs over their event streams."""

    def __init__(self):
        self._clients: set[Queue[str]] = set()
        self._pending: dict[str, Queue[dict]] = {}
        self._lock = threading.Lock()

    def _initial_event(self, last_id):
        return ": connected\n\n"

    def stream(self, last_id=None):
        events = Queue(maxsize=32)
        with self._lock:
            initial = self._initial_event(last_id)
            self._clients.add(events)
        try:
            yield initial
            while True:
                try:
                    yield events.get(timeout=15)
                except Empty:
                    yield ": keepalive\n\n"
        finally:
            with self._lock:
                self._clients.remove(events)

    def broadcast(self, command: dict) -> int:
        with self._lock:
            return self._publish(f"data: {json.dumps(command)}\n\n")

    def _publish(self, event: str) -> int:
        recipients = 0
        for events in self._clients:
            try:
                events.put_nowait(event)
            except Full:
                continue
            recipients += 1
        return recipients

    def latest(self, event: str, timeout: float = 1.0, *, path: str | None = None) -> dict | None:
        """Query each tab once, bounded by one deadline even if a tab was closed."""
        replies: Queue[dict] = Queue()
        ids = []
        with self._lock:
            for events in self._clients:
                token = secrets.token_hex(16)
                try:
                    events.put_nowait(
                        f'event: {event}\ndata: ' + json.dumps({"id": token}) + '\n\n')
                except Full:
                    continue
                self._pending[token] = replies
                ids.append(token)

        latest = None
        deadline = time.monotonic() + timeout
        try:
            for _ in ids:
                try:
                    reply = replies.get(timeout=max(
                        0, deadline - time.monotonic()))
                except Empty:
                    break
                if path is not None and reply["path"] != path:
                    continue
                if latest is None or reply["active"] > latest["active"]:
                    latest = reply
        finally:
            with self._lock:
                for token in ids:
                    self._pending.pop(token, None)
        return latest

    def reply(self, data: dict) -> None:
        # Expired and duplicate replies cannot affect a different reload.
        with self._lock:
            replies = self._pending.pop(data["id"], None)
            if replies is not None:
                replies.put_nowait(data)


class ResultChannel(TabChannel):
    """Share a single viewer connection for run notifications and save requests."""

    def __init__(self):
        super().__init__()
        self._result_id = "0"
        self._result_path: str | None = None

    def _result_event(self):
        data = json.dumps({"path": self._result_path})
        return f"id: {self._result_id}\nevent: simulation-complete\ndata: {data}\n\n"

    def simulation_complete(self, path: str) -> None:
        with self._lock:
            self._result_id = secrets.token_hex(16)
            self._result_path = path
            self._publish(self._result_event())

    def _initial_event(self, last_id):
        # A new tab chooses its initial project. A reconnecting tab can catch up
        # if a simulation finished while its connection was down.
        if last_id and self._result_path and last_id != self._result_id:
            return self._result_event()
        return f"id: {self._result_id}\nevent: ready\ndata: {{}}\n\n"


class EditorBridge(TabChannel):
    """Share the editor's event streams with both viewers in this server process."""

    DEFAULT_PORTS = {"editor": 5000, "viewer": 5001, "mechanism": 5002}

    def __init__(self):
        super().__init__()
        # The desktop host binds ephemeral ports after creating the apps.
        self.ports = self.DEFAULT_PORTS.copy()
        self.cameras = TabChannel()
        self.waveforms = ResultChannel()

    def views(self, path: str | None, *, include_waveforms=True, **provided) -> dict:
        """Collect the same project's other views before taking the store lock."""
        if path and "camera" not in provided:
            view = self.cameras.latest("camera-request", path=path)
            if view:
                provided["camera"] = view["camera"]
        if path and include_waveforms and "waveforms" not in provided:
            view = self.waveforms.latest("waveform-request", path=path)
            if view:
                provided["waveforms"] = view["waveforms"]
        return provided

    def current_project(self, timeout: float = 1.0) -> dict | None:
        return self.latest("result-request", timeout)


def create_editor_blueprint(bridge: EditorBridge | None = None) -> Blueprint:
    api = Blueprint("editor", __name__, url_prefix="/api")
    bridge = bridge or EditorBridge()

    @api.get("/events")
    def subscribe():
        return event_response(bridge.stream())

    @api.post("/editor/result")
    def result_reply():
        data = request.get_json(silent=True)
        if (not isinstance(data, dict)
                or data.keys() != {"id", "path", "active", "dirty", "running"}
                or not isinstance(data["id"], str)
                or not (data["path"] is None or isinstance(data["path"], str))
                or type(data["active"]) is not int or data["active"] < 0
                or type(data["dirty"]) is not bool or type(data["running"]) is not bool):
            return {"error": tr("server.editorReply")}, 400
        bridge.reply(data)
        return "", 204

    @api.post("/commands")
    def broadcast():
        command = request.get_json(silent=True)
        if not _valid(command):
            return {"error": tr("server.editorCommand")}, 400
        return {"recipients": bridge.broadcast(command)}

    return api
