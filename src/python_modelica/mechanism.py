"""3D previews and playback with a project-specific camera view."""

from functools import lru_cache
import gzip
import hashlib
from urllib.parse import urlencode

from flask import Blueprint, Response, request
import numpy as np

from .blocks import gas
from .blocks.electrical import physical_blocks
from .blocks.multibody import (
    INTERFACES, JOINT_COEFFICIENTS, LOAD_FIELDS, POSE, SHAPES, gas_frame_part, interface_joint, quaternion,
)
from .blocks.physical import mechanical_plan, physical_parts
from .editor import EditorBridge, TabChannel, event_response
from .i18n import tr
from .meshes import load_mesh, mesh_blocks, mesh_file, mesh_version, project_meshes, viewer_vertices
from .projects import ProjectStore
from .validation import validate_camera
from .simulations.contact import contact_shapes
from .simulations.multibody import MultibodySystem
from .simulations.results import CHUNK_SAMPLES, _diagram_version, _metadata, _SeriesCache
from .simulations.settings import DEFAULT_GRAVITY
from .simulations.spatial import _rotation
from .simulations.wing import wing_force

# These sources report the resulting world force even without a controller.
_COMPUTED_FORCES = {"FixedWingForce", *gas.FRAME_INPUTS}
_SOURCE_FIELDS = LOAD_FIELDS | dict.fromkeys(_COMPUTED_FORCES, LOAD_FIELDS["WorldForce"])


def _proxies(spatial, bodies, poses):
    """Reference each contacting body once, and locate fixed planes in world space."""
    nodes = {node for part in spatial if part["type"] == "ContactForce"
             for node in part["pins"].values()}
    if not nodes:
        return []
    shapes = contact_shapes(spatial)
    names, planes = set(), []
    for node in sorted(nodes):
        for shape in shapes.get(node, ()):
            if shape.body is not None:
                names.add(shape.body)
            elif node in poses:
                pose = poses[node]
                planes.append(dict(body=None, center=pose.position.tolist(),
                                   axes=_rotation(pose.quaternion).T.tolist()))
    points = {p["name"]: p["mesh_points"] for p in spatial if "mesh_points" in p}
    return [dict(body=i, points=points[b["name"]]) if b["name"] in points else dict(body=i)
            for i, b in enumerate(bodies) if b["name"] in names] + planes


def _scene(path, revision):
    return dict(path=path, revision=revision, bodies=[], joints=[], sources=[], time=[],
                frames=[], jointFrames=[], sourceFrames=[], sourceVectors=[])


