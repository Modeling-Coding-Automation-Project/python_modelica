"""3D project discovery, camera persistence, initial poses and time-aligned results."""

import gzip
import json
import os

import numpy as np
from numpy.testing import assert_allclose
import pytest

from src.python_modelica import projects
from src.python_modelica.app import create_mechanism_app
from src.python_modelica.blocks.electrical import validate_diagram
from src.python_modelica.projects import ProjectStore, RevisionConflict
from src.python_modelica.simulations import runner
from tests import ROOT
from tests.support.circuits import circuit


def test_preview_and_versioned_playback_chunks(tmp_path):
    store = ProjectStore(tmp_path)
    store.create("", "motion", circuit("Body1"))
    client = create_mechanism_app(store, build=False).test_client()
    preview_url = "/api/mechanism?path=motion&preview=1"
    before = client.get(preview_url).json
    assert not before.get("playback")
    file = tmp_path / "motion/result.npz"
    time = np.linspace(0, 2, 20_001)
    zeros = np.zeros_like(time)
    np.savez(file, time=time, Body1_x=time**2, Body1_y=time, Body1_z=zeros,
             Body1_qw=np.ones_like(time), Body1_qx=zeros, Body1_qy=zeros, Body1_qz=zeros)
    preview = client.get(preview_url).json
    assert preview["playback"] and preview["bodies"] == before["bodies"]
    assert preview["frames"] == preview["time"] == []
    revision = preview["revision"]
    assert client.get(f"{preview_url}&revision={revision}").status_code == 204
    url = f"/api/mechanism/playback?path=motion&revision={revision}"
    rows = []
    offset = 0
    while offset < len(time):
        response = client.get(f"{url}&offset={offset}", headers={
                              "Accept-Encoding": "gzip"})
        assert response.status_code == 200 and response.content_encoding == "gzip"
        assert int(response.headers["X-Playback-Samples"]) == len(time)
        chunk = np.frombuffer(gzip.decompress(
            response.data), dtype="<f8").reshape(-1, 8)
        assert len(chunk) == min(len(time) - offset,
                                 int(response.headers["X-Chunk-Samples"]))
        rows.append(chunk)
        offset += len(chunk)
    assert len(rows) > 1
    scene = client.get("/api/mechanism?path=motion").json
    expected = np.column_stack([time, np.reshape(scene["frames"], (-1, 7))])
    np.testing.assert_array_equal(np.concatenate(rows), expected)
    for offset, status in [("bad", 400), (-1, 400), (1, 416), (len(time), 416)]:
        assert client.get(f"{url}&offset={offset}").status_code == status
    file.unlink()
    assert client.get(f"{url}&offset=0").status_code == 409
    assert client.get(preview_url).json == before


@pytest.mark.parametrize("samples", [1, 2, 4])
def test_velocity_playback_prefers_world_signals_and_handles_pose_only_logs(tmp_path, samples):
    data = circuit("Body1", "WorldForce1", wires=[
                   ("Body1.frame_a", "WorldForce1.frame_b")])
    data["blocks"][0]["initial"] = dict(vx=4, vy=-3, vz=2)
    store = ProjectStore(tmp_path)
    store.create("", "motion", data)
    client = create_mechanism_app(store, build=False).test_client()
    api = "/api/mechanism?path=motion&velocity=1"
    preview = client.get(api).json
    assert preview["bodies"][0]["velocity"] == preview["sources"][0]["velocity"] == [
        4, -3, 2]
    time = np.array([0., .25, .7, 1.])[:samples]
    zeros = np.zeros_like(time)
    file = tmp_path / "motion/result.npz"
    poses = dict(time=time, Body1_x=time**2, Body1_y=-time, Body1_z=zeros,
                 Body1_qw=np.ones_like(time), Body1_qx=zeros, Body1_qy=zeros, Body1_qz=zeros)
    np.savez(file, **poses)
    scene = client.get(api).json
    # Use the initial velocity for a singleton, a secant for two samples and
    # a quadratic on an irregular grid, including the first and last samples.
    expected = np.column_stack([2 * time, -np.ones_like(time), zeros])
    if samples == 1:
        expected[0] = [4, -3, 2]
    elif samples == 2:
        expected[:, 0] = .25
    assert_allclose(scene["velocities"], [expected.ravel()] * 2, atol=1e-14)

    # Logged velocities are independent of the displayed trajectory's slope.
    np.savez(file, **poses, Body1_vx=4 + time,
             Body1_vy=-3 - time, Body1_vz=2 - time)
    scene = client.get(api).json
    expected = np.column_stack([4 + time, -3 - time, 2 - time])
    assert_allclose(scene["velocities"], [expected.ravel()] * 2)
    raw = client.get("/api/mechanism/playback", query_string=dict(
        path="motion", revision=scene["revision"], offset=0, velocity=1))
    rows = np.frombuffer(raw.data, dtype="<f8").reshape(samples, 24)
    assert_allclose(rows[:, -6:], np.column_stack([expected, expected]))


