"""Subsystem definitions live in the project, with one copy per library."""

import json

import pytest

from src.python_modelica import ProjectStore, RevisionConflict, projects, validate_diagram
from src.python_modelica.blocks.physical import physical_parts
from tests.support.circuits import circuit


def load_block(name, library="Cell"):
    # Each instance has distinct IDs, including its exposed Port IDs.
    child = circuit("R1", wires=[("High.p", "R1.p"), ("R1.n", "Low.p")])
    del child["settings"]
    for pin in ("High", "Low"):
        child["blocks"].append(dict(id=pin, name=pin, type="Port", parameters={},
                                    x=0, y=0, rotation=0, domain="electrical"))
    for item in child["blocks"] + child["connections"]:
        item["id"] = name + item["id"]
    for wire in child["connections"]:
        for end in ("from", "to"):
            wire[end]["block"] = name + wire[end]["block"]
    return dict(id=name, name=name, type="Subsystem", parameters={}, x=0, y=0,
                rotation=0, library=library, diagram=child)


def model(library="Cell"):
    data = circuit("V1", "GND1", wires=[
        ("V1.p", "Left.LeftHigh"), ("Left.LeftLow", "Right.RightHigh"),
        ("Right.RightLow", "V1.n"), ("V1.n", "GND1.p"),
    ])
    data["blocks"].extend([load_block("Left", library),
                          load_block("Right", library)])
    return data


def test_shared_library_preserves_each_instances_connections_and_detaches(tmp_path):
    store = ProjectStore(tmp_path)
    created = store.create("", "model", model())
    root = tmp_path / "model/diagram.json"
    library = tmp_path / "model/Cell/diagram.json"
    for block in json.loads(root.read_bytes())["blocks"][-2:]:
        assert block["library"] == "Cell" and "diagram" not in block
    child = json.loads(library.read_bytes())
    assert set(child) == {"version", "blocks", "connections"}
    assert len(child["blocks"]) == 3 and len(child["connections"]) == 2

    loaded = store.load("model")
    assert loaded["revision"] == created["revision"]
    data = validate_diagram(loaded["diagram"])
    pins = {p["name"]: p["pins"] for p in physical_parts(data)[0]}
    assert pins["V1"]["p"] == pins["Left.R1"]["p"]
    assert pins["Left.R1"]["n"] == pins["Right.R1"]["p"]
    assert pins["Right.R1"]["n"] == pins["V1"]["n"]
    assert len({pins["V1"]["p"], pins["V1"]["n"], pins["Left.R1"]["n"]}) == 3

    left, right = data["blocks"][-2:]
    del right["library"]
    left["diagram"]["blocks"][0]["parameters"]["R"] = 55
    saved = store.save("model", data, loaded["revision"])
    assert store.load("model")["revision"] == saved["revision"]
    assert json.loads(library.read_bytes())[
        "blocks"][0]["parameters"]["R"] == 55
    inline = json.loads(root.read_bytes())["blocks"][-1]
    assert "library" not in inline and inline["diagram"]["blocks"][0]["parameters"]["R"] == 100


@pytest.mark.parametrize("path", ["PWM_Low", "部品 1/入力-A.2", "9inputs"])
def test_relative_paths_share_one_definition_across_instance_renames(tmp_path, path):
    store = ProjectStore(tmp_path)
    data = model(path)
    data["blocks"][-2]["library"] = "./" + path
    created = store.create("", "model", data)
    folder = tmp_path / "model"
    definition = folder / path / "diagram.json"
    assert set(folder.rglob("diagram.json")) == {
        folder / "diagram.json", definition}
    assert store.library_names("model") == [path]
    assert store.load_library(
        "model", "./" + path) == json.loads(definition.read_bytes())

    loaded = store.load("model")
    assert loaded["revision"] == created["revision"]
    left, right = loaded["diagram"]["blocks"][-2:]
    left["name"] = "Renamed"
    for block in (left, right):
        block["diagram"]["blocks"][0]["parameters"]["R"] = 75
    saved = store.save("model", loaded["diagram"], loaded["revision"])
    refs = json.loads((folder / "diagram.json").read_bytes())["blocks"][-2:]
    assert [(b["name"], b["library"]) for b in refs] == [
        ("Renamed", "./" + path), ("Right", path)]
    assert all("diagram" not in b for b in refs)
    assert json.loads(definition.read_bytes())[
        "blocks"][0]["parameters"]["R"] == 75
    assert store.load("model")["revision"] == saved["revision"]


