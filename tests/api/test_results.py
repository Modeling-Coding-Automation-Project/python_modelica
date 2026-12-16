import gzip
import json
import os
import struct
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest
from flask import Flask

from src.python_modelica.app import create_viewer_app
from src.python_modelica.simulations import results
from tests.support.circuits import circuit
from tests.support.results import project


@pytest.fixture
def client(tmp_path):
    app = Flask(__name__)
    app.testing = True
    app.register_blueprint(results.create_results_blueprint(tmp_path / "work"))
    return app.test_client()


def test_plotly_compression_and_uncompressed_recovery_ranges(tmp_path):
    http = create_viewer_app(tmp_path, build=False).test_client()
    url = "/plotly.min.js"
    headers = {"Accept-Encoding": "gzip"}
    compressed = http.get(url, headers=headers)
    assert compressed.content_encoding == "gzip" and "Accept-Encoding" in compressed.vary
    etag = compressed.headers["ETag"]
    assert http.get(url, headers={**headers, "If-None-Match": etag}).status_code == 304
    with http.get(url, headers={"Accept-Encoding": "identity"}) as plain:
        assert not plain.content_encoding
        assert len(compressed.data) < len(plain.data)
        assert gzip.decompress(compressed.data) == plain.data
        with http.get(url, headers={**headers, "Range": "bytes=100-199"}) as part:
            assert part.status_code == 206 and not part.content_encoding
            assert part.headers["ETag"] == plain.headers["ETag"] != etag
            assert part.data == plain.data[100:200]


def series(client, info, key, **window):
    return client.get("/api/results/series", query_string={
        "path": info["path"], "revision": info["revision"], "key": key, **window,
    })


def test_series_for_diagram_blocks_only(client, tmp_path):
    folder = project(tmp_path / "work/lab/回路 A")
    info, = client.get("/api/results").json["projects"]
    assert info["path"] == "lab/回路 A"
    assert isinstance(info["revision"], str)
    response = client.get("/api/results/data", query_string={"path": info["path"]})
    assert response.status_code == 200 and response.cache_control.no_store
    assert response.json == {
        **info, "samples": 2, "start": 0, "end": 0.5, "chunkSamples": 65_536,
        "signals": [
            {"key": "load_R_v", "block": "load_R", "type": "Resistor",
             "quantity": "v", "unit": "V"},
            {"key": "load_R_i", "block": "load_R", "type": "Resistor",
             "quantity": "i", "unit": "A"},
            {"key": "GND1_v", "block": "GND1", "type": "Ground",
             "quantity": "v", "unit": "V"},
            {"key": "GND1_i", "block": "GND1", "type": "Ground",
             "quantity": "i", "unit": "A"},
        ],
    }
    for key, expected in [("time", (0, 0.5)), ("load_R_v", (2, -1)), ("load_R_i", (1, -0.5))]:
        waveform = series(client, info, key)
        assert waveform.status_code == 200 and waveform.cache_control.no_store
        assert waveform.mimetype == "application/octet-stream"
        assert waveform.content_length == len(waveform.data) == 16
        assert waveform.data == struct.pack("<dd", *expected)
    assert client.post("/api/results/data").status_code == 405
    assert client.post("/api/results/series").status_code == 405
    assert {f.name for f in folder.iterdir()} == {"result.npz", "diagram.json"}


def test_thermal_and_mixed_signals_follow_component_ports(client, tmp_path):
    folder = tmp_path / "work/thermal"
    folder.mkdir(parents=True)
    diagram = circuit("Mass1", "Rth1", "Rheat1")
    (folder / "diagram.json").write_text(json.dumps(diagram))
    np.savez_compressed(folder / "result.npz", time=[0, 1], Mass1_T=[293, 294], Mass1_Q_flow=[4, 5],
                        Rth1_T=[2, 3], Rth1_Q_flow=[2, 3], Rheat1_v=[2, 3], Rheat1_i=[2, 3],
                        Rheat1_T=[293, 294], Rheat1_Q_flow=[-4, -9], Mass1_v=[0, 0])
    info = client.get("/api/results/data?path=thermal").json
    assert [(s["key"], s["quantity"], s["unit"]) for s in info["signals"]] == [
        ("Mass1_T", "T", "K"), ("Mass1_Q_flow", "Q_flow", "W"),
        ("Rth1_T", "T", "K"), ("Rth1_Q_flow", "Q_flow", "W"),
        ("Rheat1_v", "v", "V"), ("Rheat1_i", "i", "A"),
        ("Rheat1_T", "T", "K"), ("Rheat1_Q_flow", "Q_flow", "W"),
    ]
    assert [s["key"] for s in info["signals"] if s.get("difference")] == ["Rth1_T"]
    assert series(client, info, "Rheat1_Q_flow").data == struct.pack("<dd", -4, -9)
    assert series(client, info, "Mass1_v").status_code == 400


