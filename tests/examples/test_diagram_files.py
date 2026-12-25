"""Round-trip the diagrams distributed with the editor and its guides."""

import json

import pytest

from src.python_modelica import ProjectStore
from src.python_modelica.app import _load_example
from src.python_modelica.simulations.settings import SimulationSettings
from tests import ROOT


EXAMPLES = ROOT / "src/python_modelica/examples"
GUIDES = ROOT / "documents/guides"


@pytest.mark.parametrize("path", sorted([
    *EXAMPLES.glob("*.json"), *EXAMPLES.glob("*/diagram.json"), *GUIDES.glob("*.json"),
]), ids=lambda path: str(path.relative_to(ROOT)))
def test_distributed_diagram_round_trip(tmp_path, path):
    # A directory example owns its library files. Only the root has settings.
    if path.parent == GUIDES:
        diagram = json.loads(path.read_bytes())
    else:
        diagram = _load_example(path.parent.name if path.name == "diagram.json" else path.stem)
    store = ProjectStore(tmp_path)
    store.create("", "demo", diagram)
    assert store.load("demo")["diagram"] == diagram

    folder = tmp_path / "demo"
    assert SimulationSettings.from_json(folder / "diagram.json") == SimulationSettings.from_json(path)
    assert json.loads((folder / "diagram.json").read_bytes()) == json.loads(path.read_bytes())
    if path.name == "diagram.json":
        for library in path.parent.rglob("*/diagram.json"):
            saved = folder / library.relative_to(path.parent)
            assert json.loads(saved.read_bytes()) == json.loads(library.read_bytes())