def test_windows_separators_refer_to_the_same_library(tmp_path):
    store = ProjectStore(tmp_path)
    data = model(r".\Parts\Cell")
    data["blocks"][-1]["library"] = "./Parts/Cell"
    store.create("", "model", data)
    assert (tmp_path / "model/Parts/Cell/diagram.json").is_file()
    loaded = store.load("model")
    loaded["diagram"]["blocks"][-1]["diagram"]["blocks"][0]["parameters"]["R"] = 50
    with pytest.raises(ValueError):
        store.save("model", loaded["diagram"], loaded["revision"])
    assert store.load("model")["revision"] == loaded["revision"]


def test_nested_library_save_as_and_camera_update(tmp_path):
    store = ProjectStore(tmp_path)
    child = model("./Parts/Cell")
    del child["settings"]
    data = circuit()
    data["blocks"].append(dict(id="rack", name="Rack", type="Subsystem", parameters={},
                               x=0, y=0, rotation=0, library="./Units/Rack", diagram=child))
    original = store.create("", "original", data)
    store.create("", "copy", store.load("original")[
                 "diagram"], source_path="original")
    root = tmp_path / "copy"
    assert (root / "Parts/Cell/diagram.json").is_file()
    assert not (root / "Units/Rack/Parts").exists()
    inner = json.loads(
        (root / "Units/Rack/diagram.json").read_bytes())["blocks"][-1]
    assert inner["library"] == "./Parts/Cell" and "diagram" not in inner
    saved = store.load("copy")
    camera = dict(target=[0, 0, 0], distance=5, yaw=1, pitch=0)
    store.save_camera("copy", camera)
    assert store.load("copy")["revision"] == saved["revision"]
    parent = json.loads((root / "diagram.json").read_bytes())
    assert parent["camera"] == camera and "diagram" not in parent["blocks"][0]
    assert store.load("original")["revision"] == original["revision"]


def test_external_library_edit_updates_all_references_and_rejects_stale_save(tmp_path):
    store = ProjectStore(tmp_path)
    original = store.create("", "model", model())
    library = tmp_path / "model/Cell/diagram.json"
    child = json.loads(library.read_bytes())
    child["blocks"][0]["parameters"]["R"] = 42
    library.write_text(json.dumps(child), encoding="utf-8")
    loaded = store.load("model")
    assert loaded["revision"] != original["revision"]
    for block in loaded["diagram"]["blocks"][-2:]:
        assert block["diagram"]["blocks"][0]["parameters"]["R"] == 42
    with pytest.raises(RevisionConflict):
        store.save("model", original["diagram"], original["revision"])
    assert json.loads(library.read_bytes()) == child


def test_camera_save_preserves_file_local_port_ids(tmp_path):
    store = ProjectStore(tmp_path)
    store.create("", "model", model())
    folder = tmp_path / "model"
    (folder / "Copy").mkdir()
    (folder / "Copy/diagram.json").write_bytes((folder / "Cell/diagram.json").read_bytes())
    file = folder / "diagram.json"
    root = json.loads(file.read_bytes())
    root["blocks"][-1]["library"] = "Copy"
    file.write_text(json.dumps(root), encoding="utf-8")
    saved = store.load("model")
    camera = dict(target=[0, 0, 0], distance=5, yaw=1, pitch=0)
    store.save_camera("model", camera)
    assert json.loads(file.read_bytes()) == {**root, "camera": camera}
    assert store.load("model")["revision"] == saved["revision"]


def test_reordered_instances_have_stable_revision_when_an_instance_forks(tmp_path):
    store = ProjectStore(tmp_path)
    data = model()
    data["blocks"].append(load_block("Other"))
    store.create("", "model", data)
    project = store.load("model")
    blocks = project["diagram"]["blocks"]
    blocks[-2]["library"] = "NewCell"
    blocks[-2], blocks[-1] = blocks[-1], blocks[-2]
    saved = store.save("model", project["diagram"], project["revision"])
    assert store.load("model")["revision"] == saved["revision"]


