"""Read saved simulation results without importing the project's Python files."""

import math
import stat
from collections import OrderedDict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from threading import Lock
from zipfile import BadZipFile
from zlib import error as CompressionError

import numpy as np
from flask import Blueprint, Response, request

from ..blocks import liquid, thermal_liquid, two_phase
from ..blocks.electrical import (
    AC_MOTOR_MEASUREMENTS, AC_MOTOR_STATES, COMPONENTS, THREE_PHASE_ROUTING, VARIABLE_UNITS,
    THYRISTOR_SIGNALS, TRANSFORMER_SIGNALS, electrical_model, physical_blocks, write_parameter,
)
from ..blocks.multibody import QUATERNION, VARIABLES, signal_keys
from ..editor import EditorBridge, event_response
from ..i18n import tr
from ..libraries import library_files
from ..meshes import mesh_blocks, mesh_file
from ..projects import ProjectStore, RevisionConflict, _load
from .phasors import instantaneous, polar

CHUNK_SAMPLES = 65_536  # 512 KiB of Float64 data
_CACHE_BYTES = 256 * 1024 * 1024
_CACHE_ENTRIES = 256


def _diagram_version(folder):
    """Track the files contributing to the model, including nested libraries."""
    def version(file):
        info = file.lstat()
        if not stat.S_ISREG(info.st_mode):
            raise FileNotFoundError(file)
        return info.st_mtime_ns, info.st_ino, info.st_size

    return (version(folder / "diagram.json"), *(version(file) for file in library_files(folder)))


@lru_cache(maxsize=256)
def _model_info(folder, file_version):
    # A view-only save replaces diagram.json but leaves signal data valid.
    # Recompute the model revision only when the file itself changes.
    saved = _load(folder, "")
    return saved["revision"], tuple(sorted({b["mesh"] for b in mesh_blocks(saved["diagram"])}))


def _metadata(path, folder):
    result = (folder / "result.npz").lstat()
    if not stat.S_ISREG(result.st_mode):
        raise FileNotFoundError
    version = _diagram_version(folder)
    updated = max(version)[0]
    model, meshes = _model_info(folder, version)
    for name in meshes:
        updated = max(updated, mesh_file(folder, name).stat().st_mtime_ns)
    return result.st_mtime_ns, {
        "path": path,
        "revision": f"{result.st_mtime_ns}-{result.st_ino}-{result.st_size}-{updated}-{model}",
        "stale": updated > result.st_mtime_ns,
    }


def _series(archive, key, length=None):
    values = archive[key]
    if (not isinstance(values, np.ndarray) or values.dtype.kind not in "iuf"
            or values.ndim != 1 or not values.size
            or (length is not None and values.size != length)):
        raise ValueError
    values = values.astype("<f8", copy=False)
    if not np.isfinite(values).all():
        raise ValueError
    return values


@dataclass
class _Member:
    values: np.ndarray
    frequency: float | None = None
    phasors: dict[str, complex] | None = None

    @property
    def nbytes(self):
        return self.values.nbytes + (16 * len(self.phasors) if self.phasors else 0)


def _scalar(archive, key, kinds):
    value = archive[key]
    if (not isinstance(value, np.ndarray) or value.ndim != 0
            or value.dtype.kind not in kinds or not np.isfinite(value)):
        raise ValueError
    return value.item()


def _read_archive(file, keys, key, length):
    try:
        archive = np.load(file, allow_pickle=False)
        if not isinstance(archive, np.lib.npyio.NpzFile):
            raise ValueError
        with archive:
            # Check all expected keys without decompressing the signal arrays.
            if not keys.issubset(archive.files):
                raise KeyError
            values = _series(archive, key, length)
            if key == "time" and np.any(values[1:] <= values[:-1]):
                raise ValueError
            # Cache the small complex scalars with the observation grid. A wave
            # request then needs only the samples in the requested time slice.
            if key == "time" and "frequency" in archive.files:
                frequency = float(_scalar(archive, "frequency", "iuf"))
                peaks = {k: complex(_scalar(archive, k, "c")) for k in keys}
                if (not math.isfinite(frequency) or frequency <= 0
                        or not all(math.isfinite(abs(z)) for z in peaks.values())):
                    raise ValueError
                return _Member(values, frequency, peaks)
            return _Member(values)
    except KeyError as error:
        raise ValueError(tr("server.resultSignals")) from error
    except (ValueError, TypeError, EOFError, BadZipFile, CompressionError,
            OverflowError, RuntimeError) as error:
        raise ValueError(tr("server.resultFormat")) from error