def _preview(data, diagram, meshes):
    # Only use validated data. Never import or execute a project's Python files here.
    parts, nodes = physical_parts(diagram, meshes=meshes)
    if any(p["type"] in INTERFACES for p in parts):
        # A parallel velocity source or inertia can own the independent coordinate.
        mechanical, motions = mechanical_plan(parts, nodes)
        positions = {None: 0.}
        for node, base, motion, sign in motions:
            offset = sign * motion["initial"][motion["position"]] if motion else 0.
            positions[node] = positions[base] + offset
        for part in mechanical:
            if part["type"] in INTERFACES:
                pins = part["pins"]
                part["initial"][part["position"]] = positions[pins["p"]] - positions[pins["n"]]
    spatial = []
    for part in parts:
        if part["type"] in INTERFACES:
            spatial.append(interface_joint(part))
        elif part["type"] in gas.FRAME_INPUTS:
            spatial.append(gas_frame_part(part["name"], part["type"], part["parameters"], part["pins"]))
        elif part["domain"] == "multibody":
            spatial.append(part)
    if not spatial:
        return None
    # Keep hidden bodies in the same order as their pose tracks and contact proxies.
    hidden = {b["name"] for b in physical_blocks(diagram) if not b.get("visible", True)}
    try:
        gravity = diagram["settings"].get("gravity", DEFAULT_GRAVITY)
        system = MultibodySystem(spatial, gravity, preview=True)
        poses = system.motions(system.state.y)
    except ValueError:
        # While wiring an incomplete joint, still show the bodies' own initial poses.
        system = None
        poses = {}
    for part in spatial:
        name, kind, p = part["name"], part["type"], part["parameters"]
        if poses and (kind in JOINT_COEFFICIENTS or kind in _SOURCE_FIELDS):
            pose = poses[part["pins"]["frame_b"]]
            item = dict(name=name, type=part.get("interface", kind), position=pose.position.tolist(),
                        quaternion=pose.quaternion.tolist())
            if kind in _SOURCE_FIELDS:
                # Loads are resolved in world coordinates even on a rotating frame.
                if kind == "FixedWingForce":
                    item["vector"] = list(wing_force(p, pose, system.state.y[system.state.split:])[-3:])
                elif kind in gas.FRAME_INPUTS:
                    # The gas network determines the load during the solve.
                    item["vector"] = system.gas_forces[name].tolist()
                else:
                    item["vector"] = [p[key] for key in _SOURCE_FIELDS[kind]]
                data["sources"].append(item)
            else:
                data["joints"].append(item)
        if kind != "Body":
            continue
        pose = poses.get(part["pins"]["frame_a"])
        if pose is None:
            position = [part["initial"][k] for k in POSE[:3]]
            orientation = quaternion(part["initial"], name)
        else:
            position, orientation = pose.position.tolist(), pose.quaternion.tolist()
        data["bodies"].append({
            "name": name, "shape": SHAPES[p["shape"]],
            "visible": name not in hidden,
            "size": [p["length" + axis] for axis in "XYZ"],
            "color": [int(p[key]) for key in ("red", "green", "blue")],
            "position": position, "quaternion": orientation,
        })
        if "mesh" in part:
            model = meshes[part["mesh"]]
            query = urlencode({"path": data["path"], "file": part["mesh"], "v": model.version})
            data["bodies"][-1].update(centerOffset=model.center, mesh="/api/mechanism/mesh?" + query)
    proxies = _proxies(spatial, data["bodies"], poses)
    if proxies:
        data["proxies"] = proxies
    return system


def _frame_tracks(system, parts, bodies, columns, count):
    """Locate joint and load frames even when traversing in reverse or closing a loop."""
    by_name = {j.name: j.b for j in system.order + system.cuts}
    by_name.update((p["name"], node) for node, frame in system.frames.items() for p in frame.sources)
    by_name.update((p["name"], p["pins"]["frame_b"]) for p in system.wings)
    nodes = [by_name[part["name"]] for part in parts]
    # A part sharing its frame with a body already has an exact pose track.
    if all(system.frames[node].bodies for node in nodes):
        return [bodies[system.frames[node].bodies[0]["name"]] for node in nodes]

    # Recover intermediate frames from recorded generalized coordinates using
    # the solver's forward kinematics. Velocities do not affect frame poses.
    state = system.state
    samples = np.zeros((count, len(state.y)))
    for node, (coords, _) in state.bases.items():
        samples[:, coords] = bodies[system.frames[node].bodies[0]["name"]]
    for joint in system.order:
        if joint.qkeys:
            samples[:, joint.coordinates] = columns(joint.name, joint.qkeys)
    tracks = np.empty((len(nodes), count, len(POSE)))
    for i, y in enumerate(samples):
        poses = system.motions(y)
        for track, node in zip(tracks, nodes, strict=True):
            pose = poses[node]
            track[i] = (*pose.position, *pose.quaternion)
    return tracks


