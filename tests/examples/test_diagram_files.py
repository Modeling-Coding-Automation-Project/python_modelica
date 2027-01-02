"""Round-trip the diagrams distributed with the editor and its guides."""

import json

import pytest

from src.python_modelica import ProjectStore
from src.python_modelica.app import _load_example
from src.python_modelica.blocks.electrical import physical_blocks
from src.python_modelica.simulations import controller_log
from src.python_modelica.simulations.settings import SimulationSettings
from src.python_modelica.simulations.signals import scalar_keys, signals
from tests import ROOT


EXAMPLES = ROOT / "src/python_modelica/examples"
GUIDES = ROOT / "documents/guides"
EXAMPLE_FILES = sorted(
    [*EXAMPLES.glob("*.json"), *EXAMPLES.glob("*/diagram.json")])


def example_name(path):
    return path.parent.name if path.name == "diagram.json" else path.stem


@pytest.mark.parametrize("path", EXAMPLE_FILES, ids=example_name)
def test_example_waveforms(path):
    diagram = _load_example(example_name(path))
    sheets = diagram["waveforms"]["sheets"]
    names = [sheet["name"].strip() for sheet in sheets]
    assert names and all(names) and len(set(names)) == len(names)
    available = {s["key"]: s for s in signals(physical_blocks(diagram))}
    axes = {"time", *scalar_keys(available.values())}
    for sheet in sheets:
        assert sheet["x"] in axes or controller_log.valid_key(sheet["x"])
        assert sheet["selected"]
        for item in sheet["selected"]:
            key = item["key"]
            # Controller channels are scalar and are discovered only at run time.
            expected = [key] if controller_log.valid_key(
                key) else list(scalar_keys([available[key]]))
            assert [trace["key"] for trace in item["traces"]] == expected


@pytest.mark.parametrize("path", [*EXAMPLE_FILES, *sorted(GUIDES.glob("*.json"))],
                         ids=lambda path: str(path.relative_to(ROOT)))
def test_distributed_diagram_round_trip(tmp_path, path):
    # A directory example owns its library files. Only the root has settings.
    if path.parent == GUIDES:
        diagram = json.loads(path.read_bytes())
    else:
        diagram = _load_example(example_name(path))
    store = ProjectStore(tmp_path)
    store.create("", "demo", diagram)
    assert store.load("demo")["diagram"] == diagram

    folder = tmp_path / "demo"
    assert SimulationSettings.from_json(
        folder / "diagram.json") == SimulationSettings.from_json(path)
    assert json.loads((folder / "diagram.json").read_bytes()
                      ) == json.loads(path.read_bytes())
    if path.name == "diagram.json":
        for library in path.parent.rglob("*/diagram.json"):
            saved = folder / library.relative_to(path.parent)
            assert json.loads(saved.read_bytes()) == json.loads(
                library.read_bytes())
