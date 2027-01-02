import gzip
import json
import os
import struct
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from zipfile import ZipFile

import numpy as np
import pytest
from flask import Flask

from src.python_modelica.app import create_viewer_app
from src.python_modelica.blocks.electrical import COMPONENTS
from src.python_modelica.simulations import results, runner
from src.python_modelica.simulations.signals import physical_names, signals
from tests.support.circuits import circuit
from tests.support.models import load_model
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
    assert http.get(
        url, headers={**headers, "If-None-Match": etag}).status_code == 304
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
    response = client.get("/api/results/data",
                          query_string={"path": info["path"]})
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


def test_quaternion_signals_require_all_four_columns_per_block(client, tmp_path):
    folder = tmp_path / "work/rotation"
    folder.mkdir(parents=True)
    diagram = circuit()
    child = circuit("Spherical1", "Body1", wires=[
                    ("Spherical1.frame_b", "Body1.frame_a")])
    del child["settings"]
    diagram["blocks"].append(dict(id="stage", type="Subsystem", name="Stage", parameters={},
                                  x=0, y=0, rotation=0, diagram=child))
    (folder / "diagram.json").write_text(json.dumps(diagram))
    url = "/api/results/data?path=rotation"
    archive = folder / "result.npz"
    columns = {"time": [0, 1]}
    for block, keys in [("Stage.Spherical1", "qw qx qy qz wx wy wz"),
                        ("Stage.Body1", "x y z qw qx qy qz vx vy vz wx wy wz")]:
        columns.update({f"{block}_{k}": [1, 0] if k == "qw" else [
                       0, int(k == "qz")] for k in keys.split()})
    np.savez_compressed(archive, **columns)
    info = client.get(url).json
    orientations = [s for s in info["signals"]
                    if s["quantity"].startswith("q")]
    assert len(orientations) == 2
    assert {s["key"] for s in orientations} == {
        "Stage.Body1_q", "Stage.Spherical1_q"}
    for signal in orientations:
        key = signal["key"]
        assert signal["quantity"] == "q"
        assert signal["components"] == {
            "q" + axis: key + axis for axis in "wxyz"}
        assert series(client, info, key).status_code == 400
        for column in signal["components"].values():
            assert series(client, info, column).data == struct.pack(
                "<dd", *columns[column])
    del columns["Stage.Body1_qz"]
    np.savez_compressed(archive, **columns)
    assert client.get(url).status_code == 400


def test_subsystem_series_require_qualified_keys(client, tmp_path):
    folder = tmp_path / "work/nested"
    folder.mkdir(parents=True)
    diagram = circuit()
    child = dict(version=1, blocks=circuit("R1")["blocks"], connections=[])
    diagram["blocks"].append(dict(id="load", type="Subsystem", name="Load", parameters={},
                                  x=0, y=0, rotation=0, diagram=child))
    (folder / "diagram.json").write_text(json.dumps(diagram))
    url = "/api/results/data?path=nested"
    archive = folder / "result.npz"
    flat = dict(time=[0, 1], R1_v=[1, 2], R1_i=[0.01, 0.02])
    np.savez_compressed(archive, **flat)
    assert client.get(url).status_code == 400
    np.savez_compressed(archive, **flat, **{"Load.R1_v": [3, 4]})
    assert client.get(url).status_code == 400

    np.savez_compressed(
        archive, time=[0, 1], **{"Load.R1_v": [3, 4], "Load.R1_i": [0.03, 0.04]})
    info = client.get(url).json
    assert [s["key"] for s in info["signals"]] == ["Load.R1_v", "Load.R1_i"]
    assert series(client, info, "Load.R1_v").data == struct.pack("<dd", 3, 4)
    assert series(client, info, "R1_v").status_code == 400


def test_physical_log_matches_waveform_catalog_for_every_block():
    for kind, block in COMPONENTS.items():
        params = {p["name"]: p["default"] for p in block["parameters"]}
        columns = physical_names([(kind, "", kind, SimpleNamespace(**params))])
        shown = []
        for signal in signals([{"name": kind, "type": kind, "parameters": params}]):
            # The same symbol P also measures pressure on fluid ports.
            if (kind.endswith("Sensor") or (kind == "GenericEngine" and signal["quantity"] == "P")
                    or signal["quantity"] in ("lossPower", "power", "heatRate", "Hfuel")):
                assert block["measurements"][signal["quantity"]
                                             ] == signal["unit"]
            elif signal["unit"] == "W":
                assert signal["quantity"] in {
                    "Q_flow", "HA", "HB", "HAL", "HBL", "HAV", "HBV"}, kind
            shown.extend(signal["components"].values()
                         if "components" in signal else [signal["key"]])
        assert len(shown) == len(set(shown)) == len(columns), kind
        assert set(shown) == set(columns), kind


