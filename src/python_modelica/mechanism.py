"""3D previews and playback with a project-specific camera view."""

from functools import lru_cache
import gzip
import hashlib
from urllib.parse import urlencode

from flask import Blueprint, Response, jsonify, request
import numpy as np

from .blocks import gas
from .blocks.electrical import physical_blocks
from .blocks.multibody import (
    INTERFACES, JOINT_COEFFICIENTS, LOAD_FIELDS, POSE, SHAPES, gas_frame_part, interface_joint, quaternion,
)
from .blocks.physical import mechanical_plan, physical_parts
from .editor import EditorBridge, TabChannel, event_response
from .i18n import tr
from .mechanism_contacts import contact_vectors
from .mechanism_interfaces import interface_vectors
from .meshes import load_mesh, mesh_blocks, mesh_file, mesh_version, project_meshes, viewer_vertices
from .projects import ProjectStore, save_view
from .validation import validate_camera
from .simulations.contact import contact_shapes
from .simulations.joints import ANGULAR
from .simulations.multibody import MultibodySystem
from .simulations.results import CHUNK_SAMPLES, _diagram_version, _metadata, _series, _SeriesCache
from .simulations.settings import DEFAULT_GRAVITY
from .simulations.spatial import _rotation
from .simulations.wing import wing_force

# These sources report the resulting world force even without a controller.
_COMPUTED_FORCES = {"FixedWingForce", *gas.FRAME_INPUTS}
_SOURCE_FIELDS = LOAD_FIELDS | dict.fromkeys(
    _COMPUTED_FORCES, LOAD_FIELDS["WorldForce"])
_VELOCITY = ("vx", "vy", "vz")
_CHUNK_BYTES = 512 * 1024


