"""Flexible sections share a time grid with rigid parts, markers and contact loads."""

import numpy as np
from numpy.testing import assert_allclose

from src.python_modelica.app import create_mechanism_app
from src.python_modelica.projects import ProjectStore
from src.python_modelica.simulations import runner
from tests.support.circuits import circuit


def test_beam_chain_preview_and_playback(tmp_path):
    data = circuit("Fixed1", "FlexibleBeam1", "FlexibleBeam2", "WorldForce1", wires=[
        ("Fixed1.frame_b", "FlexibleBeam1.frame_a"),
        ("FlexibleBeam1.frame_b", "FlexibleBeam2.frame_a"),
        ("FlexibleBeam2.frame_b", "WorldForce1.frame_b"),
    ])
    data["settings"].update(end_time=.02, gravity=0)
    data["blocks"][1]["parameters"].update(length=.4, elements=2, kappa3=np.pi)
    data["blocks"][2]["parameters"].update(
        length=.6, elements=3, displayWidth=.1)
    data["blocks"][2]["visible"] = False
    data["blocks"][3]["parameters"]["fx"] = 3
    store = ProjectStore(tmp_path)
    store.create("", "chain", data)
    client = create_mechanism_app(store, build=False).test_client()
    api = "/api/mechanism"
    assert client.get(api + "/projects").json == {"projects": ["chain"]}
    first, second = client.get(api + "?preview=1").json["bodies"]
    assert first["shape"] == "beam" and first["name"] == "FlexibleBeam1"
    assert second["name"] == "FlexibleBeam2" and not second["visible"]
    assert not first["rectangular"] and not second["rectangular"]
    assert_allclose(second["size"], [.06, .06, .6])
    assert_allclose(first["position"], [0, 0, .4])
    assert_allclose(first["quaternion"], [
                    np.cos(.2 * np.pi), 0, 0, np.sin(.2 * np.pi)])
    assert_allclose([p["position"][2] for p in first["sections"] +
                    second["sections"]], np.arange(5) * .2)
    runner.run(tmp_path / "chain")
    scene = client.get(api + "?velocity=1").json
    assert len(scene["sectionFrames"]) == 5
    assert scene["frames"][0] == scene["sectionFrames"][2]  # shared attachment
    assert scene["frames"][1] == scene["sourceFrames"][0]
    assert scene["frames"][1][-7] > 0
    assert scene["velocities"][1] == scene["velocities"][2]
    chunk = client.get(api + "/playback", query_string=dict(
        path="chain", revision=scene["revision"], offset=0, velocity=1))
    rows = np.frombuffer(chunk.data, dtype="<f8").reshape(
        len(scene["time"]), -1)
    assert_allclose(rows[:, -35:], np.hstack([np.reshape(f, (-1, 7))
                    for f in scene["sectionFrames"]]))


def test_marker_on_a_rigid_offset_follows_the_free_end(tmp_path):
    data = circuit("FlexibleBeam1", "FixedTranslation1", "WorldForce1", wires=[
        ("FlexibleBeam1.frame_b", "FixedTranslation1.frame_a"),
        ("FixedTranslation1.frame_b", "WorldForce1.frame_b"),
    ])
    data["settings"].update(end_time=.01, gravity=0)
    data["blocks"][1]["parameters"]["offset_x"] = .2
    data["blocks"][2]["parameters"]["fx"] = 3
    store = ProjectStore(tmp_path)
    store.create("", "offset", data)
    runner.run(tmp_path / "offset")
    client = create_mechanism_app(store, build=False).test_client()
    scene = client.get("/api/mechanism?path=offset&velocity=1").json
    tip = np.reshape(scene["frames"][0], (-1, 7))
    load = np.reshape(scene["sourceFrames"][0], (-1, 7))
    assert_allclose(load[:, 3:], tip[:, 3:])
    assert_allclose(np.linalg.norm(load[:, :3] - tip[:, :3], axis=1), .2)
    assert load[-1, 0] > load[0, 0] and scene["velocities"][1][-3] > 0


def test_beam_contact_maps_to_the_correct_section(tmp_path):
    data = circuit("Fixed1", "FlexibleBeam1", "ContactForce1", wires=[
        ("Fixed1.frame_b", "ContactForce1.frame_a"), ("FlexibleBeam1.frame_b",
                                                      "ContactForce1.frame_b"),
    ])
    data["settings"].update(end_time=.002)
    data["blocks"][1]["parameters"].update(
        radius=.03, elements=2, displayWidth=.12, displayThickness=.002)
    store = ProjectStore(tmp_path)
    store.create("", "contact", data)
    runner.run(tmp_path / "contact")
    client = create_mechanism_app(store, build=False).test_client()
    scene = client.get("/api/mechanism?path=contact").json
    assert scene["bodies"][0]["rectangular"]
    assert_allclose(scene["bodies"][0]["size"], [.12, .002, 1])
    assert {"body": 0, "radius": .03} in scene["proxies"]
    tracks = client.get("/api/mechanism/vectors",
                        query_string=dict(path="contact", revision=scene["revision"])).json
    contact, = tracks["contacts"]
    assert contact["body"] == "FlexibleBeam1" and contact["section"] == 0
    assert_allclose(contact["samples"]["0"][:6], [0, 0, -.015, 0, 0, 300])
