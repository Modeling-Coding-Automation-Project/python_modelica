"""Project-local Body geometry in metres, with the model's frame origin preserved."""

from collections import OrderedDict
from dataclasses import dataclass
from functools import cached_property, lru_cache
import gzip
from itertools import count
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from threading import Lock

import numpy as np

from .i18n import tr
from .libraries import check_library_name

_EXAMPLES = Path(__file__).resolve().parent / "examples"
# Several assemblies contain alternative exports of the same parts. Select
# files by extension or by name when an assembly also has its source parts.
_EXPORTS = {
    "train": (Path("Train_3D_model/Exports"),
              {"A_Car.glb", "B_Car.glb", "A_Bogie_1.fbx", "A_Wheelset_1.fbx", "Tracks.fbx", "Rails.obj"}),
    "multicopter": (Path("Quadcopter_3D_model/Exports"), {".fbx"}),
    "fighter": (Path("Fighter_3D_model/Exports"), {".fbx"}),
    "hybrid_car": (Path("Car_3D_model/Exports"), {".fbx"}),
    "nurburgring": (Path("Nurburgring_3D_model/Exports"), {".glb", ".obj"}),
    "humanoid_walking": (Path("HumanoidRobot_3D_model/Exports"), {".fbx"}),
    "pick_and_place": (Path("RobotArm_3D_model/Exports"), {".fbx"}),
    "excavator": (Path("Excavator_3D_model/FBX"), {".fbx"}),
}
# Keep the original rigid fingers with the hand even when the diagram uses
# flexible fingers. These files are assets only, not bodies in the simulation.
_COMPANIONS = {
    _EXPORTS["pick_and_place"][0] / "hand.fbx": ("leftfinger.fbx", "rightfinger.fbx"),
}
_MAX_BYTES = 64 * 1024 * 1024
# Keep a complete 90-part vehicle assembly across metadata and vertex requests.
_CACHE_ENTRIES = 96
_CACHE_BYTES = 128 * 1024 * 1024
_EXTENSIONS = {".obj", ".stl", ".fbx", ".glb"}


def mesh_key(name) -> Path:
    try:
        key = Path(check_library_name(name))
    except ValueError:
        raise ValueError(tr("server.meshPath")) from None
    if key.suffix.lower() not in _EXTENSIONS:
        raise ValueError(tr("server.meshPath"))
    return key


def _local(folder: Path, key: Path) -> Path:
    path = folder
    for part in key.parts:
        path /= part
        if path.is_symlink() or path.resolve() != path:
            raise ValueError(tr("server.meshPath"))
    if path.exists() and (not path.is_file() or path.stat().st_size > _MAX_BYTES):
        raise ValueError(tr("server.meshFile", name=key.as_posix()))
    return path


def example_mesh_paths(folder: Path | None, example: str) -> dict[str, str]:
    """Keep a complete assembly together without replacing local files."""
    if example not in _EXPORTS:
        raise ValueError(tr("server.meshPath"))
    exports, allowed = _EXPORTS[example]
    assets = [path for path in (_EXAMPLES / exports).iterdir()
              if path.name in allowed or path.suffix.lower() in allowed]
    files = assets + \
        [material for asset in assets if (material := material_file(asset))]
    for index in count(1):
        directory = exports if index == 1 else exports.with_name(
            f"{exports.name}_{index}")
        for asset in files:
            if folder is None:
                continue
            local = _local(folder, directory / asset.name)
            if local.exists() and (local.stat().st_size != asset.stat().st_size
                                   or local.read_bytes() != asset.read_bytes()):
                break
        else:
            return {f"./{exports.as_posix()}/{asset.name}": f"./{directory.as_posix()}/{asset.name}"
                    for asset in assets}


def _bundled_key(key: Path) -> Path:
    # A local collision can have added a numeric suffix to the export folder.
    return Path(re.sub(r"_[0-9]+$", "", key.parent.as_posix())) / key.name