class _SeriesCache:
    """Keep only recently requested, validated NPZ members in this viewer."""

    def __init__(self):
        self._arrays = OrderedDict()
        self._bytes = 0
        self._lock = Lock()

    def get(self, file, revision, keys, key, length=None):
        return self.read(file, revision, keys, key, length).values

    def read(self, file, revision, keys, key, length=None):
        token = (file, revision, key)
        # Also serialize cache misses so simultaneous chunks inflate a member once.
        with self._lock:
            if token in self._arrays:
                self._arrays.move_to_end(token)
                return self._arrays[token]
            member = _read_archive(file, keys, key, length)
            member.values.flags.writeable = False
            if member.nbytes <= _CACHE_BYTES:
                while (self._bytes + member.nbytes > _CACHE_BYTES
                       or len(self._arrays) >= _CACHE_ENTRIES):
                    _, evicted = self._arrays.popitem(last=False)
                    self._bytes -= evicted.nbytes
                self._arrays[token] = member
                self._bytes += member.nbytes
            return member


def _sample_slice(samples):
    if "offset" not in request.args and "count" not in request.args:
        if samples > CHUNK_SAMPLES:
            raise ValueError(tr("server.resultChunk"))
        return slice(None)
    offset = request.args.get("offset", type=int)
    count = request.args.get("count", type=int)
    if (offset is None or count is None or offset < 0 or not 0 < count <= CHUNK_SAMPLES
            or offset + count > samples):
        raise ValueError(tr("server.resultRange"))
    return slice(offset, offset + count)


def _signals(blocks):
    for block in blocks:
        name, kind = block["name"], block["type"]
        if kind in THREE_PHASE_ROUTING:
            continue
        component = COMPONENTS[kind]
        domains = tuple(component["pinDomains"].values())
        # The name v denotes voltage or velocity, depending on the terminals.
        # Keep each domain of a multi-domain component once, in pin order.
        for domain in dict.fromkeys(domains):
            relative = domain != "electrical" and domains.count(domain) == 2 and kind not in ("Mass", "Inertia")
            units = VARIABLES.get(kind, VARIABLE_UNITS[domain])
            if domains[0] in (two_phase.DOMAIN, thermal_liquid.DOMAIN):
                if domain == domains[0]:
                    units = (two_phase if domain == two_phase.DOMAIN else thermal_liquid).SIGNALS[kind]
                    relative = False
                elif kind not in thermal_liquid.FLANGES:
                    continue  # The tank already includes its thermal port's heat flow.
            elif kind in liquid.SIGNALS:
                # The catalog includes every hydraulic port and the optional
                # mechanical pair. Only motion is relative to the other flange.
                if domain != domains[0]:
                    continue
                units = liquid.SIGNALS[kind]
                relative = kind in liquid.FLANGES
            elif kind == "PropellerForce":
                if domain == "multibody":
                    units = component["measurements"]
                    relative = False  # Diameter, thrust and drag are not differences.
            elif "measurements" in component:
                if domain != domains[0]:
                    continue  # The single neutral pin has no independent branch.
                units = component["measurements"] | {
                    key: "A" if key.startswith("i") else "V" for key in component["initial"]
                }
            elif kind == "Comparator":
                units = {**units, "vIn": "V", "iDivider": "A"}
            elif kind == "Transformer":
                units = TRANSFORMER_SIGNALS
            elif domain == "electrical" and electrical_model(kind) == "Thyristor":
                units = THYRISTOR_SIGNALS
            elif kind in AC_MOTOR_STATES:
                if domain == "electrical" and "threePhase" in domains:  # No separate neutral branch.
                    continue
                if domain in ("threePhase", "electrical"):
                    units = AC_MOTOR_STATES[kind] | AC_MOTOR_MEASUREMENTS[kind]
            for quantity in signal_keys(units):
                if domain == "multibody" and quantity == "q":
                    yield {"key": f"{name}_q", "block": name, "type": kind,
                           "quantity": "q", "unit": "",
                           "components": {k: f"{name}_{k}" for k in QUATERNION}}
                    continue
                unit = units[quantity]
                signal = {"key": f"{name}_{quantity}", "block": name, "type": kind,
                          "quantity": quantity, "unit": unit}
                if relative and (quantity in ("T", "s", "v", "phi", "w")
                                 or (domain == "multibody" and unit and kind != "ContactForce")):
                    signal["difference"] = True
                yield signal
        for key in block.get("controller", {}).get("write", []):
            quantity = write_parameter(kind, key)
            unit = next(p["unit"] for p in component["parameters"] if p["name"] == quantity)
            yield {"key": f"{name}_{quantity}", "block": name, "type": kind,
                   "quantity": quantity, "unit": unit, "parameter": True}


