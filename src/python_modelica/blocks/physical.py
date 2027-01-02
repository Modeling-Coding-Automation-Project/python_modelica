"""Translate a multi-domain connection graph to a standalone SymPy module."""

import builtins
from collections import Counter, defaultdict
import keyword
import unicodedata

from ..codegen import render_module
from ..i18n import tr
from ..meshes import load_mesh, mesh_file
from . import (battery, gas, gears, generic_engine, linear_drives, liquid, magnetics, nonlinear_mechanics, power, propeller, sensors,
               thermal_liquid, tire, torque_converter, two_phase)
from .refrigerants import get_fluid
from .electrical import (
    AC_MOTOR_MEASUREMENTS, COMPONENTS, DRIVELINE_PINS, FLUID_HEAT_PORTS, THREE_PHASE_ROUTING, active_blocks, block_parameters,
    electrical_model, physical_blocks, python_paths, validate_diagram,
)
from .igbt import IC, VCE
from .mechanics import plan_motions


def _conductors(identifier, pin, domain):
    if domain == "threePhase":
        return tuple((identifier, pin, phase) for phase in "abc")
    return ((identifier, pin),)


def _edges(diagram, grounded):
    # Wires remain in the editable diagram. Never let several wires on an
    # inactive terminal join otherwise independent physical nodes.
    terminals = {}
    for block in active_blocks(diagram):
        key, kind = block["id"], block["type"]
        if kind == "Subsystem":
            # Each external pin aliases the conductors of its inner Port.
            for port in active_blocks(block["diagram"]):
                if port["type"] == "Port":
                    terminals[key, port["id"]] = _conductors(
                        port["id"], "p", port.get("domain"))
            yield from _edges(block["diagram"], grounded)
            continue
        domains = {"p": block.get(
            "domain")} if kind == "Port" else COMPONENTS[kind]["pinDomains"]
        for pin, domain in domains.items():
            terminals[key, pin] = _conductors(key, pin, domain)
        if kind in sensors.SPECS:
            yield from zip(terminals[key, "p"], terminals[key, "n"], strict=True)
        if kind == "TransmissionLine":
            # Both ends share the shielding conductor.
            yield (key, "n1"), (key, "n2")
        if kind == "PhaseSplitter":
            for phase, conductor in zip("abc", terminals[key, "abc"], strict=True):
                terminals[key, phase] = (conductor,)
        elif kind == "PhasePermute":
            # 231 connects output a,b,c to input b,c,a, in either flow direction.
            order = str(int(block["parameters"]["order"]))
            terminals[key, "out"] = tuple(
                terminals[key, "abc"][int(i) - 1] for i in order)
        elif kind == "GroundedNeutral":
            grounded.update(terminals[key, "abc"])
    for wire in diagram["connections"]:
        a, b = ((wire[key]["block"], wire[key]["pin"])
                for key in ("from", "to"))
        if a in terminals and b in terminals:
            yield from zip(terminals[a], terminals[b], strict=True)


def _physical_pins(block):
    for pin, domain in COMPONENTS[block["type"]]["pinDomains"].items():
        for conductor in _conductors(block["id"], pin, domain):
            if domain == "threePhase":
                # The two ends of a winding use a,b,c and a2,b2,c2.
                yield conductor, conductor[-1] + pin.removeprefix("abc"), "electrical"
            else:
                yield conductor, pin, domain


def _topology(blocks, diagram):
    """Traverse ports as wires, numbering only nodes that have physical pins."""
    neighbors = defaultdict(list)
    grounded = set()
    for a, b in _edges(diagram, grounded):
        neighbors[a].append(b)
        neighbors[b].append(a)
    labels = {}
    index = 0
    pins = (conductor for block in blocks for conductor,
            _, _ in _physical_pins(block))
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
    return labels, neighbors, grounded


