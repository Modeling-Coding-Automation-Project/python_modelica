"""Resolve project-local subsystem diagrams without importing the editor or simulator."""

from copy import deepcopy
from functools import lru_cache
import json
from pathlib import Path
import re

from .i18n import tr

MAX_DIAGRAM_BYTES = 8 * 1024 * 1024


_DEVICE = re.compile(
    r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]", re.IGNORECASE)


def check_library_name(name) -> str:
    """Return a project-relative key, leaving the user's spelling in the diagram."""
    if not isinstance(name, str):
        raise ValueError(tr("server.libraryName"))
    key = name.replace("\\", "/").removeprefix("./")
    for part in key.split("/"):
        if (not part or part.endswith((" ", ".")) or part.lower() == "__pycache__"
                or re.search(r'[<>:"|?*\x00-\x1f\ud800-\udfff]', part)
                or _DEVICE.fullmatch(part.partition(".")[0].rstrip(" "))):
            raise ValueError(tr("server.libraryName"))
    return key


def library_path(folder: Path, name: str) -> Path:
    directory = folder
    for part in check_library_name(name).split("/"):
        directory /= part
        if (directory.is_symlink() or directory.resolve() != directory
                or (directory.exists() and not directory.is_dir())):
            raise ValueError(tr("server.libraryPath", name=name))
    file = directory / "diagram.json"
    if file.is_symlink() or (file.exists() and not file.is_file()):
        raise ValueError(tr("server.libraryPath", name=name))
    return file


def _read(file: Path, limit: int):
    if file.is_symlink() or not file.is_file():
        raise FileNotFoundError(file)
    with file.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(tr("server.diagramTooLarge"))
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError) as error:
        raise ValueError(tr("server.diagramRead")) from error
    return data, raw


def _items(level, *, embedded=False):
    """Visit blocks and wires in one file, including inline subsystems."""
    if (not isinstance(level, dict) or not isinstance(level.get("blocks"), list)
            or not isinstance(level.get("connections"), list)):
        raise ValueError(tr("server.diagramArrays"))
    for item in level["blocks"]:
        if not isinstance(item, dict):
            raise ValueError(tr("server.diagramRead"))
        yield item
        if "diagram" in item:
            if "library" in item and not embedded:
                raise ValueError(tr("server.libraryReference"))
            yield from _items(item["diagram"], embedded=embedded)
    yield from level["connections"]


def _apply_ids(level, ids):
    """Map file-local IDs, including wires to inline Ports. Referenced Ports belong to another file."""
    for block in level["blocks"]:
        block["id"] = ids[block["id"]]
        if "diagram" in block:
            _apply_ids(block["diagram"], ids)
    inline = {b["id"] for b in level["blocks"] if "diagram" in b}
    for wire in level["connections"]:
        wire["id"] = ids[wire["id"]]
        for end in (wire["from"], wire["to"]):
            end["block"] = ids[end["block"]]
            if end["block"] in inline:
                end["pin"] = ids[end["pin"]]


def _map_pins(level, maps):
    if maps:
        for wire in level["connections"]:
            for end in (wire["from"], wire["to"]):
                if end["block"] in maps:
                    end["pin"] = maps[end["block"]][end["pin"]]


def read_library(folder, name, limit=MAX_DIAGRAM_BYTES):
    try:
        data, raw = _read(library_path(folder, name), limit)
    except FileNotFoundError as error:
        raise ValueError(tr("server.libraryMissing", name=name)) from error
    if not isinstance(data, dict) or data.keys() != {"version", "blocks", "connections"}:
        raise ValueError(tr("server.libraryPath", name=name))
    return data, len(raw)


@lru_cache(maxsize=512)
def _is_library(folder, version):
    try:
        read_library(folder.parent, folder.name)
    except (ValueError, OSError):
        return False
    return True


def is_library(folder: Path) -> bool:
    """A subsystem file has no project settings and cannot be opened as a project."""
    if folder.is_symlink():
        return False
    try:
        stat = (folder / "diagram.json").lstat()
    except OSError:
        return False
    return _is_library(folder, (stat.st_ino, stat.st_size, stat.st_mtime_ns))


def is_project(folder: Path) -> bool:
    """Recognize a project root without loading its subsystems or running any code."""
    try:
        data, _ = _read(folder / "diagram.json", MAX_DIAGRAM_BYTES)
    except (ValueError, OSError):
        return False
    return (isinstance(data, dict) and "version" in data and isinstance(data.get("settings"), dict)
            and isinstance(data.get("blocks"), list) and isinstance(data.get("connections"), list))


def read_diagram_file(file: Path) -> tuple[dict, dict, bytes]:
    """Read a standalone editor export or a project root with relative libraries."""
    root, raw = _read(file, MAX_DIAGRAM_BYTES)
    # Editor exports already contain the library instances and their unique IDs.
    try:
        external = any("library" in item and "diagram" not in item
                       for item in _items(root, embedded=True))
    except (TypeError, RecursionError) as error:
        raise ValueError(tr("server.diagramRead")) from error
    data = root
    if external:
        data, _, _ = _expand_diagrams(
            file.parent.resolve(), root, MAX_DIAGRAM_BYTES - len(raw), None)
    return data, root, raw