def _payload(cache, folder, revision, blocks, key):
    signals = list(_signals(blocks))
    keys = {k for s in signals for k in (s["components"].values() if "components" in s else (s["key"],))}
    if key not in (None, "time") and key not in keys:
        raise ValueError(tr("server.resultSignal"))
    file = folder / "result.npz"
    grid = cache.read(file, revision, keys, "time")
    time = grid.values
    if key is None:
        data = {"samples": len(time), "start": float(time[0]), "end": float(time[-1]),
                "chunkSamples": CHUNK_SAMPLES, "signals": signals}
        if grid.phasors is not None:
            data["frequency"] = grid.frequency
            for signal in signals:
                if signal["key"] not in grid.phasors:
                    raise ValueError(tr("server.resultSignals"))
                signal["phasor"] = polar(grid.phasors[signal["key"]])
        return data
    region = _sample_slice(len(time))
    if grid.phasors is not None and key != "time":
        values = instantaneous(time[region], grid.frequency, grid.phasors[key])
        return values.astype("<f8", copy=False).tobytes()
    values = time if key == "time" else cache.get(file, revision, keys, key, len(time))
    return values[region].tobytes()


def create_results_blueprint(root: Path | ProjectStore, bridge: EditorBridge | None = None) -> Blueprint:
    store = root if isinstance(root, ProjectStore) else ProjectStore(root)
    cache = _SeriesCache()
    api = Blueprint("results", __name__, url_prefix="/api")

    @api.get("/results/events")
    def events():
        if bridge is None:
            return "", 204  # A standalone viewer has no editor to subscribe to.
        return event_response(bridge.result_stream(request.headers.get("Last-Event-ID")))

    @api.get("/results/editor")
    def editor_result():
        reply = bridge.current_project() if bridge else None
        info = {"path": None, "result": None, "dirty": False, "running": False}
        if not reply:
            return info
        info.update(dirty=reply["dirty"], running=reply["running"])
        path = reply["path"]
        if not path:
            return info
        # Use the same path permissions as the editor, including native selections.
        try:
            store.load(path)
        except (OSError, ValueError):
            return info
        info["path"] = path
        try:
            _metadata(path, store._directory(path))
        except FileNotFoundError:
            return info
        info["result"] = f"{path}/result.npz"
        return info

    @api.get("/results")
    def projects():
        entries = []
        for path, folder in store.result_folders():
            try:
                entries.append(_metadata(path, folder))
            except (OSError, ValueError):
                # Ignore incomplete projects and temporary files during publication.
                continue
        entries.sort(key=lambda item: (-item[0], item[1]["path"]))
        return {"projects": [item for _, item in entries]}

    def read_result(key=None, revision=None):
        path = request.args.get("path")
        if not path:
            raise ValueError(tr("server.chooseProject"))
        folder = store._directory(path)
        _, info = _metadata(path, folder)
        if revision is not None and revision != info["revision"]:
            raise RevisionConflict
        try:
            blocks = physical_blocks(store.load(path)["diagram"])
            payload = _payload(cache, folder, info["revision"], blocks, key)
        finally:
            # The editor can replace either file while we are reading the other.
            try:
                _, current = _metadata(path, folder)
            except FileNotFoundError as error:
                raise RevisionConflict from error
            if info["revision"] != current["revision"]:
                raise RevisionConflict
        if key is None:
            return info | payload
        return Response(payload, mimetype="application/octet-stream")

    @api.get("/results/data")
    def data():
        return read_result()

    @api.get("/results/series")
    def series():
        key = request.args.get("key")
        revision = request.args.get("revision")
        if not key or not revision:
            raise ValueError(tr("server.resultArgs"))
        return read_result(key, revision)

    @api.after_request
    def no_cache(response):
        response.cache_control.no_store = True
        return response

    @api.errorhandler(ValueError)
    def invalid(error):
        return {"error": str(error)}, 400

    @api.errorhandler(RevisionConflict)
    def changed(error):
        return {"error": tr("server.resultChanged")}, 409

    @api.errorhandler(OSError)
    def unavailable(error):
        if isinstance(error, FileNotFoundError):
            return {"error": tr("server.resultFiles")}, 404
        if isinstance(error, PermissionError):
            return {"error": tr("server.resultPermission")}, 403
        return {"error": tr("server.resultRead")}, 500

    return api