def test_motor_states_are_logged_independently_of_controller_reads(client, tmp_path):
    diagram = circuit("IM1", "V1", "GND1", wires=[("V1.n", "GND1.p")])
    motor, source, _ = diagram["blocks"]
    motor["initial"] = {"psiAlpha": 0.15}
    motor["controller"] = {"read": ["psiAlpha"]}
    source["controller"] = {"write": ["v"]}
    diagram["controller_code"] = "V1_v = 10 * IM1_psiAlpha"
    diagram["settings"].update(time_step=1e-4, end_time=.001)
    load_model(tmp_path / "work", diagram)
    folder = tmp_path / "work/project"
    result = runner.run(folder)
    expected = {"IM1_" + key for key in "va vb vc ia ib ic phi w tau".split()}
    internal = {
        "IM1_" + key for key in "iAlpha iBeta i0 psiAlpha psiBeta vAlpha vBeta v0 Te".split()}
    expected.update(internal)
    expected.update(("V1_v", "V1_i", "V1_V", "GND1_v", "GND1_i"))
    assert set(result.variables) == expected
    with np.load(folder / "result.npz", allow_pickle=False) as archive:
        assert set(archive.files) == {"time", *expected}
        assert archive["V1_V"][0] == pytest.approx(1.5)
        assert archive["V1_V"][-1] < archive["V1_V"][0]
        np.testing.assert_allclose(archive["V1_V"], archive["V1_v"])
    info = client.get("/api/results/data?path=project").json
    assert {s["key"] for s in info["signals"]} == expected
    assert {s["key"] for s in info["signals"] if s.get("internal")} == internal
    for key in internal:
        data = series(client, info, key)
        assert data.status_code == 200
        np.testing.assert_array_equal(np.frombuffer(
            data.data, dtype="<f8"), result.variables[key])
    assert series(client, info, "IM1_Rs").status_code == 400


def test_only_write_parameters_follow_their_blocks_physical_signals(client, tmp_path):
    folder = tmp_path / "work/controller"
    folder.mkdir(parents=True)
    diagram = circuit("SW1", "Vac1", "R1", "Rth1")
    switch, source, load, thermal = diagram["blocks"]
    switch["controller"] = {"read": ["Ron"], "write": ["control"]}
    source["controller"] = {"read": ["f"], "write": ["phase", "f"]}
    load["controller"] = {"read": ["R"]}
    thermal["controller"] = {"write": ["R"]}
    (folder / "diagram.json").write_text(json.dumps(diagram))
    np.savez_compressed(folder / "result.npz", time=[0, 1], SW1_v=[9, 0], SW1_i=[0, 1],
                        SW1_control=[0, 1], SW1_Ron=[0, 0], Vac1_v=[1, 2], Vac1_i=[0, -1],
                        Vac1_phase=[0, 1.5], Vac1_f=[20, 40], R1_v=[0, 2], R1_i=[0, 1],
                        R1_R=[2, 2], Rth1_T=[1, 2], Rth1_Q_flow=[1, 1], Rth1_R=[1, 2])
    info = client.get("/api/results/data?path=controller").json
    assert [s["key"] for s in info["signals"]] == [
        "SW1_v", "SW1_i", "SW1_control", "Vac1_v", "Vac1_i", "Vac1_phase", "Vac1_f",
        "R1_v", "R1_i", "Rth1_T", "Rth1_Q_flow", "Rth1_R",
    ]
    assert [(s["quantity"], s["unit"]) for s in info["signals"] if s.get("parameter")] == [
        ("control", ""), ("phase", "rad"), ("f", "Hz"), ("R", "K/W"),
    ]
    assert series(client, info, "SW1_control").data == struct.pack("<dd", 0, 1)
    assert series(client, info, "Vac1_phase", offset=1,
                  count=1).data == struct.pack("<d", 1.5)
    for key in ("SW1_Ron", "R1_R"):
        assert series(client, info, key).status_code == 400