def _playback(data, system, diagram, file, result, cache, *, binary=False):
    bodies, joints, sources = data["bodies"], data["joints"], data["sources"]
    recorded = {b["name"]: b.get("controller", {}).get("write", [])
                for b in physical_blocks(diagram) if b["type"] in _SOURCE_FIELDS}
    for source in sources:
        if source["type"] in _COMPUTED_FORCES:
            recorded[source["name"]] = _SOURCE_FIELDS[source["type"]]
    keys = {f"{b['name']}_{k}" for b in bodies for k in POSE}
    keys.update(f"{name}_{k}" for name, fields in recorded.items() for k in fields)
    if joints or sources:
        keys.update(f"{j.name}_{k}" for j in system.order for k in j.qkeys)
    time = cache.get(file, result, keys, "time")
    # Bound the playback size for long, finely sampled runs. Keep both ends;
    # the original samples remain available in the NPZ and waveform viewer.
    limit = max(2, 120_000 // (len(bodies) + len(joints) + len(sources)))
    indices = np.linspace(0, len(time) - 1, min(limit, len(time)), dtype=int)

    def columns(name, fields):
        return np.column_stack([cache.get(file, result, keys, f"{name}_{k}", len(time))[indices]
                                for k in fields])

    tracks = {b["name"]: columns(b["name"], POSE) for b in bodies}
    markers = _frame_tracks(system, joints + sources, tracks, columns, len(indices)) if joints or sources else []
    loads = []
    for source in sources:
        fields = recorded[source["name"]]
        # Unwritten components keep their configured values at every sample.
        vectors = np.broadcast_to(source["vector"], (len(indices), 3))
        if fields:
            vectors = vectors.astype(float)
            axes = [_SOURCE_FIELDS[source["type"]].index(key) for key in fields]
            vectors[:, axes] = columns(source["name"], fields)
        loads.append(vectors)
    if binary:
        # One little-endian Float64 row per instant. Adjacent identical body
        # and joint poses compress together without reducing precision.
        return np.column_stack([time[indices], *tracks.values(), *markers, *loads]).astype("<f8", copy=False)

    data["time"] = time[indices].tolist()
    data["frames"] = [track.ravel().tolist() for track in tracks.values()]
    data["jointFrames"] = [track.ravel().tolist() for track in markers[:len(joints)]]
    data["sourceFrames"] = [track.ravel().tolist() for track in markers[len(joints):]]
    data["sourceVectors"] = [v.ravel().tolist() if recorded[s["name"]] else []
                             for s, v in zip(sources, loads, strict=True)]


def _results(path, folder):
    try:
        _, info = _metadata(path, folder)
        if not info["stale"]:
            return info["revision"]
    except FileNotFoundError:
        pass
    return None


def _binary_response(payload, *, compressed=None):
    """Use a precompressed mesh if available, otherwise compress just this chunk."""
    use_gzip = request.accept_encodings.best_match(["gzip", "identity"]) == "gzip"
    if use_gzip:
        payload = compressed() if compressed else gzip.compress(payload, compresslevel=1, mtime=0)
    response = Response(payload, mimetype="application/octet-stream")
    if use_gzip:
        response.content_encoding = "gzip"
    response.vary.add("Accept-Encoding")
    return response


def create_mechanism_blueprint(root, bridge: EditorBridge | None = None):
    store = root if isinstance(root, ProjectStore) else ProjectStore(root)
    cameras = bridge.cameras if bridge else TabChannel()
    api = Blueprint("mechanism", __name__, url_prefix="/api/mechanism")
    cache = _SeriesCache()

    @lru_cache(maxsize=256)
    def has_body(path, version):
        return any(b["type"] == "Body" for b in physical_blocks(store.load(path)["diagram"]))

    def projects():
        entries = []
        for path, folder in store.diagram_folders():
            try:
                version = _diagram_version(folder)
                if has_body(path, version):
                    result = _results(path, folder)
                    updated = (folder / "result.npz").lstat().st_mtime_ns if result else max(version)[0]
                    entries.append((updated, path))
            except (OSError, ValueError):
                continue
        return [path for _, path in sorted(entries, reverse=True)]

    @api.get("/projects")
    def project_list():
        return {"projects": projects()}

    @api.get("/events")
    def events():
        return event_response(cameras.stream())

    @api.post("/camera/reply")
    def camera_reply():
        body = request.get_json(silent=True)
        if (not isinstance(body, dict) or body.keys() != {"id", "path", "active", "camera"}
                or not isinstance(body["id"], str) or not isinstance(body["path"], str)
                or type(body["active"]) is not int or body["active"] < 0):
            raise ValueError(tr("mechanism.invalidCamera"))
        validate_camera(body["camera"])
        cameras.reply(body)
        return "", 204

    @api.put("/camera")
    def save_camera():
        body = request.get_json(silent=True)
        if (not isinstance(body, dict) or body.keys() != {"path", "camera"}
                or not isinstance(body["path"], str)):
            raise ValueError(tr("mechanism.invalidCamera"))
        store.save_camera(body["path"], body["camera"])
        if bridge:
            bridge.broadcast({"action": "camera", **body})
        return "", 204

    @api.get("/mesh")
    def vertices():
        folder = store._directory(request.args.get("path"))
        file = mesh_file(folder, request.args.get("file"))
        mesh = load_mesh(file)
        version = request.args.get("v")
        partial = "offset" in request.args
        if (version is not None or partial) and version != mesh.version:
            return {"error": tr("mechanism.meshError")}, 409
        total = len(mesh.vertices)
        if partial:
            # The offset counts decompressed bytes and may split a triangle.
            offset = request.args.get("offset", type=int)
            if offset is None or not 0 <= offset < total:
                return {"error": tr("mechanism.meshError")}, 400
            response = _binary_response(mesh.vertices[offset:offset + 512 * 1024])
        else:
            response = _binary_response(mesh.vertices, compressed=lambda: viewer_vertices(
                file, compress=True, mesh=mesh))
        response.headers["X-Mesh-Bytes"] = str(total)
        return response

    def describe(path, folder):
        snapshot = store.load(path)
        result = _results(path, folder)
        names = sorted({b["mesh"] for b in mesh_blocks(snapshot["diagram"])})
        versions = tuple(mesh_version(mesh_file(folder, name))[1] for name in names)
        signature = (path, snapshot["revision"], result, versions)
        token = hashlib.sha256(repr(signature).encode()).hexdigest()
        return snapshot["diagram"], result, token

    @lru_cache(maxsize=2)
    def playback_rows(path, folder, revision):
        diagram, result, token = describe(path, folder)
        if not result or token != revision:
            return None, None
        data = _scene(path, token)
        system = _preview(data, diagram, project_meshes(diagram, folder))
        if not data["bodies"]:
            return None, None
        return result, _playback(data, system, diagram, folder / "result.npz", result, cache, binary=True)

    @api.get("/playback")
    def playback():
        path = request.args.get("path")
        folder = store._directory(path)
        revision = request.args.get("revision")
        offset = request.args.get("offset", type=int)
        if not revision or offset is None or offset < 0:
            return "", 400
        result, rows = playback_rows(path, folder, revision)
        if rows is None or result != _results(path, folder):
            return "", 409  # A save or another run invalidated this playback.
        count = max(1, CHUNK_SAMPLES // rows.shape[1])
        if offset >= len(rows) or offset % count:
            return "", 416
        response = _binary_response(rows[offset:offset + count].tobytes())
        response.headers["X-Playback-Samples"] = str(len(rows))
        response.headers["X-Chunk-Samples"] = str(count)
        return response

    @api.get("")
    def scene():
        path = request.args.get("path") or next(iter(projects()), "")
        revision = request.args.get("revision")
        if not path:
            if revision == "empty":
                return "", 204
            return _scene("", "empty")
        folder = store._directory(path)
        diagram, result, token = describe(path, folder)
        if token == revision:
            return "", 204
        data = _scene(path, token)
        data["camera"] = diagram.get("camera")
        system = _preview(data, diagram, project_meshes(diagram, folder))
        if result and data["bodies"]:
            if request.args.get("preview") == "1":
                data["playback"] = True
                return data
            _playback(data, system, diagram, folder / "result.npz", result, cache)
            if result != _results(path, folder):
                return "", 204  # A save or run raced this read. Retry at the next poll.
        return data

    @api.errorhandler(ValueError)
    def invalid(error):
        return {"error": str(error)}, 400

    @api.errorhandler(OSError)
    def unavailable(error):
        return {"error": tr("server.chooseProject")}, 404

    @api.after_request
    def no_cache(response):
        response.cache_control.no_store = True
        return response

    return api