def mesh_file(folder: Path | None, name: str, *, source=None, bundled=False) -> Path | None:
    """A missing bundled asset can be copied on first save. Local files always win."""
    key = mesh_key(name)
    for base in (folder, source):
        if base is not None:
            path = _local(base, key)
            if path.exists():
                return path
    if bundled:
        bundled_key = _bundled_key(key)
        if any(bundled_key.parent == exports for exports, _ in _EXPORTS.values()):
            path = _local(_EXAMPLES, bundled_key)
            if path.exists():
                return path
    if folder is None:
        return None
    raise ValueError(tr("server.meshMissing", name=name))


def material_file(path: Path) -> Path | None:
    if path.suffix.lower() == ".obj":
        material = _local(path.parent, Path(path.stem + ".mtl"))
        if material.exists():
            return material
    return None


def mesh_blocks(diagram):
    for block in diagram["blocks"]:
        if block.get("commented"):
            continue
        if block["type"] == "Body" and block["parameters"]["shape"] == 3:
            yield block
        elif block["type"] == "Subsystem":
            yield from mesh_blocks(block["diagram"])


def project_meshes(diagram, folder, *, source=None, copies=None):
    """Resolve project assets, including references inside subsystem libraries."""
    models = {}
    for block in mesh_blocks(diagram):
        name = block["mesh"]
        if name not in models:
            path = mesh_file(folder, name, source=source,
                             bundled=copies is not None)
            models[name] = load_mesh(path)
            if copies is not None:
                key = mesh_key(name)
                if path != folder / key:
                    copies[key] = path
                    material = material_file(path)
                    if material and not _local(folder, key.with_suffix(".mtl")).exists():
                        copies[key.with_suffix(".mtl")] = material
                for filename in _COMPANIONS.get(_bundled_key(key), ()):
                    sibling = key.with_name(filename)
                    asset = mesh_file(folder, sibling.as_posix(),
                                      source=source, bundled=True)
                    if asset != folder / sibling:
                        copies[sibling] = asset
        if copies is not None:
            for axis, length in zip("XYZ", models[name].size):
                block["parameters"]["length" + axis] = length
    return models


@dataclass(frozen=True)
class Mesh:
    size: list[float]
    center: list[float]
    points: list[list[float]]
    vertices: bytes
    version: str

    @cached_property
    def compressed_vertices(self) -> bytes:
        # Only the viewer needs this representation. Its lifetime follows
        # the decoded mesh, including invalidation on OBJ material changes.
        return gzip.compress(self.vertices, compresslevel=1, mtime=0)

    @property
    def positions(self):
        """Read-only XYZ view of the interleaved WebGL triangles in metres."""
        return np.frombuffer(self.vertices, dtype="<f4").reshape(-1, 9)[:, :3]

    def _contact_faces(self, road):
        triangles = self.positions.reshape(-1, 3, 3)
        a, b, c = triangles.astype(float).transpose(1, 0, 2)
        normals = np.cross(b - a, c - a)
        lengths = np.linalg.norm(normals, axis=1)
        area = np.abs(normals[:, 2])
        valid = lengths > 0
        if road:
            # Accept either winding. Exclude walls and slopes over 60 degrees.
            valid &= area >= .5 * lengths
        return triangles, valid, area

    def contact_surface(self, road):
        """Keep finite faces, including holes, in the imported frame."""
        from .simulations.road import pack_surface

        triangles, valid, _ = self._contact_faces(road)
        return pack_surface(triangles[valid]) if valid.any() else None

    @cached_property
    def road_surface(self):
        """Keep a flat deck compact, or preserve the triangulated driving surface."""
        from scipy.spatial import ConvexHull
        from .simulations.road import pack_surface

        triangles, faces, area = self._contact_faces(road=True)
        # Ignore axis-conversion noise when picking a single flat deck.
        decimals = 6 - int(np.floor(np.log10(max(self.size))))
        z = np.round(triangles[:, :, 2].astype(float), decimals)
        flat = np.ptp(z, axis=1) == 0
        if np.any(faces & ~flat):
            return pack_surface(triangles[faces])
        if not faces.any():
            return None
        levels, index = np.unique(z[faces, 0], return_inverse=True)
        totals = np.bincount(index, weights=area[faces])
        # A base can be slightly wider than the roadway. Small details such
        # as painted markings or cones above it must not lift the whole road.
        deck = np.flatnonzero(totals >= .5 * totals.max())[-1]
        top = triangles[faces][index == deck]
        hull = ConvexHull(top[:, :, :2].reshape(-1, 2))
        # A curved ribbon or a deck with holes cannot use a convex footprint.
        if totals[deck] < 2 * hull.volume * (1 - 1e-6):
            return pack_surface(top)
        # Only the supporting edges of this layer are needed at run time.
        return float(levels[deck]), hull.equations.tolist()

    def metadata(self):
        return {"size": self.size, "centerOffset": self.center, "points": self.points}


