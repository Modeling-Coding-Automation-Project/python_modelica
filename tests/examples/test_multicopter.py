"""The aircraft stays free, with its weight supported by its four landing points."""

import json

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica.app import create_mechanism_app
from src.python_modelica.projects import ProjectStore
from src.python_modelica.simulations import runner
from tests import ROOT


def test_multicopter_on_floor_with_four_unpowered_rotors(tmp_path):
    examples = ROOT / "src/python_modelica/examples"
    data = json.loads((examples / "multicopter.json").read_bytes())
    store = ProjectStore(tmp_path)
    saved = store.create("", "aircraft", data)
    folder = tmp_path / "aircraft"
    assert not (folder / "controller.py").exists()
    assert store.load("aircraft") == saved
    models = [b["mesh"] for b in data["blocks"] if "mesh" in b]
    assert len(set(models)) == 5
    for name in models:
        assert name.endswith(".fbx")
        assert (folder / name).read_bytes() == (examples / name).read_bytes()

    viewer = create_mechanism_app(store, build=False).test_client()
    scene = viewer.get("/api/mechanism").json
    assert len(scene["joints"]) == 4 and len(scene["bodies"]) == 6
    assert scene["time"] == []
    assert scene["camera"] == data["camera"]
    for rotor in scene["joints"]:
        assert_allclose(abs(np.array(rotor["position"])), [.0813173, .0813173, .07])
    points = np.asarray(next(p["points"] for p in scene["proxies"] if "points" in p))
    feet = points[points[:, 2] == 0]
    assert_allclose(abs(feet), [[.03908, .04973, 0]] * 4)

    result = runner.run(folder).variables
    assert_allclose(result["GroundContact_fn"], .5 * 9.80665, atol=1e-10)
    assert_allclose(result["GroundContact_gap"], -.5 * 9.80665 / (4 * 25_000))
    for key in ("x", "y", "z", "vx", "vy", "vz", "wx", "wy", "wz", "qx", "qy", "qz"):
        assert_allclose(result["Airframe_" + key], 0., atol=1e-10)
    for rotor in scene["joints"]:
        assert_allclose(result[rotor["name"] + "_w"], 0., atol=1e-10)
    playback = viewer.get("/api/mechanism").json
    assert playback["time"][-1] == 1
    assert playback["bodies"] == scene["bodies"]

    # Separating the aircraft from the floor must restore free fall.
    data["blocks"][0]["initial"]["z"] = .1
    data["settings"]["end_time"] = .02
    store.save("aircraft", data, saved["revision"])
    free = runner.run(folder).variables
    assert_allclose(free["GroundContact_fn"], 0.)
    assert_allclose(free["Airframe_vz"][-1], -.02 * 9.80665)