def test_camera_is_independent_of_model_revision_and_results(tmp_path):
    store = ProjectStore(tmp_path)
    saved = store.create("", "view", circuit("Body1"))
    folder = tmp_path / "view"
    runner.run(folder)
    signature = runner.project_signature(folder)
    scripts = {p: p.stat().st_mtime_ns for p in folder.glob("*.py")}
    client = create_mechanism_app(store, build=False).test_client()
    scene = client.get("/api/mechanism").json
    assert scene["camera"] is None and scene["time"]
    camera = dict(target=[3, 2, -1], yaw=0.7, pitch=-np.pi / 2, distance=5, navball=True,
                  followPosition=dict(name="Body1", offset=[3, 2, 4]),
                  followRotation=dict(name="Body1", anchor=[0, 0, 0], quaternion=[.5, .5, .5, .5]))
    response = client.put("/api/mechanism/camera",
                          json=dict(path="view", camera=camera))
    assert response.status_code == 204
    assert not (folder / "camera.json").exists()
    diagram = {**saved["diagram"], "camera": camera}
    assert json.loads((folder / "diagram.json").read_bytes()) == diagram
    assert store.load("view") == {**saved, "diagram": diagram}
    assert runner.project_signature(folder) == signature
    assert scripts == {p: p.stat().st_mtime_ns for p in folder.glob("*.py")}
    assert client.get("/api/mechanism").json == {**scene, "camera": camera}
    store.create("", "copy", saved["diagram"], source_path="view")
    assert client.get("/api/mechanism?path=copy").json["camera"] == camera
    store.save(**saved, camera={**camera, "distance": 2})
    assert client.get("/api/mechanism?path=view").json["time"] == scene["time"]
    # An editor opened before the camera save can still save model edits.
    saved["diagram"]["blocks"][0]["parameters"]["m"] = 7
    edited = store.save(**saved)
    assert edited["diagram"]["camera"]["distance"] == 2
    assert client.get("/api/mechanism?path=view").json["time"] == []
    store.save_camera("view", camera)
    assert store.load("view")["diagram"]["blocks"][0]["parameters"]["m"] == 7
    with pytest.raises(RevisionConflict):
        store.save(**saved)


def test_camera_save_retries_when_windows_preview_holds_diagram_open(tmp_path, monkeypatch):
    store = ProjectStore(tmp_path)
    saved = store.create("", "view", circuit("Body1"))
    client = create_mechanism_app(store, build=False).test_client()
    file = tmp_path / "view" / "diagram.json"
    stamp = file.stat().st_mtime_ns
    camera = dict(target=[1, 2, 3], yaw=0, pitch=0, distance=5)
    replace = os.replace
    conflicts = [32, 5]

    def busy(source, target):
        if target == file and conflicts:
            error = PermissionError("diagram open for preview")
            error.winerror = conflicts.pop(0)
            raise error
        replace(source, target)

    monkeypatch.setattr(os, "replace", busy)
    response = client.put("/api/mechanism/camera",
                          json=dict(path="view", camera=camera))
    assert response.status_code == 204
    assert not conflicts
    assert store.load("view") == {
        **saved, "diagram": {**saved["diagram"], "camera": camera}}
    assert file.stat().st_mtime_ns == stamp


@pytest.mark.parametrize("error, status", [(PermissionError("access denied"), 403), (OSError("disk failure"), 500)])
def test_camera_save_reports_persistent_file_errors(tmp_path, monkeypatch, error, status):
    store = ProjectStore(tmp_path)
    saved = store.create("", "view", circuit("Body1"))
    client = create_mechanism_app(store, build=False).test_client()
    camera = dict(target=[1, 2, 3], yaw=0, pitch=0, distance=5)

    if isinstance(error, PermissionError):
        error.winerror = 5

    def fail_replace(source, target):
        raise error

    monkeypatch.setattr(os, "replace", fail_replace)
    response = client.put("/api/mechanism/camera",
                          json=dict(path="view", camera=camera))
    assert response.status_code == status
    assert store.load("view") == saved


def test_invalid_camera_cannot_overwrite_view_or_break_preview(tmp_path):
    store = ProjectStore(tmp_path)
    store.create("", "view", circuit("Body1"))
    client = create_mechanism_app(store, build=False).test_client()
    file = tmp_path / "view" / "diagram.json"
    original = file.read_bytes()
    assert client.get("/api/mechanism").json["camera"] is None
    camera = dict(target=[1, 2, 3], yaw=0, pitch=0, distance=1)
    rotation = dict(name="Body1", anchor=[1, 2, 3], quaternion=[1, 0, 0, 0])
    for bad in [dict(target=[0]), dict(target=[0, True, 4]), dict(distance=0),
                dict(pitch=2), dict(yaw=float("nan")), dict(aspect=2),
                dict(navball=1), dict(navball="false"), dict(navball=None),
                dict(followPosition=True), dict(
                    followPosition={"name": "Body1"}),
                dict(followPosition={"name": "", "offset": [0, 1, 2]}),
                dict(followPosition={"name": "Body1",
                     "offset": [0, 1, float("inf")]}),
                dict(followPosition={"name": "Body1", "offset": [1, 2]}),
                dict(followRotation=True), dict(
                    followRotation={"name": "Body1"}),
                dict(followRotation=dict(rotation, anchor=[1, 2])),
                dict(followRotation=dict(rotation, quaternion=[0, 0, 0, 0])),
                dict(followRotation=dict(rotation, quaternion=[1, 2, 3])),
                dict(followRotation=dict(
                    rotation, quaternion=[1, 0, 0, float("nan")])),
                dict(followRotation=rotation, followPosition=dict(name="Other", offset=[0, 0, 0]))]:
        body = dict(path="view", camera={**camera, **bad})
        assert client.put("/api/mechanism/camera",
                          json=body).status_code == 400
        with pytest.raises(ValueError):
            validate_diagram({**circuit("Body1"), "camera": body["camera"]})
    assert file.read_bytes() == original
    assert not (file.parent / "camera.json").exists()
    file.unlink()
    other = tmp_path / "outside.json"
    other.write_text("unchanged")
    file.symlink_to(other)
    for path, status in [("view", 404), ("../view", 400), ("", 400)]:
        assert client.put("/api/mechanism/camera",
                          json=dict(path=path, camera=camera)).status_code == status
    assert file.is_symlink() and other.read_text() == "unchanged"