@pytest.mark.parametrize("name, alias, unit", [("V1", "v", "V"), ("I1", "i", "A")])
def test_source_write_alias_requires_its_own_parameter_series(client, tmp_path, name, alias, unit):
    folder = tmp_path / "work/source"
    folder.mkdir(parents=True)
    diagram = circuit(name)
    diagram["blocks"][0]["controller"] = {"write": [alias]}
    (folder / "diagram.json").write_text(json.dumps(diagram))
    url = "/api/results/data?path=source"
    archive = folder / "result.npz"
    physical = {f"{name}_v": [1, 2], f"{name}_i": [3, 4]}
    np.savez_compressed(archive, time=[0, 1], **physical)
    assert client.get(url).status_code == 400
    key = f"{name}_{alias.upper()}"
    np.savez_compressed(archive, time=[0, 1], **physical, **{key: [5, 6]})
    info = client.get(url).json
    voltage, current, target = info["signals"]
    assert [voltage["key"], current["key"]] == list(physical)
    assert target == {"key": key, "type": diagram["blocks"][0]["type"], "block": name,
                      "quantity": alias.upper(), "unit": unit, "parameter": True}
    assert series(client, info, key).data == struct.pack("<dd", 5, 6)


def test_thermal_and_mixed_signals_follow_component_ports(client, tmp_path):
    folder = tmp_path / "work/thermal"
    folder.mkdir(parents=True)
    diagram = circuit("Mass1", "Rth1", "Rheat1", "Motor1")
    (folder / "diagram.json").write_text(json.dumps(diagram))
    np.savez_compressed(folder / "result.npz", time=[0, 1], Mass1_T=[293, 294], Mass1_Q_flow=[4, 5],
                        Rth1_T=[2, 3], Rth1_Q_flow=[2, 3], Rheat1_v=[2, 3], Rheat1_i=[2, 3],
                        Rheat1_T=[293, 294], Rheat1_Q_flow=[-4, -9], Mass1_v=[0, 0],
                        Motor1_v=[1, 1], Motor1_i=[0, 0.1], Motor1_phi=[0, 0.01],
                        Motor1_w=[0, 0.05], Motor1_tau=[0, 0])
    info = client.get("/api/results/data?path=thermal").json
    assert [(s["key"], s["quantity"], s["unit"]) for s in info["signals"]] == [
        ("Mass1_T", "T", "K"), ("Mass1_Q_flow", "Q_flow", "W"),
        ("Rth1_T", "T", "K"), ("Rth1_Q_flow", "Q_flow", "W"),
        ("Rheat1_v", "v", "V"), ("Rheat1_i", "i", "A"),
        ("Rheat1_T", "T", "K"), ("Rheat1_Q_flow", "Q_flow", "W"),
        ("Motor1_v", "v", "V"), ("Motor1_i",
                                 "i", "A"), ("Motor1_phi", "phi", "rad"),
        ("Motor1_w", "w", "rad/s"), ("Motor1_tau", "tau", "N·m"),
    ]
    assert [s["key"] for s in info["signals"] if s.get("difference")] == [
        "Rth1_T", "Motor1_phi", "Motor1_w",
    ]
    assert series(client, info, "Rheat1_Q_flow").data == struct.pack(
        "<dd", -4, -9)
    assert series(client, info, "Mass1_v").status_code == 400


def test_liquid_ports_report_individual_pressures_and_flows_with_relative_shaft_motion(client, tmp_path):
    folder = tmp_path / "work/lift"
    folder.mkdir(parents=True)
    (folder / "diagram.json").write_text(json.dumps(circuit("Cylinder1", "Pump1")))
    ports = {"pA": "Pa", "qA": "m³/s", "pB": "Pa", "qB": "m³/s"}
    expected = {
        **{f"Cylinder1_{key}": unit for key, unit in ports.items()},
        "Cylinder1_s": "m", "Cylinder1_v": "m/s", "Cylinder1_f": "N",
        **{f"Pump1_{key}": unit for key, unit in ports.items()},
        "Pump1_phi": "rad", "Pump1_w": "rad/s", "Pump1_tau": "N·m",
    }
    np.savez_compressed(folder / "result.npz",
                        time=[0, 1], **dict.fromkeys(expected, [-1, 1]))
    info = client.get("/api/results/data?path=lift").json
    assert len(info["signals"]) == len(expected)
    assert {s["key"]: s["unit"] for s in info["signals"]} == expected
    assert {s["key"] for s in info["signals"] if s.get("difference")} == {
        "Cylinder1_s", "Cylinder1_v", "Pump1_phi", "Pump1_w",
    }
    assert series(client, info, "Cylinder1_qB").data == struct.pack(
        "<dd", -1, 1)