def _proxies(spatial, bodies, poses, beams):
    """Reference each contacting body once, and locate fixed planes in world space."""
    nodes = {node for part in spatial if part["type"] == "ContactForce"
             for node in part["pins"].values()}
    if not nodes:
        return []
    shapes = contact_shapes(spatial, beams=beams)
    names, planes = set(), []
    for node in sorted(nodes):
        for shape in shapes.get(node, ()):
            if shape.body is not None:
                names.add(shape.body)
            elif node in poses:
                pose = poses[node]
                planes.append(dict(body=None, center=pose.position.tolist(),
                                   axes=_rotation(pose.quaternion).T.tolist()))
    # The viewer already has the imported triangles. Only the hull needs
    # additional points in the scene JSON.
    geometry = {}
    for part in spatial:
        if "mesh_points" in part:
            mode = part["parameters"].get("contactShape", 0)
            geometry[part["name"]] = dict(contactShape=mode) if mode else dict(
                points=part["mesh_points"])
    for beam in beams:
        if any(name in names for name in beam.names):
            names.add(beam.name)
            geometry[beam.name] = dict(radius=beam.parameters["radius"])
    return [dict(body=i, **geometry.get(b["name"], {}))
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
        positions, speeds = {None: 0.}, {None: 0.}
        for node, base, motion, sign in motions:
            positions[node], speeds[node] = positions[base], speeds[base]
            if motion:
                for source, gain in motion.get("gear_relation", [(motion, 1)]):
                    field = source["speed"]
                    speed = (source["parameters"][field + "0"] if source["type"].endswith("VelocitySource")
                             else source["initial"][field])
                    positions[node] += sign * \
                        float(gain) * source["initial"][source["position"]]
                    speeds[node] += sign * float(gain) * speed
        for part in mechanical:
            if part["type"] in INTERFACES:
                pins = part["pins"]
                part["initial"][part["position"]
                                ] = positions[pins["p"]] - positions[pins["n"]]
                part["initial"][part["speed"]] = speeds[pins["p"]] - \
                    speeds[pins["n"]]
    spatial = []
    for part in parts:
        if part["type"] in INTERFACES:
            spatial.append(interface_joint(part))
        elif part["type"] in gas.FRAME_INPUTS:
            spatial.append(gas_frame_part(
                part["name"], part["type"], part["parameters"], part["pins"]))
        elif part["domain"] == "multibody":
            spatial.append(part)
    if not spatial:
        return None, spatial
    # Keep hidden bodies in the same order as their pose tracks and contact proxies.
    hidden = {b["name"] for b in physical_blocks(
        diagram) if not b.get("visible", True)}
    try:
        gravity = diagram["settings"].get("gravity", DEFAULT_GRAVITY)
        system = MultibodySystem(spatial, gravity, preview=True)
        poses = system.motions(system.state.y)
        u = system.state.y[system.state.split:]
    except ValueError:
        # While wiring an incomplete joint, still show the bodies' own initial poses.
        system = None
        poses = {}
    for part in spatial:
        name, kind, p = part["name"], part["type"], part["parameters"]
        if poses and (kind in JOINT_COEFFICIENTS or kind in _SOURCE_FIELDS):
            pose = poses[part["pins"]["frame_b"]]
            item = dict(name=name, type=part.get("interface", kind), position=pose.position.tolist(),
                        quaternion=pose.quaternion.tolist(), velocity=(pose.linear @ u).tolist())
            if kind in _SOURCE_FIELDS:
                # Loads are resolved in world coordinates even on a rotating frame.
                if kind == "FixedWingForce":
                    item["vector"] = list(wing_force(p, pose, u)[-3:])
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
            velocity = [part["initial"][k] for k in _VELOCITY]
        else:
            position, orientation = pose.position.tolist(), pose.quaternion.tolist()
            velocity = (pose.linear @ u).tolist()
        data["bodies"].append({
            "name": name, "shape": SHAPES[p["shape"]],
            "visible": name not in hidden,
            "size": [p["length" + axis] for axis in "XYZ"],
            "color": [int(p[key]) for key in ("red", "green", "blue")],
            "position": position, "quaternion": orientation, "velocity": velocity,
        })
        if "mesh" in part:
            model = meshes[part["mesh"]]
            query = urlencode(
                {"path": data["path"], "file": part["mesh"], "v": model.version})
            data["bodies"][-1].update(centerOffset=model.center,
                                      mesh="/api/mechanism/mesh?" + query)
    beams = system.beams if system is not None else ()
    for beam in beams:
        # One selectable part. The position, attitude and velocity shown in
        # the inspector belong to frame_b. The other sections deform its skin.
        p = beam.parameters
        sections = [dict(position=poses[node].position.tolist(), quaternion=poses[node].quaternion.tolist())
                    for node in beam.nodes]
        tip = sections.pop()
        width, thickness = p.get("displayWidth", 0), p.get(
            "displayThickness", 0)
        rectangular = width > 0 and thickness > 0
        if not rectangular:
            width = thickness = 2 * p["radius"]
        data["bodies"].append(dict(
            name=beam.name, shape="beam", visible=beam.name not in hidden, sections=sections,
            size=[width, thickness, p["length"]], rectangular=rectangular,
            color=[int(p[key]) for key in ("red", "green", "blue")],
            velocity=(poses[beam.nodes[-1]].linear @ u).tolist(), **tip,
        ))
    proxies = _proxies(spatial, data["bodies"], poses, beams)
    if proxies:
        data["proxies"] = proxies
    return system, spatial


def _frame_tracks(system, parts, tracks, columns, count, velocity):
    """Locate joint and load frames even when traversing in reverse or closing a loop."""
    by_name = {j.name: j.b for j in system.order + system.cuts}
    by_name.update((p["name"], node)
                   for node, frame in system.frames.items() for p in frame.sources)
    by_name.update((p["name"], p["pins"]["frame_b"]) for p in system.wings)
    missing = {}
    for part in parts:
        name = part["name"]
        node = by_name[name]
        bodies = system.frames[node].bodies
        if bodies:
            tracks[name] = tracks[bodies[0]["name"]]
        else:
            missing[name] = node
    if not missing:
        return

    # Recover intermediate frames from recorded generalized coordinates using
    # the solver's forward kinematics, including the velocity at an offset.
    state = system.state
    samples = np.zeros((count, len(state.y)))
    rates = []
    for node, (coords, speeds) in state.bases.items():
        name = system.frames[node].bodies[0]["name"]
        samples[:, coords] = tracks[name][0]
        rates.append((name, (*_VELOCITY, *ANGULAR), speeds))
    for joint in system.order:
        if joint.qkeys:
            samples[:, joint.coordinates] = columns(joint.name, joint.qkeys)
            rates.append((joint.name, joint.ukeys, joint.speeds))
    if velocity:
        u = samples[:, state.split:]
        for name, fields, speeds in rates:
            values = columns(name, fields, optional=True)
            if values is None:
                velocity = False
                break
            u[:, speeds] = values
    for name in missing:
        tracks[name] = (np.empty((count, len(POSE))),
                        np.empty((count, 3)) if velocity else None)
    for i, y in enumerate(samples):
        poses = system.motions(y)
        for name, node in missing.items():
            pose = poses[node]
            track, speed = tracks[name]
            track[i] = (*pose.position, *pose.quaternion)
            if speed is not None:
                speed[i] = pose.linear @ y[state.split:]


def _recorded_sources(diagram, sources):
    recorded = {b["name"]: b.get("controller", {}).get("write", [])
                for b in physical_blocks(diagram) if b["type"] in _SOURCE_FIELDS}
    for source in sources:
        if source["type"] in _COMPUTED_FORCES:
            recorded[source["name"]] = _SOURCE_FIELDS[source["type"]]
    return recorded


def _source_loads(sources, recorded, columns, count):
    for source in sources:
        # Unwritten components keep their configured values at every sample.
        vectors = np.broadcast_to(source["vector"], (count, 3))
        fields = recorded.get(source["name"])
        if fields:
            vectors = vectors.astype(float)
            axes = [_SOURCE_FIELDS[source["type"]].index(
                key) for key in fields]
            vectors[:, axes] = columns(source["name"], fields)
        yield vectors


def _playback_indices(data, count):
    # Bound the playback size for long, finely sampled runs. Keep both ends.
    parts = sum(len(data[k]) for k in ("bodies", "joints", "sources"))
    parts += sum(len(body.get("sections", ())) for body in data["bodies"])
    limit = max(2, 120_000 // parts)
    return np.linspace(0, count - 1, min(limit, count), dtype=int)


def _playback(data, system, diagram, file, result, cache, *, binary=False, velocity=False):
    bodies, joints, sources = data["bodies"], data["joints"], data["sources"]
    recorded = _recorded_sources(diagram, sources)
    beams = system.beams if system is not None else ()
    tips = {beam.name: beam.names[-1] for beam in beams}
    sections = [name for beam in beams for name in beam.names[:-1]]
    body_names = [tips.get(b["name"], b["name"]) for b in bodies]
    keys = {f"{name}_{k}" for name in body_names + sections for k in POSE}
    keys.update(f"{name}_{k}" for name, fields in recorded.items()
                for k in fields)
    if joints or sources:
        keys.update(f"{j.name}_{k}" for j in system.order for k in j.qkeys)
    time = cache.get(file, result, keys, "time")
    indices = _playback_indices(data, len(time))

    available = set()
    if velocity:
        with np.load(file, allow_pickle=False) as archive:
            available.update(archive.files)

    def columns(name, fields, *, optional=False):
        names = [f"{name}_{k}" for k in fields]
        if optional and not available.issuperset(names):
            return None
        return np.column_stack([cache.get(file, result, keys, key, len(time))[indices] for key in names])

    tracks = {}
    # Only exposed frames need a velocity for the navigation display.
    moving = set(body_names) | {beam.names[0]
                                for beam in beams} if velocity else set()
    for name in body_names + sections:
        speed = columns(name, _VELOCITY,
                        optional=True) if name in moving else None
        tracks[name] = columns(name, POSE), speed
    for beam, tip in tips.items():
        tracks[beam] = tracks[tip]
    if joints or sources:
        _frame_tracks(system, joints + sources, tracks,
                      columns, len(indices), velocity)
    times = time[indices]
    poses, velocities = [], []
    for part in bodies + joints + sources:
        track, speed = tracks[part["name"]]
        poses.append(track)
        if velocity:
            if speed is None:
                # Older results may only have poses. Use simulation time, which
                # need not be evenly spaced, and one-sided slopes at the ends.
                if len(times) == 1:
                    speed = np.array([part["velocity"]])
                else:
                    speed = np.gradient(track[:, :3] - track[0, :3], times, axis=0,
                                        edge_order=min(2, len(times) - 1))
            velocities.append(speed)
    section_poses = [tracks[name][0] for name in sections]
    loads = list(_source_loads(sources, recorded, columns, len(indices)))
    if binary:
        # One little-endian Float64 row per instant. Adjacent identical body
        # and joint poses compress together without reducing precision.
        return np.column_stack([times, *poses, *loads, *velocities, *section_poses]).astype("<f8", copy=False)

    data["time"] = times.tolist()
    frames = [track.ravel().tolist() for track in poses]
    split = len(bodies) + len(joints)
    data["frames"] = frames[:len(bodies)]
    data["jointFrames"] = frames[len(bodies):split]
    data["sourceFrames"] = frames[split:]
    if sections:
        data["sectionFrames"] = [track.ravel().tolist()
                                 for track in section_poses]
    if velocity:
        data["velocities"] = [speed.ravel().tolist() for speed in velocities]
    data["sourceVectors"] = [v.ravel().tolist() if recorded[s["name"]] else []
                             for s, v in zip(sources, loads, strict=True)]


def _vector_tracks(data, system, spatial, diagram, archive=None):
    """Scale over the run, but transfer only the samples used by playback."""
    magnitudes = {"force": [], "torque": []}
    interfaces, contacts = [], []
    sources = data["sources"]
    count = 1 if archive is None else len(_series(archive, "time"))
    indices = _playback_indices(data, count)
    available = set(archive.files) if archive is not None else set()

    def columns(name, fields, *, optional=False):
        names = [f"{name}_{key}" for key in fields]
        if not available.issuperset(names):
            if optional:
                return None
            raise ValueError(tr("server.resultSignals"))
        return np.column_stack([_series(archive, key, count) for key in names])

    def measure(kind, values):
        # Include all parts, including hidden ones. Hiding a part or seeking
        # must not rescale the others. A long idle period must not set zero scale.
        sizes = np.abs(values) if values.ndim == 1 else np.linalg.norm(
            values, axis=1)
        positive = sizes[(sizes > 0) & np.isfinite(sizes)]
        if positive.size:
            magnitudes[kind].append(positive)

    recorded = _recorded_sources(
        diagram, sources) if archive is not None else {}
    for source, vectors in zip(sources, _source_loads(sources, recorded, columns, count), strict=True):
        measure("torque" if source["type"] ==
                "WorldTorque" else "force", vectors)
    for name, kind, axis, values in interface_vectors(system, columns if archive is not None else None):
        measure(kind, values)
        interfaces.append(dict(name=name, kind=kind, axis=axis,
                          values=values[indices].tolist()))
    if archive is not None and system is not None:
        poses = system.motions(system.state.y)
        sections = {name: (beam.name, i)
                    for beam in system.beams for i, name in enumerate(beam.names)}
        for body, point, force, center, torque in contact_vectors(spatial, poses, columns, beams=system.beams):
            measure("force", force)
            measure("torque", torque)
            # Most pairs are separated most of the time. Send only active rows,
            # with local application points so they follow interpolated poses.
            rows = np.column_stack(
                (point[indices], force[indices], torque[indices]))
            active = np.flatnonzero(np.any(rows[:, 3:], axis=1))
            if active.size:
                owner = dict(body=body)
                if body in sections:
                    owner["body"], owner["section"] = sections[body]
                contacts.append(dict(**owner, center=center.tolist(),
                                     samples=dict(zip(active.tolist(), rows[active].tolist(), strict=True))))
    reference = {kind: float(np.median(np.concatenate(series))) if series else 1.
                 for kind, series in magnitudes.items()}
    return dict(reference=reference, interfaces=interfaces, contacts=contacts)


def _playback_status(path, folder):
    """Return the playable revision and distinguish an outdated run from a missing log."""
    try:
        _, info = _metadata(path, folder)
    except FileNotFoundError:
        return None, False
    return (None, True) if info["stale"] else (info["revision"], False)


def _binary_response(payload, *, compressed=None):
    """Use a precompressed mesh if available, otherwise compress just this chunk."""
    use_gzip = request.accept_encodings.best_match(
        ["gzip", "identity"]) == "gzip"
    if use_gzip:
        payload = compressed() if compressed else gzip.compress(
            payload, compresslevel=1, mtime=0)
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
        return any(b["type"] in ("Body", "FlexibleBeam") for b in physical_blocks(store.load(path)["diagram"]))

    def projects():
        entries = []
        for path, folder in store.diagram_folders():
            try:
                version = _diagram_version(folder)
                if has_body(path, version):
                    result, _ = _playback_status(path, folder)
                    updated = (
                        folder / "result.npz").lstat().st_mtime_ns if result else max(version)[0]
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
        save_view(store, bridge, body["path"],
                  camera=validate_camera(body["camera"]))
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
            response = _binary_response(
                mesh.vertices[offset:offset + _CHUNK_BYTES])
        else:
            response = _binary_response(mesh.vertices, compressed=lambda: viewer_vertices(
                file, compress=True, mesh=mesh))
        response.headers["X-Mesh-Bytes"] = str(total)
        return response

    def describe(path, folder):
        snapshot = store.load(path)
        result, stale = _playback_status(path, folder)
        names = sorted({b["mesh"] for b in mesh_blocks(snapshot["diagram"])})
        versions = tuple(mesh_version(mesh_file(folder, name))
                         [1] for name in names)
        # A valid result already identifies the simulation inputs. Keep the
        # current playback position and cached tracks on editor layout saves.
        hidden = tuple(b["name"] for b in physical_blocks(
            snapshot["diagram"]) if not b.get("visible", True))
        signature = (
            path, result or snapshot["revision"], stale, versions, hidden)
        token = hashlib.sha256(repr(signature).encode()).hexdigest()
        return snapshot["diagram"], result, stale, token

    @lru_cache(maxsize=2)
    def playback_rows(path, folder, revision, velocity):
        diagram, result, _, token = describe(path, folder)
        if not result or token != revision:
            return None, None
        data = _scene(path, token)
        system, _ = _preview(data, diagram, project_meshes(diagram, folder))
        if not data["bodies"]:
            return None, None
        return result, _playback(data, system, diagram, folder / "result.npz", result, cache,
                                 binary=True, velocity=velocity)

    @api.get("/playback")
    def playback():
        path = request.args.get("path")
        folder = store._directory(path)
        revision = request.args.get("revision")
        offset = request.args.get("offset", type=int)
        if not revision or offset is None or offset < 0:
            return "", 400
        result, rows = playback_rows(
            path, folder, revision, request.args.get("velocity") == "1")
        if rows is None or (result, False) != _playback_status(path, folder):
            return "", 409  # A save or another run invalidated this playback.
        count = max(1, CHUNK_SAMPLES // rows.shape[1])
        if offset >= len(rows) or offset % count:
            return "", 416
        response = _binary_response(rows[offset:offset + count].tobytes())
        response.headers["X-Playback-Samples"] = str(len(rows))
        response.headers["X-Chunk-Samples"] = str(count)
        return response

    @lru_cache(maxsize=2)
    def vector_bytes(path, folder, revision):
        # Reconstruct contacts once per run, even if the transfer is retried.
        # Slice the same encoded JSON so all parts share one sample grid.
        diagram, result, _, token = describe(path, folder)
        if not result or token != revision:
            return None, None
        data = _scene(path, token)
        system, spatial = _preview(
            data, diagram, project_meshes(diagram, folder))
        if not data["bodies"]:
            return None, None
        with np.load(folder / "result.npz", allow_pickle=False) as archive:
            tracks = _vector_tracks(data, system, spatial, diagram, archive)
        return result, jsonify(tracks).get_data()

    @api.get("/vectors")
    def vectors():
        path = request.args.get("path")
        folder = store._directory(path)
        offset = request.args.get("offset", type=int)
        if "offset" in request.args and (offset is None or offset < 0):
            return "", 400
        result, payload = vector_bytes(
            path, folder, request.args.get("revision"))
        if payload is None or (result, False) != _playback_status(path, folder):
            return "", 409
        if offset is None:
            response = _binary_response(payload)
            response.mimetype = "application/json"
        else:
            if offset >= len(payload):
                return "", 416
            # Offsets and lengths refer to decoded bytes, independent of gzip.
            response = _binary_response(payload[offset:offset + _CHUNK_BYTES])
            response.headers["X-Vector-Bytes"] = str(len(payload))
            response.headers["X-Chunk-Bytes"] = str(_CHUNK_BYTES)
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
        diagram, result, stale, token = describe(path, folder)
        if token == revision:
            return "", 204
        data = _scene(path, token)
        data["camera"] = diagram.get("camera")
        if stale:
            data["stale"] = True
        system, spatial = _preview(
            data, diagram, project_meshes(diagram, folder))
        if data["bodies"] and not result:
            data["vectors"] = _vector_tracks(data, system, spatial, diagram)
        if result and data["bodies"]:
            if request.args.get("preview") == "1":
                data["playback"] = True
                return data
            _playback(data, system, diagram, folder / "result.npz", result, cache,
                      velocity=request.args.get("velocity") == "1")
            if (result, False) != _playback_status(path, folder):
                # A save or run raced this read. Retry at the next poll.
                return "", 204
        return data

    @api.errorhandler(ValueError)
    def invalid(error):
        return {"error": str(error)}, 400

    @api.errorhandler(OSError)
    def unavailable(error):
        if isinstance(error, FileNotFoundError):
            return {"error": tr("server.chooseProject")}, 404
        if isinstance(error, PermissionError):
            return {"error": tr("server.accessDenied")}, 403
        return {"error": tr("server.fileError")}, 500

    @api.after_request
    def no_cache(response):
        response.cache_control.no_store = True
        return response

    return api