@pytest.mark.parametrize("field,value", [
    ("m", 0), ("I_33", 0), ("I_21", 1), ("I_31", 1), ("shape", 3), ("shape", 1.5),
    ("shape", -1), ("lengthX", 0), ("lengthY", 0),
    ("lengthZ", -1), ("red", 256), ("green", -
                                    1), ("blue", 0.5), ("r_CM_z", float("inf")),
])
def test_body_parameters(field, value):
    data = circuit("Body1")
    data["blocks"][0]["parameters"][field] = value
    with pytest.raises(ValueError):
        validate_diagram(data)


def test_initial_visibility_is_a_body_only_boolean():
    for kind, value in [("Body1", 0), ("Body1", "false"), ("Body1", None), ("Fixed1", False)]:
        data = circuit(kind)
        data["blocks"][0]["visible"] = value
        with pytest.raises(ValueError):
            validate_diagram(data)


def test_commented_bodies_are_absent_from_preview_and_discovery(tmp_path):
    data = circuit("Body1", "Body2")
    data["blocks"][0]["commented"] = True
    store = ProjectStore(tmp_path)
    saved = store.create("", "demo", data)
    client = create_mechanism_app(store, build=False).test_client()
    preview = client.get("/api/mechanism").json
    assert [body["name"] for body in preview["bodies"]] == ["Body2"]
    data["blocks"][1]["commented"] = True
    store.save("demo", data, saved["revision"])
    assert client.get("/api/mechanism/projects").json["projects"] == []


def test_contact_shapes_follow_body_and_transformed_fixed_plane(tmp_path):
    data = circuit("Body1", "Fixed1", "FixedTranslation1", "FixedRotation1",
                   "FixedTranslation2", "ContactForce1", wires=[
                       ("Body1.frame_a", "FixedTranslation1.frame_b"),
                       ("FixedTranslation1.frame_a", "ContactForce1.frame_b"),
                       ("Fixed1.frame_b", "FixedRotation1.frame_a"),
                       ("FixedRotation1.frame_b", "FixedTranslation2.frame_a"),
                       ("FixedTranslation2.frame_b", "ContactForce1.frame_a"),
                   ])
    body, _, shift, rotation, plane_shift, _ = data["blocks"]
    body["parameters"].update(shape=1, lengthX=2, lengthY=1.5, lengthZ=.8)
    shift["parameters"]["offset_y"] = .25
    rotation["parameters"].update(ny=1, nz=0, angle=np.pi / 2)
    plane_shift["parameters"]["offset_z"] = -2
    store = ProjectStore(tmp_path)
    store.create("", "proxy", data)
    scene = create_mechanism_app(
        store, build=False).test_client().get("/api/mechanism").json
    # A rigidly connected body keeps its own geometry even at an offset contact pin.
    solid, plane = scene["proxies"]
    assert solid == {"body": 0}
    assert scene["bodies"][0]["shape"] == "cylinder"
    assert scene["bodies"][0]["size"] == [2, 1.5, .8]
    assert plane["body"] is None
    assert_allclose(plane["center"], [-2, 0, 0], atol=1e-14)
    assert_allclose(plane["axes"][2], [1, 0, 0], atol=1e-14)


def test_contact_uses_rotated_body_geometry_even_when_fixed_is_last(tmp_path):
    data = circuit("Body1", "Body2", "ContactForce1", "Fixed1", wires=[
        ("Body1.frame_a", "ContactForce1.frame_a"),
        ("Body2.frame_a", "ContactForce1.frame_b"),
        ("Fixed1.frame_b", "ContactForce1.frame_b"),
    ])
    data["settings"]["end_time"] = 0
    sphere, floor, _, _ = data["blocks"]
    sphere["parameters"]["shape"] = 2
    sphere["initial"] = dict(x=1.99, z=-1)
    floor["initial"] = dict(x=1, qy=1, vx=5)
    store = ProjectStore(tmp_path)
    store.create("", "floor", data)
    scene = create_mechanism_app(
        store, build=False).test_client().get("/api/mechanism").json
    assert scene["proxies"] == [{"body": 0}, {"body": 1}]
    assert_allclose(scene["bodies"][1]["position"], [1, 0, 0])
    assert_allclose(scene["bodies"][1]["quaternion"],
                    np.array([1, 0, 1, 0]) / np.sqrt(2))
    # The box turns local +Z into world +X, putting its top at x=2.
    # The sphere extends to x=1.99 and the fixed box has zero velocity.
    y = runner.run(tmp_path / "floor").variables
    assert_allclose(y["ContactForce1_gap"], -.01)
    assert_allclose(y["ContactForce1_fn"], 100)