def mesh_version(path: Path):
    material = material_file(path)
    stamps = []
    for file in (path, material):
        if file:
            info = file.stat()
            stamps.extend((info.st_ino, info.st_size, info.st_mtime_ns))
    return material, tuple(stamps)


@lru_cache(maxsize=_CACHE_ENTRIES)
def _mesh_lock(path: Path):
    # A viewer can request an asset while the editor is still preparing it.
    return Lock()


# A viewer loads all parts of an assembly for the scene, then requests each
# one's vertices. Bound the cache by decoded size as well as number of parts.
_cache: OrderedDict[Path, tuple[tuple, Mesh]] = OrderedDict()
_cache_lock = Lock()


def load_mesh(path: Path) -> Mesh:
    try:
        with _mesh_lock(path):
            material, stamps = mesh_version(path)
            with _cache_lock:
                hit = _cache.get(path)
                if hit and hit[0] == stamps:
                    _cache.move_to_end(path)
                    return hit[1]
            mesh = _read_mesh(path, material, stamps)
            with _cache_lock:
                _cache[path] = stamps, mesh
                _cache.move_to_end(path)
                size = sum(len(item.vertices) for _, item in _cache.values())
                while size > _CACHE_BYTES or len(_cache) > _CACHE_ENTRIES:
                    _, (_, evicted) = _cache.popitem(last=False)
                    size -= len(evicted.vertices)
            return mesh
    except ImportError as error:
        raise ValueError(tr("server.meshDependency")) from error
    except (OSError, ValueError, RuntimeError, IndexError, OverflowError, TypeError, FloatingPointError) as error:
        raise ValueError(tr("server.meshFile", name=path.name)) from error


def viewer_vertices(path: Path, *, compress: bool, mesh: Mesh | None = None) -> bytes:
    """Use the same mesh snapshot when the caller has already checked its version."""
    if mesh is None:
        mesh = load_mesh(path)
    if not compress:
        return mesh.vertices
    with _mesh_lock(path):
        return mesh.compressed_vertices


def _import(path, material):
    import assimp_py as assimp

    flags = (assimp.Process_Triangulate | assimp.Process_PreTransformVertices
             | assimp.Process_GlobalScale | assimp.Process_GenNormals)
    kind = path.suffix.lower()
    if kind == ".obj":
        # Resolve only the project's sibling MTL. Do not follow arbitrary mtllib paths.
        with TemporaryDirectory() as directory:
            model = Path(directory) / "model.obj"
            data = path.read_bytes()
            replacement = b"mtllib model.mtl" if material else b""
            data = re.sub(
                rb"(?im)^[ \t]*mtllib[ \t]+[^\r\n]*", replacement, data)
            model.write_bytes(data)
            if material:
                model.with_suffix(".mtl").write_bytes(material.read_bytes())
            return assimp.import_file(str(model), flags)
    if kind == ".glb":
        # Only accept self-contained glTF 2.0. Do not open external buffers or images.
        with path.open("rb") as stream:
            header = stream.read(20)
            if (header[:8] != b"glTF\x02\x00\x00\x00" or header[16:] != b"JSON"
                    or int.from_bytes(header[8:12], "little") != path.stat().st_size):
                raise ValueError
            data = json.loads(stream.read(
                int.from_bytes(header[12:16], "little")))
            if not isinstance(data, dict) or not isinstance(data.get("asset"), dict) or data["asset"].get("version") != "2.0":
                raise ValueError
            for key in ("buffers", "images"):
                for entry in data.get(key, ()):
                    if not isinstance(entry, dict) or ("uri" in entry and not str(entry["uri"]).startswith("data:")):
                        raise ValueError
    return assimp.import_file(str(path), flags)


