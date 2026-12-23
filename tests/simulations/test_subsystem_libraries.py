"""Run saved library instances and invalidate model caches on definition edits."""

import json
import os
import runpy

from numpy.testing import assert_allclose

from src.python_modelica import ProjectStore
from src.python_modelica.app import create_mechanism_app, create_viewer_app
from src.python_modelica.simulations import runner
from tests.simulations.test_subsystems import branch
from tests.support.circuits import circuit, series


def stage_timestamps(folder):
    # Make the subsequent library edit unambiguously newer on coarse filesystems.
    for file in folder.rglob("diagram.json"):
        os.utime(file, (10, 10))
    os.utime(folder / "result.npz", (20, 20))


def test_shared_library_has_independent_controllers_and_rebuilds_after_edit(tmp_path):
    data = circuit()
    data["settings"].update(end_time=0.002)
    for name in ("Left", "Right"):
        load = series("R1")
        load["blocks"][0]["controller"] = {"write": ["V"]}
        data["blocks"].append(dict(branch(name, load, name), library="Cell"))
    data["controller_code"] = "components.Left.V1.V = 10\ncomponents.Right.V1.V = 20"
    store = ProjectStore(tmp_path)
    store.create("", "project", data)
    folder = tmp_path / "project"
    run = runpy.run_path(str(folder / "run.py"))["run"]
    original = run().variables
    assert_allclose(original["Left.R1_i"], 0.1)
    assert_allclose(original["Right.R1_i"], 0.2)
    stage_timestamps(folder)
    viewer = create_viewer_app(store, build=False).test_client()
    before = viewer.get("/api/results/data?path=project").json
    assert not before["stale"]

    # No save through the editor. Only the shared definition on disk changes.
    definition = folder / "Cell/diagram.json"
    cell = json.loads(definition.read_bytes())
    cell["blocks"][-1]["parameters"]["R"] = 50
    definition.write_text(json.dumps(cell), encoding="utf-8")
    after = viewer.get("/api/results/data?path=project").json
    assert after["stale"] and before["revision"] != after["revision"]
    updated = run().variables
    assert_allclose(updated["Left.R1_i"], 0.2)
    assert_allclose(updated["Right.R1_i"], 0.4)
    assert not viewer.get("/api/results/data?path=project").json["stale"]


def test_nested_library_changes_refresh_preview_and_discovery(tmp_path):
    rack = circuit()
    rack["blocks"].append(dict(branch("Frame", circuit("Body1"), "frame"), library="Frame"))
    data = circuit()
    data["blocks"].append(dict(branch("Rack", rack, "rack"), library="Rack"))
    data["settings"].update(end_time=0.002)
    store = ProjectStore(tmp_path)
    store.create("", "project", data)
    folder = tmp_path / "project"
    runner.run(folder)
    stage_timestamps(folder)
    client = create_mechanism_app(store, build=False).test_client()
    assert client.get("/api/mechanism/projects").json["projects"] == ["project"]
    assert client.get("/api/mechanism?path=project").json["time"]
    definition = folder / "Frame/diagram.json"
    frame = json.loads(definition.read_bytes())
    frame["blocks"][0]["initial"] = {"z": 3}
    definition.write_text(json.dumps(frame), encoding="utf-8")
    preview = client.get("/api/mechanism?path=project").json
    assert not preview["time"]
    assert preview["bodies"][0]["name"] == "Rack.Frame.Body1"
    assert preview["bodies"][0]["position"] == [0, 0, 3]
    frame["blocks"][0]["commented"] = True
    definition.write_text(json.dumps(frame), encoding="utf-8")
    assert client.get("/api/mechanism/projects").json["projects"] == []