@pytest.mark.parametrize("absolute,relative,quantities", [
    (("M1", "Ref1", "Free1"), ("Spring1", "Damp1", "Inerter1", "Stop1", "Fric1", "F1", "Vel1"),
     {"s": "m", "v": "m/s", "f": "N"}),
    (("J1", "RRef1", "RFree1"), ("RSpring1", "RDamp1", "RInerter1", "RStop1", "RFric1", "Torque1", "Omega1"),
     {"phi": "rad", "w": "rad/s", "tau": "N·m"}),
])
def test_mechanical_signals_and_relative_motion(client, tmp_path, absolute, relative, quantities):
    folder = tmp_path / "work/motion"
    folder.mkdir(parents=True)
    names = (*absolute, *relative)
    (folder / "diagram.json").write_text(json.dumps(circuit(*names)))
    expected = {f"{name}_{q}": unit for name in names for q,
                unit in quantities.items()}
    np.savez_compressed(folder / "result.npz",
                        time=[0, 1], **dict.fromkeys(expected, [-1, 1]))
    info = client.get("/api/results/data?path=motion").json
    assert {s["key"]: s["unit"] for s in info["signals"]} == expected
    for s in info["signals"]:
        assert bool(s.get("difference")) == (
            s["block"] in relative and s["quantity"] not in ("f", "tau"))
    assert series(client, info, next(iter(expected))
                  ).data == struct.pack("<dd", -1, 1)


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
    assert series(client, info, "load_R_v", offset=0,
                  count=size + 1).status_code == 400
    assert reads == ["time"]

    def chunk(offset):
        count = min(size, len(time) - offset)
        response = series(client.application.test_client(), info, "load_R_v",
                          offset=offset, count=count)
        assert response.status_code == 200 and response.cache_control.no_store
        assert response.content_length == count * 8
        return response.data

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert b"".join(pool.map(chunk, [0, size])) == volts.astype(
            "<f8").tobytes()
    assert series(client, info, "time", offset=size,
                  count=17).data == time[size:].tobytes()
    assert reads == ["time", "load_R_v"]


def test_controller_log_discovery_and_chunked_read(client, tmp_path, reads):
    time = np.arange(results.CHUNK_SAMPLES + 2, dtype=float)
    key = "controller_log:current.目標値"
    gain = "controller_log:gain"
    folder = project(tmp_path / "work/a", time=time, load_R_v=time, load_R_i=time, GND1_v=time, GND1_i=time,
                     **{key: time.astype(">i4"), gain: time.astype("f4")})
    (folder / "controller.py").write_text("raise AssertionError('must not load controller code')")
    info = client.get("/api/results/data?path=a").json
    assert info["signals"][4:] == [
        {"key": key, "type": "ControllerLog", "block": "controller_log",
            "quantity": "current.目標値", "unit": ""},
        {"key": gain, "type": "ControllerLog",
            "block": "controller_log", "quantity": "gain", "unit": ""},
    ]
    assert reads == ["time"]
    assert series(client, info, key).status_code == 400
    assert series(client, info, key, offset=0,
                  count=2).data == struct.pack("<dd", 0, 1)
    assert series(client, info, key, offset=len(time) - 2,
                  count=2).data == time[-2:].astype("<f8").tobytes()
    assert reads == ["time", key]

    replacement = project(tmp_path / "new", **{gain: [3, 4]})
    (replacement / "result.npz").replace(folder / "result.npz")
    assert series(client, info, key, offset=1, count=1).status_code == 409
    current = client.get("/api/results/data?path=a").json
    assert current["signals"] == info["signals"][:4] + info["signals"][5:]
    assert series(client, current, key).status_code == 400
    assert series(client, current, gain).data == struct.pack("<dd", 3, 4)