@pytest.fixture
def reads(monkeypatch):
    keys = []
    get_item = np.lib.npyio.NpzFile.__getitem__

    def record(archive, key):
        keys.append(key)
        return get_item(archive, key)

    monkeypatch.setattr(np.lib.npyio.NpzFile, "__getitem__", record)
    return keys


def test_large_series_chunks_share_one_decompression(client, tmp_path, reads):
    time = np.arange(65_536 + 17, dtype="<f8")
    volts = time * -0.5
    zeros = np.zeros_like(time)
    project(tmp_path / "work/a", time=time, load_R_v=volts, load_R_i=volts / 2,
            GND1_v=zeros, GND1_i=zeros)
    info = client.get("/api/results/data?path=a").json
    size = info["chunkSamples"]
    assert series(client, info, "time").status_code == 400
    assert series(client, info, "load_R_v", offset=0, count=size + 1).status_code == 400
    assert reads == ["time"]

    def chunk(offset):
        count = min(size, len(time) - offset)
        response = series(client.application.test_client(), info, "load_R_v",
                          offset=offset, count=count)
        assert response.status_code == 200 and response.cache_control.no_store
        assert response.content_length == count * 8
        return response.data

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert b"".join(pool.map(chunk, [0, size])) == volts.astype("<f8").tobytes()
    assert series(client, info, "time", offset=size, count=17).data == time[size:].tobytes()
    assert reads == ["time", "load_R_v"]


@pytest.mark.parametrize("window", [
    {"offset": 0}, {"count": 1}, {"offset": -1, "count": 1}, {"offset": 0, "count": 0},
    {"offset": 1, "count": 2}, {"offset": 2, "count": 1}, {"offset": "x", "count": 1},
    {"offset": 0, "count": 0.5}, {"offset": "", "count": ""},
])
def test_invalid_sample_range(client, tmp_path, window):
    project(tmp_path / "work/a")
    info = client.get("/api/results/data?path=a").json
    response = series(client, info, "load_R_v", **window)
    assert response.status_code == 400 and response.json["error"]


def test_cache_evicts_least_recently_used_waveform(client, tmp_path, monkeypatch, reads):
    monkeypatch.setattr(results, "_CACHE_BYTES", 32)  # time and one two-sample waveform
    project(tmp_path / "work/a")
    info = client.get("/api/results/data?path=a").json
    for key in ("load_R_v", "load_R_v", "load_R_i", "load_R_v"):
        assert series(client, info, key, offset=1, count=1).status_code == 200
    assert reads == ["time", "load_R_v", "load_R_i", "load_R_v"]


def test_replaced_result_cannot_mix_cached_chunks(client, tmp_path):
    folder = project(tmp_path / "work/a")
    old = client.get("/api/results/data?path=a").json
    assert series(client, old, "load_R_v", offset=0, count=1).data == struct.pack("<d", 2)
    replacement = project(tmp_path / "next", load_R_v=[3, 4])
    (replacement / "result.npz").replace(folder / "result.npz")
    assert series(client, old, "load_R_v", offset=1, count=1).status_code == 409
    new = client.get("/api/results/data?path=a").json
    assert series(client, new, "load_R_v", offset=1, count=1).data == struct.pack("<d", 4)


def test_series_requires_revision_and_valid_key(client, tmp_path):
    project(tmp_path / "work/a")
    info = client.get("/api/results/data?path=a").json
    assert client.get("/api/results/series?path=a&key=time").status_code == 400
    for key in ("", "time.npy", "u0", "other_v", "load_R", "../time", "load_R_v.npy"):
        response = series(client, info, key)
        assert response.status_code == 400 and response.json["error"]