def _probe(block, labels, neighbors, grounded, pins, nodes):
    name, kind = block["name"], block["type"]
    spec = COMPONENTS[kind]
    domain = spec["pinDomains"]["p"]
    ports = (_conductors(block["id"], key, domain)
             for key in ("p", "n", "ref"))
    branches = [sensors.branch(neighbors, grounded, labels, pins, *wire)
                for wire in zip(*ports, strict=True)]
    result = dict(name=name, type=kind, domain=domain, modelica_class=spec["modelicaClass"],
                  parameters=block_parameters(block),
                  signals=spec["measurements"], phases=branches, **branches[0])
    if any(b["bypass"] for b in branches):
        result["error"] = repr(tr("server.sensorBypass", name=name))
    # Some unconnected terminals (e.g. an internal star point) do not
    # expose a physical node. Observing them must not enable that terminal.
    elif any(b["node"] not in nodes or (b["ref"] is not None and b["ref"] not in nodes)
             for b in branches):
        result["error"] = repr(tr("server.sensorUnconnected", name=name))
    if kind == "MultiBodySensor":
        result["descriptor"] = {k: result[k] for k in (
            "name", "type", "node", "ref", "downstream")}
    return result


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
            if kind == "Port" or kind in THREE_PHASE_ROUTING:
                continue
            name = prefix + block["name"]
            item = {"name": name,
                    "type": kind} if kind == "Subsystem" else by_name[name]
            # Full dotted names identify blocks. Only Python class names need
            # flattening and disambiguation (e.g. A_B.C versus A.B_C).
            stem = name.replace(".", "_")
            cls = _class_name(stem)
            item["class_name"] = cls if cls == name else _available_name(
                cls, used)
            item["parameter_class"] = _available_name(
                stem + "_parameters", used)
            item["path"] = paths[name]
            item["field_name"] = paths[name].rsplit(".", 1)[-1]
            children.append(item)
            if kind == "Subsystem":
                visit(block["diagram"], item, name + ".")
        group["children"] = children
        # Emit children before their parents' default factories.
        groups.append(group)

    visit(diagram, root, "")
    return groups


def physical_parts(diagram, *, meshes=None):
    """Resolve the same validated node topology for code generation and 3D previews."""
    parts, nodes, _ = _physical_parts(diagram, meshes)
    return parts, nodes


def _physical_parts(diagram, meshes, probes=None):
    components = list(physical_blocks(diagram))
    blocks = [b for b in components if b["type"]
              not in THREE_PHASE_ROUTING and b["type"] not in sensors.SPECS]
    node, neighbors, earth = _topology(blocks, diagram)
    grounded = sorted({node[pin] for pin in earth if pin in node})
    nodes = {}
    parts = []
    models = {}
    for block in blocks:
        spec = COMPONENTS[block["type"]]
        pins = {}
        for conductor, pin, domain in _physical_pins(block):
            pins[pin] = node[conductor]
            nodes[pins[pin]] = domain
        params = block_parameters(block)
        initial = spec["initial"].copy()
        if block["type"] in two_phase.STORAGE:
            fluid = get_fluid(diagram["settings"].get(
                "two_phase_fluid", "Water"))
            if block["type"] == "TPChamber":
                initial["h"] = fluid.h
            else:
                initial["U"] = fluid.U
        initial.update(block.get("initial", {}))
        parts.append({
            "name": block["name"],
            "type": block["type"], "modelica_class": spec["modelicaClass"],
            "pins": pins,
            "domain": next(iter(spec["pinDomains"].values())),
            "parameters": params, "initial": {k: float(v) for k, v in initial.items()},
        })
        if "mesh" in block:
            name = block["mesh"]
            if meshes is None:
                file = mesh_file(None, name, bundled=True)
                if file is None:
                    raise ValueError(tr("server.meshMissing", name=name))
                mesh = load_mesh(file)
            else:
                mesh = meshes[name]
            models[name] = mesh
            parts[-1].update(mesh=name, mesh_points=mesh.points)
            for axis, length in zip("XYZ", mesh.size):
                params["length" + axis] = length
    road_nodes = {part["pins"]["frame_a"]
                  for part in parts if part["type"] in tire.SPATIAL}
    contact_nodes = {
        n for part in parts if part["type"] == "ContactForce" for n in part["pins"].values()}
    if models and (road_nodes or contact_nodes):
        from ..simulations.contact import contact_shapes
        shapes = contact_shapes(parts)
        roads = {s.body for node in road_nodes for s in shapes.get(
            node, ()) if s.kind == "import"}
        contacts = {s.body for node in contact_nodes for s in shapes.get(
            node, ()) if s.kind == "import"}
        surfaces = {}
        for part in parts:
            if part["name"] in roads:
                part["road_surface"] = models[part["mesh"]].road_surface
            if part["name"] in contacts and (mode := part["parameters"].get("contactShape")):
                key = part["mesh"], mode
                if key not in surfaces:
                    surfaces[key] = models[part["mesh"]
                                           ].contact_surface(road=mode == 1)
                if surfaces[key] is None:
                    raise ValueError(
                        tr("server.noContactSurface", name=part["name"]))
                part["contact_surface"] = surfaces[key]
    # A dangling Port or unused splitter does not terminate a circuit.
    terminals = Counter(
        index for part in parts for index in part["pins"].values())
    terminals.update(grounded)
    for part in parts:
        pins = part["pins"]
        if part["type"] == "GasCombustor":
            part["fuel_connected"] = terminals[pins["fuel"]] > 1
        if part["type"] == "DCDCConverter" and terminals[pins["heatPort"]] == 1:
            part["ambient_sink"] = True
        if part["type"] in FLUID_HEAT_PORTS:
            part["heat_connected"] = terminals[pins["heatPort"]] > 1
        elif part["type"] == "PropellerForce":
            part["diameter"] = propeller.diameter(part, parts, models)
        elif part["type"] == "StepperMotor":
            part["open_phases"] = []
            for phase in "ab":
                p, n = pins[phase + "p"], pins[phase + "n"]
                if terminals[p] == 1 or terminals[n] == 1:
                    part["open_phases"].append(phase)
                if terminals[p] == terminals[n] == 1:
                    # Local voltage datum for an isolated winding.
                    grounded.append(n)
        elif part["type"] in AC_MOTOR_MEASUREMENTS:
            # An exposed second end replaces the internal star connection.
            ends = ("a2", "b2", "c2")
            exposed = any(terminals[pins[p]] > 1 for p in ends)
            if exposed and terminals[pins["n"]] > 1:
                raise ValueError(tr("server.motorNeutral", name=part["name"]))
            part["floating_neutral"] = not exposed and terminals[pins["n"]] == 1
            part["open_circuit"] = not exposed and all(
                terminals[pins[p]] == 1 for p in "abc")
            for pin in (("n",) if exposed else ends):
                del nodes[pins.pop(pin)]
        elif part["type"] == "Comparator":
            part["internal_input"] = terminals[pins["p"]] == 1
            if terminals[pins["ref"]] == 1:
                del nodes[pins.pop("ref")]
    if probes is not None and any(b["type"] in sensors.SPECS for b in components):
        pins = {wire: (b["name"], pin)
                for b in blocks for wire, pin, _ in _physical_pins(b)}
        probes.extend(_probe(b, node, neighbors, earth, pins, nodes)
                      for b in components if b["type"] in sensors.SPECS)
    return parts, nodes, grounded