def test_invalid_controller_log_members_do_not_hide_waveforms(client, tmp_path):
    invalid = {
        "controller_log:": [1, 2], "controller_log:../time": [1, 2], "other": [1, 2],
        "controller_log:short": [1], "controller_log:scalar": 1, "controller_log:stack": [[1], [2]],
        "controller_log:text": ["a", "b"], "controller_log:boolean": [True, False],
        "controller_log:complex": [1j, 2j], "controller_log:object": np.array([1, 2], dtype=object),
    }
    valid = "controller_log:指令 [m%2Fs]"
    folder = project(tmp_path / "work/a", **invalid, **{valid: [0, 10]})
    with ZipFile(folder / "result.npz", "a") as archive:
        archive.writestr("controller_log:broken.npy", b"invalid header")
    info = client.get("/api/results/data?path=a").json
    assert [s["key"] for s in info["signals"]] == [
        "load_R_v", "load_R_i", "GND1_v", "GND1_i", valid]
    assert info["signals"][-1]["quantity"] == "指令 [m/s]"
    assert series(client, info, "load_R_v").data == struct.pack("<dd", 2, -1)
    assert series(client, info, valid).data == struct.pack("<dd", 0, 10)
    for key in (*invalid, valid + ".npy", "controller_log:missing", "controller_log:broken"):
        assert series(client, info, key).status_code == 400


def test_controller_log_in_phasor_archive_is_a_sampled_waveform(client, tmp_path):
    key = "controller_log:output_power"
    project(tmp_path / "work/a", time=[0, .005], frequency=50., load_R_v=2 + 1j, load_R_i=1 + .5j,
            GND1_v=0j, GND1_i=0j, **{key: [3, 4]})
    info = client.get("/api/results/data?path=a").json
    assert info["frequency"] == 50
    assert info["signals"][0]["phasor"] == results.polar(2 + 1j)
    assert info["signals"][-1] == {
        "key": key, "type": "ControllerLog", "block": "controller_log", "quantity": "output_power", "unit": "",
    }
    np.testing.assert_allclose(np.frombuffer(
        series(client, info, "load_R_v").data, dtype="<f8"), [1, 2])
    assert series(client, info, key).data == struct.pack("<dd", 3, 4)


@pytest.mark.parametrize("window", [
    {"offset": 0}, {"count": 1}, {"offset": -1,
                                  "count": 1}, {"offset": 0, "count": 0},
    {"offset": 1, "count": 2}, {"offset": 2, "count": 1}, {
        "offset": "x", "count": 1},
    {"offset": 0, "count": 0.5}, {"offset": "", "count": ""},
])
def test_invalid_sample_range(client, tmp_path, window):
    project(tmp_path / "work/a")
    info = client.get("/api/results/data?path=a").json
    response = series(client, info, "load_R_v", **window)
    assert response.status_code == 400 and response.json["error"]


def test_cache_evicts_least_recently_used_waveform(client, tmp_path, monkeypatch, reads):
    # time and one two-sample waveform
    monkeypatch.setattr(results, "_CACHE_BYTES", 32)
    project(tmp_path / "work/a")
    info = client.get("/api/results/data?path=a").json
    for key in ("load_R_v", "load_R_v", "load_R_i", "load_R_v"):
        assert series(client, info, key, offset=1, count=1).status_code == 200
    assert reads == ["time", "load_R_v", "load_R_i", "load_R_v"]


def test_replaced_result_cannot_mix_cached_chunks(client, tmp_path):
    folder = project(tmp_path / "work/a")
    old = client.get("/api/results/data?path=a").json
    assert series(client, old, "load_R_v", offset=0,
                  count=1).data == struct.pack("<d", 2)
    replacement = project(tmp_path / "next", load_R_v=[3, 4])
    (replacement / "result.npz").replace(folder / "result.npz")
    assert series(client, old, "load_R_v", offset=1,
                  count=1).status_code == 409
    new = client.get("/api/results/data?path=a").json
    assert series(client, new, "load_R_v", offset=1,
                  count=1).data == struct.pack("<d", 4)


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

    monkeypatch.setattr(np.lib.npyio.NpzFile,
                        "__getitem__", update_during_read)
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
        assert series(
            client, {"path": path, "revision": "x"}, "time").status_code == 404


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
    [1], [[1, 2]], [1, np.nan], [1j, 2j], [
        "1", "2"], np.array([1, 2], dtype=object),
])
def test_validates_each_signal_only_when_requested(client, tmp_path, invalid):
    project(tmp_path / "work/a", load_R_v=invalid)
    metadata = client.get("/api/results/data?path=a")
    assert metadata.status_code == 200
    assert series(client, metadata.json, "load_R_i").status_code == 200
    response = series(client, metadata.json, "load_R_v")
    assert response.status_code == 400 and "result.npz" in response.json["error"]