def read_diagrams(folder: Path, *, max_bytes=MAX_DIAGRAM_BYTES, library=None):
    """Return the expanded diagram and its original files with file-local Port IDs."""
    folder = folder.resolve()
    if library is None:
        root, raw = _read(folder / "diagram.json", max_bytes)
        size = len(raw)
    else:
        library = check_library_name(library)
        root, size = read_library(folder, library, max_bytes)
    return _expand_diagrams(folder, root, max_bytes - size, library)


def _expand_diagrams(folder, root, remaining, library):
    used = set()
    sources = {}

    def expand_file(data, stack):
        nonlocal remaining
        ids = {}
        for item in _items(data):
            key = item["id"]
            if not isinstance(key, str) or not key.strip() or not key.isprintable():
                raise ValueError(tr("server.emptyId"))
            if key in ids:
                raise ValueError(tr("server.duplicateId"))
            # An ID needs a new spelling only if already used in another file or instance.
            new = key
            if key in used:
                new = f"@{len(used)}"
                while new in used:
                    new = "@" + new
            used.add(new)
            ids[key] = new
        if stack:
            _apply_ids(data, ids)

        def expand_level(level):
            nonlocal remaining
            maps = {}
            for block in level["blocks"]:
                if "library" in block:
                    name = check_library_name(block["library"])
                    if name in stack:
                        raise ValueError(tr("server.libraryCycle", name=name))
                    if name not in sources:
                        sources[name] = read_library(folder, name, remaining)
                    source, length = sources[name]
                    remaining -= length
                    if remaining < 0:
                        raise ValueError(tr("server.diagramTooLarge"))
                    child = deepcopy(source)
                    maps[block["id"]] = expand_file(child, stack + (name,))
                    block["diagram"] = child
                elif "diagram" in block:
                    expand_level(block["diagram"])
            _map_pins(level, maps)

        expand_level(data)
        return ids

    try:
        data = deepcopy(root) if any(
            "library" in item for item in _items(root)) else root
        expand_file(data, () if library is None else (library,))
    except (KeyError, TypeError, RecursionError) as error:
        raise ValueError(tr("server.diagramRead")) from error
    return data, root, {name: source for name, (source, _) in sources.items()}


def load_diagram(folder: Path, *, max_bytes=MAX_DIAGRAM_BYTES, library=None) -> dict:
    return read_diagrams(folder, max_bytes=max_bytes, library=library)[0]


def split_diagram(diagram: dict) -> tuple[dict, dict[str, dict]]:
    """Pack expanded instances. Outer wires on disk always name the definition's Port IDs."""
    definitions = {}
    names = {}

    def pack(level, stack):
        blocks, maps = [], {}
        for original in level["blocks"]:
            block = original.copy()
            blocks.append(block)
            if "diagram" not in block:
                continue
            if "library" not in block:
                block["diagram"] = pack(block["diagram"], stack)
                continue
            name = check_library_name(block["library"])
            if name in stack:
                raise ValueError(tr("server.libraryCycle", name=name))
            if names.setdefault(name.lower(), name) != name:
                raise ValueError(tr("server.libraryConflict", name=name))
            child = pack(block.pop("diagram"), stack + (name,))
            if name not in definitions:
                definitions[name] = child
                continue
            # Copies have different editor IDs but must describe the same ordered graph.
            definition = definitions[name]
            ids = {a["id"]: b["id"]
                   for a, b in zip(_items(child), _items(definition))}
            try:
                _apply_ids(child, ids)
            except KeyError as error:
                raise ValueError(
                    tr("server.libraryConflict", name=name)) from error
            if child != definition:
                raise ValueError(tr("server.libraryConflict", name=name))
            maps[block["id"]] = ids
        connections = [{**w, "from": w["from"].copy(), "to": w["to"].copy()}
                       for w in level["connections"]]
        packed = {**level, "blocks": blocks, "connections": connections}
        _map_pins(packed, maps)
        return packed

    return pack(diagram, ()), definitions


@lru_cache(maxsize=512)
def _references(file, version):
    data, _ = _read(file, MAX_DIAGRAM_BYTES)
    return tuple(check_library_name(b["library"]) for b in _items(data) if isinstance(b, dict) and "library" in b)


def library_files(folder: Path) -> tuple[Path, ...]:
    """Find transitive dependencies, re-reading only diagrams whose file version changed."""
    folder = folder.resolve()
    files = {}

    def visit(file, stack):
        stat = file.stat()
        for name in _references(file, (stat.st_ino, stat.st_size, stat.st_mtime_ns)):
            child = library_path(folder, name)
            if name in stack:
                raise ValueError(tr("server.libraryCycle", name=name))
            if name not in files:
                files[name] = child
                visit(child, stack + (name,))

    try:
        visit(folder / "diagram.json", ())
    except RecursionError as error:
        raise ValueError(tr("server.diagramRead")) from error
    return tuple(files.values())