def test_vectors_use_the_full_recording_even_when_playback_is_decimated(tmp_path):
    data = circuit("Body1", "WorldForce1", "WorldTorque1", "RInterface1", wires=[
        ("Body1.frame_a", "WorldForce1.frame_b"), ("Body1.frame_a",
                                                   "WorldTorque1.frame_b"),
        ("Body1.frame_a", "RInterface1.frame_b"),
    ])
    data["blocks"][1]["controller"] = {"write": ["fx"]}
    data["blocks"][2]["parameters"]["tz"] = -10
    store = ProjectStore(tmp_path)
    store.create("", "loads", data)
    client = create_mechanism_app(store, build=False).test_client()
    scene = "/api/mechanism?path=loads&preview=1"
    preview = client.get(scene).json
    assert preview["vectors"]["reference"]["torque"] == 10
    time = np.arange(90_001, dtype=float)
    # Deliberately bias the 30,000 playback samples. Include an idle period.
    indices = np.linspace(0, len(time) - 1, 30_000, dtype=int)
    force = np.full_like(time, -3)
    force[indices] = 1000
    force[1::6] = 0
    torque = np.full_like(time, -2)
    torque[indices] = 4
    file = tmp_path / "loads/result.npz"
    np.savez(file, time=time, WorldForce1_fx=force, RInterface1_tau=torque)
    revision = client.get(scene).json["revision"]
    url = f"/api/mechanism/vectors?path=loads&revision={revision}"
    response = client.get(url, headers={"Accept-Encoding": "gzip"})
    assert response.content_encoding == "gzip"
    tracks = json.loads(gzip.decompress(response.data))
    assert tracks["reference"] == {"force": 3, "torque": 7}
    axis, = tracks["interfaces"]
    assert axis["kind"] == "torque" and axis["name"] == "RInterface1"
    assert axis["axis"] == [0, 0, 1]
    assert_allclose(axis["values"], torque[indices])
    file.unlink()
    assert client.get(url).status_code == 409


def test_contact_vector_endpoint_keeps_only_touching_rows_and_supports_pose_only_results(tmp_path):
    data = circuit("Body1", "Fixed1", "ContactForce1", wires=[
        ("Body1.frame_a", "ContactForce1.frame_a"), ("Fixed1.frame_b",
                                                     "ContactForce1.frame_b"),
    ])
    data["blocks"][0]["parameters"].update(shape=2, r_CM_x=.25)
    store = ProjectStore(tmp_path)
    store.create("", "ball", data)
    client = create_mechanism_app(store, build=False).test_client()
    positions = dict(Body1_x=[0., 0.], Body1_y=[0., 0.], Body1_z=[.1, -.01],
                     Body1_qw=[1., 1.], Body1_qx=[0., 0.], Body1_qy=[0., 0.], Body1_qz=[0., 0.])

    def tracks(**signals):
        np.savez(tmp_path / "ball/result.npz",
                 time=[0., .1], **positions, **signals)
        scene = client.get("/api/mechanism?path=ball&preview=1").json
        return client.get("/api/mechanism/vectors", query_string={
            "path": "ball", "revision": scene["revision"],
        }).json

    assert tracks()["contacts"] == []
    result = tracks(ContactForce1_fx=[0., 0.], ContactForce1_fy=[
                    0., 0.], ContactForce1_fz=[0., 100.])
    body, = result["contacts"]
    assert body["body"] == "Body1" and body["center"] == [.25, .5, .5]
    assert list(body["samples"]) == ["1"]
    assert_allclose(body["samples"]["1"], [.5, .5, .005,
                    0, 0, 100, 0, -25, 0], atol=1e-12)
    assert result["reference"] == {"force": 100, "torque": 25}


def test_vector_chunks_match_full_json_and_expire_on_new_result(tmp_path, monkeypatch):
    from src.python_modelica import mechanism

    data = circuit("Body1", "RInterface1", wires=[
                   ("Body1.frame_a", "RInterface1.frame_b")])
    ProjectStore(tmp_path).create("", "loads", data)
    client = create_mechanism_app(tmp_path, build=False).test_client()
    file = tmp_path / "loads/result.npz"
    time = np.linspace(0., 2., 40_001)
    np.savez(file, time=time, RInterface1_tau=np.sin(time))
    revision = client.get(
        "/api/mechanism?path=loads&preview=1").json["revision"]
    url = f"/api/mechanism/vectors?path=loads&revision={revision}"
    whole = client.get(url).data
    assert len(whole) > 512 * 1024

    def unexpected_rebuild(*args):
        pytest.fail("A chunk request recomputed the same loads")

    monkeypatch.setattr(mechanism, "_vector_tracks", unexpected_rebuild)
    received = bytearray()
    while len(received) < len(whole):
        response = client.get(f"{url}&offset={len(received)}", headers={
                              "Accept-Encoding": "gzip"})
        assert response.status_code == 200
        assert int(response.headers["X-Vector-Bytes"]) == len(whole)
        size = int(response.headers["X-Chunk-Bytes"])
        chunk = gzip.decompress(response.data)
        assert len(chunk) == min(size, len(whole) - len(received))
        received.extend(chunk)
    assert received == whole
    for offset, status in [(-1, 400), ("bad", 400), (len(whole), 416)]:
        assert client.get(f"{url}&offset={offset}").status_code == status
    np.savez(file, time=time[:2], RInterface1_tau=[1., -1.])
    assert client.get(f"{url}&offset={size}").status_code == 409