def test_waveform_settings_leave_model_and_logs_current(client, tmp_path):
    store = results.ProjectStore(tmp_path / "work")
    saved = store.create("", "views", circuit("R1"))
    folder = store.root / "views"
    np.savez(folder / "result.npz",
             time=[0., 1.], R1_i=[1., 2.], R1_v=[2., 4.])
    signature = runner.project_signature(folder)
    before = {file.name: file.stat().st_mtime_ns for file in folder.iterdir()}
    metadata = client.get("/api/results/data?path=views").json
    assert "waveforms" not in metadata and not metadata["stale"]

    trace = dict(key="R1_i", label="電流", color="#cc2244",
                 dash="dot", marker="circle")
    selected = [dict(key="R1_i", traces=[trace])]
    settings = dict(phasors=False, active=3, sheets=[
        dict(index=1, x="time", layout="individual", selected=[]),
        dict(index=3, name="負荷電流 [A]", x="time",
             layout="stack", selected=selected),
    ])
    response = client.put("/api/results/waveforms",
                          json=dict(path="views", waveforms=settings))
    assert response.status_code == 204
    assert store.load("views") == {
        **saved, "diagram": dict(saved["diagram"], waveforms=settings)}
    assert before == {file.name: file.stat(
    ).st_mtime_ns for file in folder.iterdir()}
    assert runner.project_signature(folder) == signature
    assert client.get(
        "/api/results/data?path=views").json == dict(metadata, waveforms=settings)
    assert series(client, metadata, "R1_i").status_code == 200

    # An older editor can still save or copy the project without losing the viewer's changes.
    copied = store.create("", "copy", saved["diagram"], source_path="views")
    assert copied["diagram"]["waveforms"] == settings and not (
        store.root / "copy/result.npz").exists()
    updated = dict(settings, sheets=[dict(
        index=3, x="time", layout="side", selected=[])])
    edited = store.save(**saved, waveforms=updated)
    assert edited["revision"] == saved["revision"]
    assert client.get(
        "/api/results/data?path=views").json == dict(metadata, waveforms=updated)
    assert store.save(**saved)["diagram"]["waveforms"] == updated
    assert store.load("copy")["diagram"]["waveforms"] == settings


def test_invalid_waveform_settings_do_not_change_file(client, tmp_path):
    file = project(tmp_path / "work" / "waves") / "diagram.json"
    before = file.read_bytes()
    trace = dict(key="load_R_v", label="V", color=0, dash="solid", marker="")
    signal = dict(key="load_R_v", traces=[trace])
    sheet = dict(index=1, x="time", layout="individual", selected=[signal])
    settings = dict(active=1, phasors=False, sheets=[sheet])
    invalid = [None, [], dict(settings, active=2), dict(settings, phasors=1), dict(settings, sheets=[]),
               dict(settings, sheets=[sheet, sheet]), dict(settings, extra=[])]
    for change in (dict(index=True), dict(layout="unknown"), dict(x=None), dict(selected=[signal, signal]),
                   dict(name=None), dict(name=1), dict(
                       name=""), dict(name="　 "), dict(name="A\nB"),
                   dict(name="A\r"), dict(name="A", unknown=True),
                   dict(selected=[dict(signal, traces=[])]), dict(selected=[dict(signal, traces=[trace, trace])])):
        invalid.append(dict(settings, sheets=[dict(sheet, **change)]))
    for change in (dict(key=[]), dict(color=True), dict(color=8), dict(color="red"), dict(dash="none"),
                   dict(marker={}), dict(label=1)):
        bad_signal = dict(signal, traces=[dict(trace, **change)])
        invalid.append(
            dict(settings, sheets=[dict(sheet, selected=[bad_signal])]))
    for waveforms in invalid:
        assert client.put("/api/results/waveforms",
                          json=dict(path="waves", waveforms=waveforms)).status_code == 400
    assert file.read_bytes() == before