def _read_mesh(path, material, stamps):
    from .simulations.contact_geometry import mesh_support_points

    scene = _import(path, material)
    count = sum(mesh.num_faces for mesh in scene.meshes)
    if not 0 < count <= 1_000_000:
        raise ValueError
    # Interleaved triangles go directly into a WebGL vertex buffer. Do not send
    # these vertices through the scene JSON or embed them in generated Python.
    buffer = np.empty((count * 3, 9), dtype="<f4")
    start = 0
    for mesh in scene.meshes:
        indices = np.asarray(mesh.indices)
        if indices.size != mesh.num_faces * 3:
            raise ValueError
        end = start + indices.size
        rows = buffer[start:end]
        rows[:, :3] = np.asarray(mesh.vertices).reshape(-1, 3)[indices]
        rows[:, 3:6] = np.asarray(mesh.normals).reshape(-1, 3)[indices]
        mat = scene.materials[mesh.material_index]
        color = mat.get("COLOR_DIFFUSE")
        if color and mat.get("NAME") != "DefaultMaterial" and path.suffix.lower() != ".stl":
            rgb = np.clip(color[:3], 0., 1.)
            rows[:, 6:] = np.where(
                rgb < .0031308, 12.92 * rgb, 1.055 * rgb ** (1 / 2.4) - .055)
        else:
            rows[:, 6:] = -1  # Fall back to the Body RGB property.
        start = end
    vertices = buffer[:, :3]
    if path.suffix.lower() == ".stl":
        vertices *= .001  # STL inputs are Z-up millimetres.
    else:
        # OBJ, glTF and Assimp's FBX output are Y-up. GlobalScale applies the FBX units.
        for data in (vertices, buffer[:, 3:6]):
            data[:, 1], data[:, 2] = -data[:, 2], data[:, 1].copy()
    if not np.isfinite(vertices).all():
        raise ValueError
    a, b, c = vertices.astype(float).reshape(-1, 3, 3).transpose(1, 0, 2)
    normals = np.cross(b - a, c - a)
    lengths = np.linalg.norm(normals, axis=1)
    if not lengths.any():
        raise ValueError
    missing = ~np.isfinite(buffer[:, 3:6]).all(
        axis=1) | ~buffer[:, 3:6].any(axis=1)
    if missing.any():
        faces = np.flatnonzero(missing) // 3
        buffer[missing, 3:6] = normals[faces] / \
            np.maximum(lengths[faces, None], 1e-30)
    lower, upper = vertices.min(axis=0).astype(
        float), vertices.max(axis=0).astype(float)
    span = upper - lower
    # Remove single-precision transform noise (notably after a 90 degree FBX
    # axis conversion) so coplanar feet remain coplanar in the contact solver.
    decimals = 6 - int(np.floor(np.log10(max(span))))
    points = mesh_support_points(np.round(vertices.astype(float), decimals))
    size = np.where(span > 0, span, max(span) * 1e-4)
    return Mesh(size.tolist(), ((lower + upper) / 2).tolist(), points.tolist(),
                buffer.tobytes(), "-".join(map(str, stamps)))
