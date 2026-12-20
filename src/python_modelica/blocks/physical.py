"""Translate a multi-domain connection graph to a standalone SymPy module."""

import builtins
from collections import Counter, defaultdict
import keyword
import unicodedata

from ..codegen import render_module
from .electrical import COMPONENTS, PORT, active_blocks, physical_blocks, python_paths, validate_diagram
from .igbt import IC, VCE
from .mechanics import plan_motions


def _edges(diagram):
    # Wires remain in the editable diagram. Never let several wires on an
    # inactive terminal join otherwise independent physical nodes.
    terminals = set()
    for block in active_blocks(diagram):
        if block["type"] != "Subsystem":
            spec = PORT if block["type"] == "Port" else COMPONENTS[block["type"]]
            terminals.update((block["id"], pin) for pin in spec["pins"])
            continue
        child = block["diagram"]
        # An external pin and its corresponding internal Port are one node.
        for port in active_blocks(child):
            if port["type"] == "Port":
                external = (block["id"], port["id"])
                terminals.add(external)
                yield external, (port["id"], "p")
        yield from _edges(child)
    for wire in diagram["connections"]:
        a, b = ((wire[key]["block"], wire[key]["pin"]) for key in ("from", "to"))
        if a in terminals and b in terminals:
            yield a, b


def _topology(blocks, diagram):
    """Traverse ports as wires, numbering only nodes that have physical pins."""
    neighbors = defaultdict(list)
    for a, b in _edges(diagram):
        neighbors[a].append(b)
        neighbors[b].append(a)
    labels = {}
    index = 0
    pins = ((b["id"], pin) for b in blocks for pin in COMPONENTS[b["type"]]["pins"])
    for start in pins:
        if start in labels:
            continue
        stack = [start]
        labels[start] = index
        while stack:
            for other in neighbors[stack.pop()]:
                if other not in labels:
                    labels[other] = index
                    stack.append(other)
        index += 1
    return labels


def _class_name(name: str) -> str:
    # Modelica identifiers can shadow Python keywords, builtins or module globals.
    if (name.startswith("_") or keyword.iskeyword(name) or hasattr(builtins, name)
            or name in {"self", "t", "sp", "dataclass", "DelaySteps", "DiagramToSympyPhysical"}):
        return "_Block_" + name
    return name


def _project_identifier(name: str) -> str:
    # Match Python's identifier normalization before checking for collisions.
    name = unicodedata.normalize("NFKC", name)
    name = "".join(c if ("_" + c).isidentifier() else "_" for c in name)
    return name if name.isidentifier() else "Project_" + name


def _available_name(candidate: str, used: set[str]) -> str:
    while candidate.startswith("__") or candidate in used:
        candidate = "_Block_" + candidate
    used.add(candidate)
    return candidate


def _structures(diagram, parts, project_name):
    """Prepare matching dataclasses for the component and parameter trees."""
    paths = python_paths(diagram)
    # A field such as R1_parameters must not hide another field's factory.
    used = {path.rsplit(".", 1)[-1] for path in paths.values()}
    project = _project_identifier(project_name)
    root = {
        "class_name": _available_name(project + "_components", used),
        "parameter_class": _available_name(project + "_parameters", used),
    }
    by_name = {part["name"]: part for part in parts}
    groups = []

    def visit(level, group, prefix):
        children = []
        for block in active_blocks(level):
            kind = block["type"]
            if kind == "Port":
                continue
            name = prefix + block["name"]
            item = {"name": name, "type": kind} if kind == "Subsystem" else by_name[name]
            # Full dotted names identify blocks. Only Python class names need
            # flattening and disambiguation (e.g. A_B.C versus A.B_C).
            stem = name.replace(".", "_")
            cls = _class_name(stem)
            item["class_name"] = cls if cls == name else _available_name(cls, used)
            item["parameter_class"] = _available_name(stem + "_parameters", used)
            item["path"] = paths[name]
            item["field_name"] = paths[name].rsplit(".", 1)[-1]
            children.append(item)
            if kind == "Subsystem":
                visit(block["diagram"], item, name + ".")
        group["children"] = children
        groups.append(group)  # Emit children before their parents' default factories.

    visit(diagram, root, "")
    return groups


def physical_parts(diagram):
    """Resolve the same validated node topology for code generation and 3D previews."""
    blocks = list(physical_blocks(diagram))
    node = _topology(blocks, diagram)
    nodes = {}
    parts = []
    for block in blocks:
        spec = COMPONENTS[block["type"]]
        pins = {pin: node[block["id"], pin] for pin in spec["pins"]}
        for pin, index in pins.items():
            nodes[index] = spec["pinDomains"][pin]
        params = {key["name"]: block["parameters"].get(key["name"], key["default"])
                  for key in spec["parameters"]}
        initial = spec["initial"] | block.get("initial", {})
        parts.append({
            "name": block["name"],
            "type": block["type"], "modelica_class": spec["modelicaClass"],
            "pins": pins,
            "domain": next(iter(spec["pinDomains"].values())),
            "parameters": params, "initial": {k: float(v) for k, v in initial.items()},
        })
    return parts, nodes


def mechanical_plan(parts, nodes):
    """Include multi-domain devices in the same 1D coordinate tree as the flanges."""
    mechanical = [part for part in parts
                  if any(nodes[n] in ("translational", "rotational") for n in part["pins"].values())]
    return mechanical, plan_motions(mechanical)


def render_physical_module(diagram: dict, project_name: str = "project") -> str:
    """Render validated blocks and numbers, with a safe class name for the folder."""
    validate_diagram(diagram)
    parts, nodes = physical_parts(diagram)
    # Only physical terminals count, even when the input crosses subsystem ports.
    terminals = Counter(node for part in parts for node in part["pins"].values())
    for part in parts:
        if part["type"] == "Comparator":
            part["internal_input"] = terminals[part["pins"]["p"]] == 1
            # An open reference retains the original ground-referenced output.
            if terminals[part["pins"]["ref"]] == 1:
                del nodes[part["pins"].pop("ref")]
    groups = _structures(diagram, parts, project_name)
    mechanical, motions = mechanical_plan(parts, nodes)
    return render_module("diagram_to_sympy_physical.py", parts=parts, nodes=nodes, groups=groups,
                         mechanical=mechanical, motions=motions, igbt_curve=tuple(zip(VCE, IC)))