def test_detached_definitions_remain_available_but_are_not_projects(tmp_path):
    store = ProjectStore(tmp_path)
    saved = store.create("", "model", model())
    data = saved["diagram"]
    for block in data["blocks"][-2:]:
        del block["library"]
    store.save("model", data, saved["revision"])
    store.create("model", "Child", circuit())
    assert store.library_names("model") == ["Cell"]
    assert store.load_library("model", "Cell") == data["blocks"][-2]["diagram"]
    assert not store.folders("model/Cell")["project"]
    assert {path for path, _ in store.diagram_folders()} == {
        "model", "model/Child"}
    with pytest.raises(ValueError):
        store.load_library("model", "Child")


@pytest.mark.parametrize("name", [
    None, "", ".", "./", "../outside", "./a/../b", r"a\..\b", "/absolute", r"\rooted",
    r"\\host\share", r"C:\absolute", "C:drive", "NUL", "./con.txt", "aux/Cell",
    "Parts/PrN", "LPT1", "Parts/COM9.log", "trailing ", "Parts./Cell", "a\x00b", "a\x1fb",
    "COM².txt", "./LPT³", "nested//file", "trailing/", "__pycache__/temp",
    *(f"./Parts/a{char}b" for char in '<>:"|?*'),
])
def test_library_path_must_be_project_relative_and_valid_on_windows(name):
    data = circuit()
    data["blocks"].append(load_block("A", name))
    with pytest.raises(ValueError):
        validate_diagram(data)


@pytest.mark.parametrize("problem", [
    "missing", "malformed", "cycle", "linked_file", "linked_folder", "linked_parent",
])
def test_broken_library_is_not_silently_replaced(tmp_path, problem):
    store = ProjectStore(tmp_path)
    store.create("", "model", model("./Parts/Cell"))
    library = tmp_path / "model/Parts/Cell/diagram.json"
    if problem == "missing":
        library.unlink()
    elif problem == "malformed":
        library.write_text("{")
    elif problem == "cycle":
        reference = json.loads(
            (tmp_path / "model/diagram.json").read_bytes())["blocks"][-1]
        reference["library"] = "Parts/Cell"
        library.write_text(json.dumps(
            dict(version=1, blocks=[reference], connections=[])))
    else:
        target = {"linked_file": library, "linked_folder": library.parent,
                  "linked_parent": library.parent.parent}[problem]
        outside = target.rename(tmp_path / "outside")
        target.symlink_to(outside, target_is_directory=outside.is_dir())
    with pytest.raises((ValueError, FileNotFoundError)):
        store.load("model")


def test_save_cannot_create_a_nested_directory_through_a_symlink(tmp_path):
    store = ProjectStore(tmp_path)
    saved = store.create("", "model", circuit())
    outside = tmp_path / "outside"
    outside.mkdir()
    (tmp_path / "model/Parts").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError):
        store.save("model", model("./Parts/Group/Cell"), saved["revision"])
    assert not list(outside.iterdir())
    assert store.load("model") == saved


def test_failed_parent_save_rolls_back_library_changes(tmp_path, monkeypatch):
    store = ProjectStore(tmp_path)
    saved = store.create("", "model", model("./Parts/Cell"))
    folder = tmp_path / "model"
    previous = {file: file.read_bytes()
                for file in folder.rglob("*") if file.is_file()}
    data = store.load("model")["diagram"]
    for block in data["blocks"][-2:]:
        block["diagram"]["blocks"][0]["parameters"]["R"] = 50
    data["blocks"].append(load_block("Extra", "./New/Group/Extra"))
    replace = projects.os.replace

    def fail_parent(source, target):
        if target == folder / "diagram.json":
            raise OSError("disk failure")
        replace(source, target)

    monkeypatch.setattr(projects.os, "replace", fail_parent)
    with pytest.raises(OSError, match="disk failure"):
        store.save("model", data, saved["revision"])
    assert {file: file.read_bytes() for file in folder.rglob("*")
            if file.is_file()} == previous
    assert not (folder / "New").exists()


def test_waveform_save_respects_expanded_diagram_size(tmp_path, monkeypatch):
    store = ProjectStore(tmp_path)
    store.create("", "model", model())
    original = store.load("model")
    size = len(projects.diagram_bytes(original["diagram"]))
    monkeypatch.setattr(projects, "MAX_DIAGRAM_BYTES", size + 10)
    settings = dict(active=1, phasors=False, sheets=[
                    dict(index=1, x="time", layout="stack", selected=[])])
    with pytest.raises(ValueError):
        store.save_views("model", waveforms=settings)
    assert store.load("model") == original
