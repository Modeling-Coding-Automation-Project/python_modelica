"""Round-trip edited controller logic through the public project API and CLI."""

import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from src.python_modelica import ProjectStore, create_project_from_json, export_controller, run_simulation
from src.python_modelica.controller_codegen import extract_controller_code
from tests.api.test_subsystem_libraries import model
from tests.support.circuits import series


def controlled():
    diagram = series("R1")
    diagram["settings"].update(
        time_step=.001, controller_time_step=.001, end_time=.005)
    diagram["blocks"][0]["controller"] = {"write": ["V"]}
    return diagram


def test_export_and_run_restored_controller(tmp_path, monkeypatch):
    store = ProjectStore(tmp_path)
    diagram = controlled()
    store.create("", "source", diagram)
    monkeypatch.chdir(tmp_path)
    script = Path("source/controller.py")
    code = ('# 電圧を指定\nif time == 0:\n    self.voltage = 7\nV1_V = self.voltage\n'
            'controller["log"]["target"] = V1_V\ncontroller["simulation"]["end_flag"] = time >= .002')
    edited = script.read_text(encoding="utf-8").replace(
        "        # <<<", "        " + code.replace("\n", "\n        ") + "\n        # <<<")
    script.write_bytes(
        (edited + '\nraise RuntimeError("never import the source")\n').encode())

    before = script.read_bytes()
    file = export_controller("source")
    assert file == tmp_path / "source/diagram.json"
    assert json.loads(file.read_bytes()) == {
        **diagram, "controller_code": code}
    assert script.read_bytes() == before
    # A later editor save can resynchronize the generated marker.
    store.save(**store.load("source"))

    target = create_project_from_json(file, "new/復元 先")
    assert target == tmp_path / "new/復元 先"
    assert (target / "diagram.json").read_bytes() == file.read_bytes()
    assert extract_controller_code(
        (target / "controller.py").read_text(encoding="utf-8")) == code
    report = run_simulation(target)
    with np.load(target / report["result"]) as data:
        np.testing.assert_allclose(data["R1_v"], 7)
        np.testing.assert_allclose(data["controller_log:target"], 7)
        np.testing.assert_allclose(data["time"], [0, .001, .002])


def test_subsystem_export_with_and_without_external_files(tmp_path):
    store = ProjectStore(tmp_path)
    diagram = model()
    diagram["blocks"][0]["controller"] = {"write": ["V"]}
    diagram["controller_code"] = "V1_V = 8"
    store.create("", "source", diagram)
    folder = tmp_path / "source"
    script = folder / "controller.py"
    script.write_bytes(script.read_bytes().replace(b"V1_V = 8", b"V1_V = 9"))
    original = json.loads((folder / "diagram.json").read_bytes())
    library = (folder / "Cell/diagram.json").read_bytes()
    root = export_controller(script)
    assert json.loads(root.read_bytes()) == {
        **original, "controller_code": "V1_V = 9"}
    assert (folder / "Cell/diagram.json").read_bytes() == library
    standalone = export_controller(folder, tmp_path / "exports/one.json")
    assert json.loads(standalone.read_bytes()
                      ) == store.load("source")["diagram"]
    for file, name in [(root, "packed"), (standalone, "standalone")]:
        restored = create_project_from_json(file, tmp_path / name)
        assert (restored / "Cell/diagram.json").is_file()
        assert store.load(name)["diagram"] == store.load("source")["diagram"]
        assert b"V1_V = 9" in (restored / "controller.py").read_bytes()


def test_existing_json_and_no_signals(tmp_path):
    diagram = controlled()
    diagram["controller_code"] = "raise RuntimeError('only at runtime')"
    ProjectStore(tmp_path).create("", "source", diagram)
    file = tmp_path / "external.json"
    other = series("R2")
    file.write_text(json.dumps(other), encoding="utf-8")
    export_controller(tmp_path / "source/controller.py", file)
    assert json.loads(file.read_bytes()) == {
        **other, "controller_code": diagram["controller_code"]}
    folder = tmp_path / "empty"
    folder.mkdir()
    create_project_from_json(file, folder)
    assert extract_controller_code(
        (folder / "controller.py").read_text(encoding="utf-8")) == diagram["controller_code"]


def test_create_next_to_existing_input_keeps_compact_json(tmp_path):
    file = tmp_path / "diagram.json"
    raw = json.dumps({**controlled(), "controller_code": "V1_V = 5"}).encode()
    file.write_bytes(raw)
    create_project_from_json(file, tmp_path)
    assert file.read_bytes() == raw
    assert b"V1_V = 5" in (tmp_path / "controller.py").read_bytes()


def test_bad_inputs_cannot_replace_existing_files(tmp_path):
    ProjectStore(tmp_path).create("", "source", controlled())
    folder = tmp_path / "source"
    file = folder / "diagram.json"
    script = folder / "controller.py"
    before = file.read_bytes()
    with pytest.raises(ValueError):
        export_controller(folder, script)
    script.write_bytes(b"broken python")
    with pytest.raises(ValueError):
        export_controller(folder)
    assert file.read_bytes() == before
    with pytest.raises(FileExistsError):
        create_project_from_json(file, folder)
    assert script.read_bytes() == b"broken python"
    file.write_text(json.dumps(
        {**controlled(), "controller_code": "if :"}), encoding="utf-8")
    with pytest.raises(ValueError):
        create_project_from_json(file, tmp_path / "failed")
    assert not (tmp_path / "failed").exists()


def test_module_commands(tmp_path):
    diagram = controlled()
    diagram["controller_code"] = "V1_V = 6"
    ProjectStore(tmp_path).create("", "start", diagram)
    command = [sys.executable, "-X", "utf8", "-m", "src.python_modelica"]
    file, folder = tmp_path / "model file.json", tmp_path / "created project"
    root = Path(__file__).resolve().parents[2]
    subprocess.run([*command, "export-controller", tmp_path /
                   "start", file], cwd=root, check=True)
    subprocess.run([*command, "create-project", file, folder],
                   cwd=root, check=True)
    assert (folder / "diagram.json").read_bytes() == file.read_bytes()
    assert b"V1_V = 6" in (folder / "controller.py").read_bytes()