def test_latest_first_and_stale_after_saving(client, tmp_path):
    assert client.get("/api/results").json == {"projects": []}
    old = project(tmp_path / "work/a")
    latest = project(tmp_path / "work/b")
    for folder in (old, latest):
        os.utime(folder / "diagram.json", (20, 20))
    os.utime(old / "result.npz", (10, 10))
    os.utime(latest / "result.npz", (30, 30))
    first, second = client.get("/api/results").json["projects"]
    assert first["path"] == "b" and first["stale"] is False
    assert second["path"] == "a" and second["stale"] is True
    assert client.get("/api/results/data?path=a").json["stale"] is True
    os.utime(old / "result.npz", (40, 40))
    updated, unchanged = client.get("/api/results").json["projects"]
    assert unchanged == first
    assert updated["path"] == "a" and updated["stale"] is False
    assert updated["revision"] != second["revision"]
    response = series(client, second, "time")
    assert response.status_code == 409 and response.json["error"]
    assert series(client, updated, "time").status_code == 200


@pytest.mark.parametrize("file", ["diagram.json", "result.npz"])
def test_rejects_updates_during_read(client, tmp_path, monkeypatch, file):
    folder = project(tmp_path / "work/a")
    info = client.get("/api/results/data?path=a").json
    get_item = np.lib.npyio.NpzFile.__getitem__

    def update_during_read(archive, key):
        values = get_item(archive, key)
        if key == "load_R_v":
            os.utime(folder / file, (10, 10))
        return values

    monkeypatch.setattr(np.lib.npyio.NpzFile, "__getitem__", update_during_read)
    response = series(client, info, "load_R_v")
    assert response.status_code == 409 and response.json["error"]


@pytest.mark.parametrize("path", ["", ".", "..", "/tmp", "a/../b", "a\\b", "a//b"])
def test_invalid_project_path(client, path):
    for response in (client.get("/api/results/data", query_string={"path": path}),
                     series(client, {"path": path, "revision": "x"}, "time")):
        assert response.status_code in (400, 404)
        assert response.json["error"]


@pytest.mark.parametrize("file", ["diagram.json", "result.npz"])
def test_missing_files_and_symlinks(client, tmp_path, file):
    outside = project(tmp_path / "outside")
    root = tmp_path / "work"
    (root / "link").symlink_to(outside, target_is_directory=True)
    inside = project(root / "a")
    info = client.get("/api/results/data?path=a").json
    (inside / file).unlink()
    assert client.get("/api/results/data?path=a").status_code == 404
    (inside / file).symlink_to(outside / file)
    assert client.get("/api/results").json["projects"] == []
    assert series(client, info, "time").status_code == 404
    for path in ("link", "a"):
        response = client.get("/api/results/data", query_string={"path": path})
        assert response.status_code == 404
        assert response.json["error"]
        assert series(client, {"path": path, "revision": "x"}, "time").status_code == 404


@pytest.mark.parametrize("file", ["diagram.json", "result.npz"])
def test_corrupt_file(client, tmp_path, file):
    folder = project(tmp_path / "work/a")
    (folder / file).write_bytes(b"invalid")
    response = client.get("/api/results/data?path=a")
    assert response.status_code == 400 and file in response.json["error"]


@pytest.mark.parametrize("changes", [
    {"time": []}, {"time": [1, 1]}, {"time": [1, 0]}, {"time": [0, np.inf]},
    {"time": None}, {"GND1_i": None},
])
def test_invalid_or_missing_samples(client, tmp_path, changes):
    project(tmp_path / "work/a", **changes)
    response = client.get("/api/results/data?path=a")
    assert response.status_code == 400
    assert "result.npz" in response.json["error"]


@pytest.mark.parametrize("invalid", [
    [1], [[1, 2]], [1, np.nan], [1j, 2j], ["1", "2"], np.array([1, 2], dtype=object),
])
def test_validates_each_signal_only_when_requested(client, tmp_path, invalid):
    project(tmp_path / "work/a", load_R_v=invalid)
    metadata = client.get("/api/results/data?path=a")
    assert metadata.status_code == 200
    assert series(client, metadata.json, "load_R_i").status_code == 200
    response = series(client, metadata.json, "load_R_v")
    assert response.status_code == 400 and "result.npz" in response.json["error"]