def test_contact_preview_skips_unwired_pins_and_repeated_bodies(tmp_path):
    data = circuit("Body1", "Body2", "Fixed1", "ContactForce1", "ContactForce2", wires=[
        ("Body2.frame_a", "ContactForce1.frame_b"),
        ("Body2.frame_a", "ContactForce2.frame_a"),
        ("Fixed1.frame_b", "ContactForce2.frame_b"),
    ])
    store = ProjectStore(tmp_path)
    store.create("", "unfinished", data)
    scene = create_mechanism_app(
        store, build=False).test_client().get("/api/mechanism").json
    assert len(scene["bodies"]) == 2
    solid, plane = scene["proxies"]
    assert solid == {"body": 1}
    assert plane == {"body": None, "center": [
        0, 0, 0], "axes": np.eye(3).tolist()}


def test_preview_sends_only_hull_points_or_contact_mode_for_imports(tmp_path):
    store = ProjectStore(tmp_path)
    saved = store.create("", "surface", circuit("Body1"))
    (tmp_path / "surface" / "floor.obj").write_text("v 0 0 0\nv 1 0 0\nv 0 0 1\nf 1 2 3\n")
    data = circuit("Body1", "Body2", "ContactForce1", wires=[
        ("Body1.frame_a", "ContactForce1.frame_a"), ("Body2.frame_a",
                                                     "ContactForce1.frame_b"),
    ])
    first, second = data["blocks"][:2]
    for body in (first, second):
        body["parameters"]["shape"] = 3
        body["mesh"] = "./floor.obj"
    del first["parameters"]["contactShape"]
    second["parameters"]["contactShape"] = 1
    saved = store.save("surface", data, saved["revision"])
    client = create_mechanism_app(store, build=False).test_client()
    hull, road = client.get("/api/mechanism?path=surface").json["proxies"]
    assert hull["body"] == 0 and hull["points"]
    assert road == {"body": 1, "contactShape": 1}
    first["parameters"]["contactShape"] = 2
    store.save("surface", data, saved["revision"])
    assert client.get(
        "/api/mechanism?path=surface").json["proxies"] == [{"body": 0, "contactShape": 2}, road]


def test_interface_preview_uses_drive_coordinate_and_matches_playback(tmp_path):
    data = circuit("TInterface1", "Vel1", "Fixed1", "Body1", "Ref1", wires=[
        ("TInterface1.p", "Vel1.p"), ("TInterface1.n",
                                      "Vel1.n"), ("Vel1.n", "Ref1.p"),
        ("TInterface1.frame_b", "Body1.frame_a"), ("TInterface1.frame_a", "Fixed1.frame_b"),
    ])
    data["settings"].update(end_time=.02, time_step=.01)
    data["blocks"][1]["initial"] = {"s": .4}
    store = ProjectStore(tmp_path)
    store.create("", "guided", data)
    client = create_mechanism_app(store, build=False).test_client()
    preview = client.get("/api/mechanism").json
    assert preview["joints"][0]["type"] == "TranslationalMultibodyInterface"
    assert_allclose(preview["joints"][0]["position"], [.4, 0, 0])
    assert_allclose(preview["bodies"][0]["position"], [.4, 0, 0])
    assert preview["joints"][0]["velocity"] == preview["bodies"][0]["velocity"] == [
        1, 0, 0]
    runner.run(tmp_path / "guided")
    scene = client.get("/api/mechanism").json
    track = np.array(scene["jointFrames"][0]).reshape((-1, 7))
    assert_allclose(track[:, 0], [.4, .41, .42])
    assert_allclose(scene["frames"][0], track.ravel())


def test_shared_body_and_joint_frames_for_all_joint_types(tmp_path):
    kinds = ["Prismatic", "Revolute", "Cylindrical",
             "Universal", "Planar", "Spherical"]
    names = [kind + "1" for kind in kinds]
    bodies = [f"Body{i}" for i in range(len(names))]
    data = circuit(*names, *reversed(bodies), wires=[
        (name + ".frame_b", body + ".frame_a") for name, body in zip(names, bodies, strict=True)
    ])
    data["settings"].update(end_time=.02, time_step=.01)
    for i, block in enumerate(data["blocks"][:len(names)]):
        block["parameters"]["offset_y"] = i
    store = ProjectStore(tmp_path)
    store.create("", "joints", data)
    runner.run(tmp_path / "joints")
    scene = create_mechanism_app(
        store, build=False).test_client().get("/api/mechanism").json
    assert [j["type"] for j in scene["joints"]] == kinds
    assert [j["name"] for j in scene["joints"]] == names
    assert [j["position"] for j in scene["joints"]] == [[0, i, 0]
                                                        for i in range(len(names))]
    assert scene["jointFrames"] == scene["frames"][::-1]


