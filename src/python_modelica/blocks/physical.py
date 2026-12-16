"""Translate a multi-domain connection graph to a standalone SymPy module."""

import builtins
import keyword
import unicodedata

from ..codegen import render_module
from .electrical import COMPONENTS, validate_diagram


def _components(vertices, edges):
    """Label each connected component in vertex order, including isolated vertices."""
    neighbors = {vertex: [] for vertex in vertices}
    for a, b in edges:
        neighbors[a].append(b)
        neighbors[b].append(a)
    labels = {}
    index = 0
    for start in neighbors:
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


def _topology(blocks, connections):
    pins = [(b["id"], pin) for b in blocks for pin in COMPONENTS[b["type"]]["pins"]]
    wires = (
        ((w["from"]["block"], w["from"]["pin"]),
         (w["to"]["block"], w["to"]["pin"]))
        for w in connections
    )
    # Wiring determines which pins share a node. Component laws set potentials.
    return _components(pins, wires)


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


def render_physical_module(diagram: dict, project_name: str = "project") -> str:
    """Render validated blocks and numbers, with a safe class name for the folder."""
    validate_diagram(diagram)
    blocks = diagram["blocks"]
    node = _topology(blocks, diagram["connections"])
    nodes = {}
    parts = []
    field_names = {b["name"] for b in blocks}
    for block in blocks:
        spec = COMPONENTS[block["type"]]
        pins = {pin: node[block["id"], pin] for pin in spec["pins"]}
        for pin, index in pins.items():
            nodes[index] = spec["pinDomains"][pin]
        params = {key["name"]: block["parameters"][key["name"]]
                  for key in spec["parameters"]}
        name = block["name"]
        field_name = name
        if keyword.iskeyword(name) or name.startswith("__") or name == "_field":
            field_name = _available_name("_Block_" + name, field_names)
        initial = spec["initial"] | block.get("initial", {})
        parts.append({
            "name": name, "class_name": _class_name(name),
            "field_name": field_name,
            "type": block["type"], "modelica_class": spec["modelicaClass"],
            "p": pins["p"], "n": pins.get("n"), "heat": pins.get("heatPort"),
            "electrical": spec["pinDomains"]["p"] == "electrical",
            "parameters": params, "initial": {k: float(v) for k, v in initial.items()},
        })
    # A field named R1_parameters would otherwise mask R1's default factory.
    used = {p[key] for p in parts for key in ("field_name", "class_name")}
    aggregate = _available_name(_project_identifier(project_name) + "_parameters", used)
    for part in parts:
        part["parameter_class"] = _available_name(part["name"] + "_parameters", used)
    return render_module("diagram_to_sympy_physical.py", parts=parts, nodes=nodes, aggregate=aggregate)