def mechanical_plan(parts, nodes):
    """Include multi-domain devices in the same 1D coordinate tree as the flanges."""
    mechanical = [part for part in parts
                  if any(nodes[n] in ("translational", "rotational") for n in part["pins"].values())]
    return mechanical, plan_motions(mechanical)


def _fixed_temperatures(parts):
    """An ideal temperature source fixes a difference, so follow it from thermal ground."""
    fixed = {p["pins"]["p"] for p in parts if p["type"] == "ThermalReference"}
    links = defaultdict(list)
    for part in parts:
        if part["type"] == "TemperatureSource":
            a, b = part["pins"]["p"], part["pins"]["n"]
            links[a].append(b)
            links[b].append(a)
    stack = list(fixed)
    while stack:
        for neighbor in links[stack.pop()]:
            if neighbor not in fixed:
                fixed.add(neighbor)
                stack.append(neighbor)
    return fixed


def render_physical_module(diagram: dict, project_name: str = "project", *, meshes=None) -> str:
    """Render validated blocks and numbers, with a safe class name for the folder."""
    validate_diagram(diagram)
    probes = []
    parts, nodes, grounded = _physical_parts(diagram, meshes, probes)
    cells = [p for p in parts if p["type"] == "BatteryCell"]
    tables, indices = battery.table_pool(p["parameters"] for p in cells)
    for i, part in enumerate(cells):
        # The cell law takes a small integer index. The lookup data belong to
        # the parameter dataclass, not to the scalar symbolic equations.
        part.update(cell_index=i, table_index=indices[i])
        for key in battery.TABLES:
            del part["parameters"][key]
    converters = [p for p in parts if p["type"] == "TorqueConverter"]
    for i, part in enumerate(converters):
        part["converter_index"] = i
        part["parameter_vectors"] = {key: tuple(
            part["parameters"].pop(key)) for key in torque_converter.VECTORS}
    curves = [p for p in parts if p["type"] in nonlinear_mechanics.MODELS]
    for i, part in enumerate(curves):
        part["curve_index"] = i
        part["parameter_vectors"] = {key: tuple(
            part["parameters"].pop(key)) for key in nonlinear_mechanics.VECTORS}
    trains = [p for p in parts if p["type"] in DRIVELINE_PINS]
    # Engines and gears share shaft equations but use independent lookup tables.
    engines = [p for p in trains if p["type"] == "GenericEngine"]
    for index, part in enumerate(engines):
        params = part["parameters"]
        part["drive_index"] = index
        part["linear_pin"] = None
        part["engine_states"] = generic_engine.state_initials(params)
        part["driveline"] = generic_engine.MEASUREMENTS | part["engine_states"]
        part["parameter_vectors"] = {key: tuple(tuple(v) if isinstance(v, list) else v for v in params.pop(key))
                                     for key in generic_engine.VECTORS}
    for index, part in enumerate(p for p in trains if p["type"] != "GenericEngine"):
        params = part["parameters"]
        part["drive_index"] = index
        part["linear_pin"] = linear_drives.LINEAR_PIN.get(part["type"])
        vectors = linear_drives.VECTORS if part["linear_pin"] else gears.VECTORS
        part["parameter_vectors"] = {key: tuple(
            params.pop(key)) for key in vectors if key in params}
        part["driveline"] = COMPONENTS[part["type"]]["measurements"]
        if part["type"] in tire.ROTATIONAL and params.get("relaxationX"):
            part["driveline"] = part["driveline"] | {"treadSlip": ""}
    fluids = {fluid.DOMAIN: fluid for fluid in (
        gas, thermal_liquid, two_phase)}
    for part in parts:
        part["model"] = electrical_model(part["type"])
        if part["type"] in ("FrictionClutch", "TorqueConverter", "VariableRatioTransmission"):
            part["driveline"] = COMPONENTS[part["type"]]["measurements"]
        if part["type"] in magnetics.MODELS:
            part["parameter_vectors"] = {key: tuple(
                part["parameters"].pop(key)) for key in magnetics.VECTORS}
        if part["type"] == "FlexibleBeam":
            part["parameter_vectors"] = {key: tuple(map(tuple, part["parameters"].pop(key)))
                                         for key in ("initialRotations", "initialStrains")}
        if part["domain"] in fluids:
            fluid = fluids[part["domain"]]
            part["fluid_ports"] = fluid.PORTS[part["type"]]
            part["fluid_signals"] = fluid.SIGNALS[part["type"]]
        if part["type"] in liquid.SIGNALS:
            part["liquid_ports"] = liquid.PORTS[part["type"]]
            part["liquid_signals"] = liquid.SIGNALS[part["type"]]
    steady = power.steady_buses(parts, grounded)
    if steady is None and any(p["type"] == power.SOURCE for p in parts):
        power.reference_nodes(parts, nodes, grounded)
    groups = _structures(diagram, parts + probes, project_name)
    mechanical, motions = mechanical_plan(parts, nodes)
    # The heat-port temperature of a two-phase storage is a nonlinear
    # function of its energy. Directly tying two storage temperatures
    # together would require differentiating this algebraic constraint.
    heat_stores = Counter(p["pins"]["heatPort"]
                          for p in parts if "heat_connected" in p)
    heat_stores.update(p["pins"]["p"]
                       for p in parts if p["type"] == "ThermalMass")
    heat_conflict = next((p for p in parts if p["type"] in two_phase.STORAGE
                          and heat_stores[p["pins"]["heatPort"]] > 1), None)
    if heat_stores:
        fixed = _fixed_temperatures(parts)
        for part in parts:
            if "heat_connected" in part and part["pins"]["heatPort"] in fixed:
                part["heat_clamp"] = repr(
                    tr("server.delayedHeatClamp", name=part["name"]))
    return render_module("diagram_to_sympy_physical.py", parts=parts, nodes=nodes, groups=groups, sensors=probes,
                         battery_tables=tables, battery_keys=tuple(
                             battery.TABLES),
                         heat_conflict=heat_conflict and repr(
                             tr("server.waterThermalLink", name=heat_conflict["name"])),
                         mechanical=mechanical, motions=motions, tire_types=tire.ROTATIONAL, gears=trains, engines=engines, grounded_phases=grounded,
                         power_measurements=power.MEASUREMENTS, steady=steady,
                         isothermal_liquid=diagram["settings"].get(
                             "isothermal_liquid", {"fluid": "Water"}),
                         gear_error=repr(tr("server.gearConstraint")),
                         gas_node_error=repr(tr("server.gasNode")),
                         gas_conflict=repr(tr("server.gasConflict")),
                         gas_intake_loop=repr(tr("server.gasIntakeLoop")),
                         pressure_conflict=repr(
                             tr("server.liquidPressureConflict")),
                         singular_grid=repr(tr("server.singularGrid")), invalid_grid=repr(tr("server.steadyGrid")),
                         motor_measurements=AC_MOTOR_MEASUREMENTS, igbt_curve=tuple(zip(VCE, IC)))