def test_double_pendulum_pivots_use_world_pose_before_and_after_run(tmp_path):
    data = json.loads(
        (ROOT / "src/python_modelica/examples/double_pendulum.json").read_bytes())
    data["settings"].update(end_time=.1)
    store = ProjectStore(tmp_path)
    store.create("", "pendulum", data)
    client = create_mechanism_app(store, build=False).test_client()
    preview = client.get("/api/mechanism").json
    assert [j["name"] for j in preview["joints"]] == ["Revolute1", "Revolute2"]
    assert preview["jointFrames"] == []
    y = runner.run(tmp_path / "pendulum").variables
    scene = client.get("/api/mechanism").json
    assert scene["joints"] == preview["joints"]
    first, second = np.reshape(
        scene["jointFrames"], (2, len(scene["time"]), 7))
    for joint, track in zip(scene["joints"], (first, second), strict=True):
        assert_allclose(joint["position"] + joint["quaternion"], track[0])
    a, b = y["Revolute1_phi"], y["Revolute2_phi"]
    # Both bodies are attached via rigid offsets. Neither body origin is its pivot.
    assert_allclose(first[:, 2], 1.5)
    assert_allclose(second[:, 0], -.6 * np.sin(a))
    assert_allclose(second[:, 2], 1.5 - .6 * np.cos(a))
    assert_allclose(second[:, 3], np.cos((a + b) / 2))
    assert_allclose(second[:, 5], np.sin((a + b) / 2))


def test_closed_chain_cut_joint_keeps_world_support_pose(tmp_path):
    data = json.loads(
        (ROOT / "src/python_modelica/examples/four_bar.json").read_bytes())
    data["settings"].update(end_time=.02)
    store = ProjectStore(tmp_path)
    store.create("", "loop", data)
    runner.run(tmp_path / "loop")
    scene = create_mechanism_app(
        store, build=False).test_client().get("/api/mechanism").json
    assert scene["joints"][-1]["name"] == "Revolute4"
    assert_allclose(scene["jointFrames"][:3], scene["frames"], atol=1e-12)
    assert_allclose(scene["jointFrames"][-1],
                    [1, 0, 1, 1, 0, 0, 0] * len(scene["time"]))


def test_force_and_torque_share_a_rotating_offset_without_rotating_the_loads(tmp_path):
    data = circuit("Revolute1", "Body1", "FixedTranslation1", "WorldForce1", "WorldTorque1", wires=[
        ("Revolute1.frame_b", "Body1.frame_a"),
        ("Body1.frame_a", "FixedTranslation1.frame_a"),
        ("FixedTranslation1.frame_b", "WorldForce1.frame_b"),
        ("FixedTranslation1.frame_b", "WorldTorque1.frame_b"),
    ])
    data["settings"].update(time_step=.01, end_time=.05)
    joint, _, offset, force, torque = data["blocks"]
    joint["parameters"].update(offset_x=3, offset_z=4)
    joint["initial"] = dict(phi=np.pi / 2, w=2)
    offset["parameters"]["offset_x"] = .5
    force["parameters"]["fx"] = 2
    torque["parameters"]["ty"] = -1
    store = ProjectStore(tmp_path)
    store.create("", "loads", data)
    client = create_mechanism_app(store, build=False).test_client()
    preview = client.get("/api/mechanism").json
    assert preview["sourceFrames"] == preview["sourceVectors"] == []
    assert [s["name"] for s in preview["sources"]] == [
        "WorldForce1", "WorldTorque1"]
    assert [s["type"]
            for s in preview["sources"]] == ["WorldForce", "WorldTorque"]
    assert [s["vector"] for s in preview["sources"]] == [[2, 0, 0], [0, -1, 0]]
    for source in preview["sources"]:
        assert_allclose(source["position"], [3, .5, 4])
        assert_allclose(source["quaternion"],
                        np.array([1, 0, 0, 1]) / np.sqrt(2))
        assert_allclose(source["velocity"], [-1, 0, 0], atol=1e-14)
    variables = runner.run(tmp_path / "loads").variables
    angles = variables["Revolute1_phi"]
    scene = client.get("/api/mechanism").json
    assert scene["sources"] == preview["sources"]
    assert scene["sourceVectors"] == [[], []]
    assert scene["sourceFrames"][0] == scene["sourceFrames"][1]
    track = np.reshape(scene["sourceFrames"][0], (-1, 7))
    assert_allclose(track[:, 0], 3 + .5 * np.cos(angles))
    assert_allclose(track[:, 1], .5 * np.sin(angles))
    assert_allclose(track[:, 2], 4)
    assert_allclose(track[:, 3:], np.reshape(
        scene["jointFrames"][0], (-1, 7))[:, 3:])
    raw = client.get("/api/mechanism/playback", query_string=dict(
        path="loads", revision=scene["revision"], offset=0))
    poses = scene["frames"] + scene["jointFrames"] + scene["sourceFrames"]
    vectors = np.tile([2, 0, 0, 0, -1, 0], (len(angles), 1))
    expected = np.column_stack(
        [scene["time"], *(np.reshape(p, (-1, 7)) for p in poses), vectors])
    np.testing.assert_array_equal(np.frombuffer(
        raw.data, dtype="<f8"), expected.ravel())
    raw = client.get("/api/mechanism/playback", query_string=dict(
        path="loads", revision=scene["revision"], offset=0, velocity=1))
    rows = np.frombuffer(raw.data, dtype="<f8").reshape(len(angles), -1)
    np.testing.assert_array_equal(rows[:, :-12], expected)
    # The body and joint share a fixed pivot.
    assert_allclose(rows[:, -12:-6], 0)
    speed = .5 * variables["Revolute1_w"]
    velocity = np.column_stack(
        [-speed * np.sin(angles), speed * np.cos(angles), np.zeros_like(speed)])
    assert_allclose(
        rows[:, -6:], np.column_stack([velocity, velocity]), atol=1e-14)


@pytest.mark.parametrize("controlled", [False, True])
def test_fixed_wing_marker_tracks_air_load_at_the_mount(tmp_path, controlled):
    data = circuit("Body1", "FixedTranslation1", "FixedWingForce1", wires=[
        ("Body1.frame_a", "FixedTranslation1.frame_a"), ("FixedTranslation1.frame_b",
                                                         "FixedWingForce1.frame_b"),
    ])
    data["settings"].update(time_step=.001, end_time=.004)
    body, mount, wing = data["blocks"]
    body["initial"] = dict(vx=10)
    mount["parameters"]["offset_x"] = 1
    wing["parameters"].update(
        S=2, rho=1, CL0=0, CLalpha=4, CLmax=1, CD0=.02, k=0, incidence=.1)
    if controlled:
        wing["controller"] = {"write": ["incidence"]}
        data["controller_code"] = "FixedWingForce1_incidence = 0.1 - 5 * time"
    store = ProjectStore(tmp_path)
    store.create("", "wing", data)
    client = create_mechanism_app(store, build=False).test_client()
    source, = client.get("/api/mechanism").json["sources"]
    assert source["type"] == "FixedWingForce"
    assert_allclose(source["position"], [1, 0, 0])
    assert_allclose(source["vector"], [-2, 0, 40])
    result = runner.run(tmp_path / "wing")
    scene = client.get("/api/mechanism").json
    forces = np.column_stack(
        [result.variables["FixedWingForce1_f" + a] for a in "xyz"])
    assert np.ptp(forces[:, 2]) > 1
    assert_allclose(scene["sourceVectors"][0], forces.ravel())
    raw = client.get("/api/mechanism/playback", query_string=dict(
        path="wing", revision=scene["revision"], offset=0))
    samples = np.frombuffer(raw.data, dtype="<f8").reshape(
        len(result.time), -1)
    assert_allclose(samples[:, -3:], forces)
    assert_allclose(samples[:, -10:-3],
                    np.reshape(scene["sourceFrames"][0], (-1, 7)))


def test_body_mounted_sources_use_recorded_writes_and_keep_constant_components(tmp_path):
    data = circuit("Body1", "WorldTorque1", "WorldForce1", wires=[
        ("Body1.frame_a", "WorldForce1.frame_b"), ("Body1.frame_a",
                                                   "WorldTorque1.frame_b"),
    ])
    data["settings"].update(time_step=.01, end_time=.03)
    body, torque, force = data["blocks"]
    body["initial"] = dict(x=1, vz=2)
    force["parameters"]["fy"] = 3
    force["controller"] = {"write": ["fz", "fx"]}
    torque["parameters"]["tx"] = -2
    torque["controller"] = {"write": ["ty"]}
    data["controller_code"] = (
        "WorldForce1_fz = time * 2\nWorldForce1_fx = 1.5 - time\nWorldTorque1_ty = -0.25 - time"
    )
    store = ProjectStore(tmp_path)
    store.create("", "driven", data)
    time = runner.run(tmp_path / "driven").time
    scene = create_mechanism_app(
        store, build=False).test_client().get("/api/mechanism").json
    assert scene["sourceFrames"] == scene["frames"] * 2
    torque, force = np.reshape(scene["sourceVectors"], (2, len(time), 3))
    assert_allclose(torque[:, 0], -2)
    assert_allclose(torque[:, 1], -.25 - time)
    assert_allclose(torque[:, 2], 0)
    assert_allclose(force[:, 0], 1.5 - time)
    assert_allclose(force[:, 1], 3)
    assert_allclose(force[:, 2], 2 * time)


def test_reversed_joint_on_a_floating_subsystem_tracks_its_frame_b(tmp_path):
    child = circuit("Body1", "FixedRotation1", "Revolute1", "FixedTranslation1", "Body2", wires=[
        ("Body1.frame_a", "FixedRotation1.frame_a"),
        ("FixedRotation1.frame_b", "Revolute1.frame_b"),
        ("Revolute1.frame_a", "FixedTranslation1.frame_a"),
        ("FixedTranslation1.frame_b", "Body2.frame_a"),
    ])
    del child["settings"]
    base, rotation, joint, shift, _ = child["blocks"]
    base["initial"] = dict(x=2, y=-1, z=3, vx=1, wy=2)
    rotation["parameters"]["angle"] = np.pi / 2
    joint["initial"] = dict(phi=.4, w=1)
    shift["parameters"]["offset_x"] = .2
    data = circuit()
    data["settings"].update(end_time=.03, time_step=.01)
    data["blocks"].append(dict(type="Subsystem", id="stage", name="Stage", x=0, y=0,
                               rotation=0, parameters={}, diagram=child))
    store = ProjectStore(tmp_path)
    store.create("", "floating", data)
    runner.run(tmp_path / "floating")
    scene = create_mechanism_app(store, build=False).test_client().get(
        "/api/mechanism?velocity=1").json
    assert scene["joints"][0]["name"] == "Stage.Revolute1"
    assert scene["joints"][0]["velocity"] == [1, 0, 0]
    assert_allclose(scene["velocities"][2], scene["velocities"][0])
    track = np.reshape(scene["jointFrames"], (-1, 7))
    base = np.reshape(scene["frames"][0], (-1, 7))
    assert_allclose(track[:, :3], base[:, :3])
    # frame_b stays rotated 90 degrees around the floating base's local Z.
    w, x, y, z = base[:, 3:].T
    assert_allclose(track[:, 3:], np.column_stack(
        [w - z, x + y, y - x, w + z]) / np.sqrt(2))


def test_frame_validation():
    for other in ("M1", "J1", "R1", "Mass1"):
        with pytest.raises(ValueError, match="マルチボディ"):
            validate_diagram(circuit("Body1", other, wires=[
                             ("Body1.frame_a", other + ".p")]))
    data = circuit("Revolute1", "Body1", wires=[
                   ("Revolute1.frame_b", "Body1.frame_a")])
    data["settings"]["gravity"] = -1
    with pytest.raises(ValueError, match="重力"):
        validate_diagram(data)
    data["settings"]["gravity"] = 0
    joint, body = data["blocks"]
    joint["parameters"]["nz"] = 0
    with pytest.raises(ValueError, match="軸"):
        validate_diagram(data)
    joint["parameters"]["ny"] = 2
    body["initial"] = {"qw": 0}
    with pytest.raises(ValueError, match="クオータニオン"):
        validate_diagram(data)
    body["initial"]["qz"] = 1
    assert validate_diagram(data) == data


def test_save_and_rerun_with_identical_file_timestamps(tmp_path, monkeypatch):
    store = ProjectStore(tmp_path)
    saved = store.create("", "motion", circuit("Body1"))
    folder = tmp_path / "motion"
    client = create_mechanism_app(store, build=False).test_client()
    url = "/api/mechanism?path=motion"

    # Force the same filesystem clock tick for both results and the intervening save.
    stamp = (folder / "diagram.json").stat().st_mtime_ns
    stage_file = projects._stage_file
    save_archive = np.savez_compressed

    def stage(path, *args):
        stage_file(path, *args)
        if path.name == "diagram.json":
            os.utime(path, ns=(stamp, stamp))

    def archive(path, **arrays):
        save_archive(path, **arrays)
        os.utime(path, ns=(stamp, stamp))

    monkeypatch.setattr(projects, "_stage_file", stage)
    monkeypatch.setattr(np, "savez_compressed", archive)
    runner.run(folder)
    assert client.get(url).json["time"]
    saved["diagram"]["blocks"][0]["parameters"]["lengthX"] = 3
    store.save(**saved)
    preview = client.get(url).json
    assert preview["stale"] and not preview["time"] and not preview["frames"]
    assert preview["bodies"][0]["size"][0] == 3
    runner.run(folder)
    assert client.get(url).json["time"]


@pytest.mark.parametrize("shape, name", [(1, "cylinder"), (2, "sphere")])
def test_preview_without_results_and_invalidation_after_save(tmp_path, shape, name):
    store = ProjectStore(tmp_path)
    client = create_mechanism_app(store, build=False).test_client()
    api = "/api/mechanism"
    store.create("", "circuit", circuit("R1"))
    assert client.get(api).json["bodies"] == []
    data = circuit("Body1")
    data["settings"].update(time_step=0.01, end_time=0.5, gravity=2)
    body, = data["blocks"]
    body["initial"] = dict(x=1, y=-2, z=5, qw=2, qz=2)
    body["parameters"].update(shape=shape, lengthX=1.2,
                              lengthY=0.8, lengthZ=2, red=190, green=70, blue=0)
    project = store.create("", name, data)
    assert client.get(api + "/projects").json == {"projects": [name]}
    preview = client.get(api).json
    assert preview["path"] == name
    assert preview["time"] == preview["frames"] == []
    obj, = preview["bodies"]
    assert obj["position"] == [1, -2, 5] and obj["color"] == [190, 70, 0]
    assert obj["shape"] == name
    assert obj["size"] == [1.2, 0.8, 2]
    assert_allclose(obj["quaternion"], np.array([1, 0, 0, 1]) / np.sqrt(2))
    url = api + f"?path={name}&revision=" + preview["revision"]
    assert client.get(url).status_code == 204
    runner.run(tmp_path / name)
    scene = client.get(url).json
    assert scene["bodies"] == preview["bodies"]
    assert_allclose(scene["time"], np.linspace(0, 0.5, 51))
    frames = np.reshape(scene["frames"], (-1, 7))
    assert_allclose(frames[:, 2], 5 - np.square(scene["time"]))
    assert_allclose(frames[:, 6], np.sqrt(0.5))
    body["parameters"]["lengthX"] = 3
    store.save(name, data, project["revision"])
    updated = client.get(api + "?revision=" + scene["revision"]).json
    assert updated["time"] == updated["frames"] == []
    assert updated["bodies"][0]["size"] == [3, 0.8, 2]
    assert client.get(api + "?path=../outside").status_code == 400
    assert client.post("/api/projects/run").status_code == 404
    assert client.get(
        api, headers={"Origin": "https://other.invalid"}).status_code == 403
