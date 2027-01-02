"""Electrical and three-phase transmission lines, sources and passive branches."""

from ..i18n import tr


LINES = ("TransmissionLine", "ThreePhaseTransmissionLine")
LOADS = ("DeltaConnectedLoad", "WyeConnectedLoad")
RLC = (*LOADS, "ThreePhaseRLC")
SOURCE = "ThreePhaseVoltageSource"
PHASE_SIGNALS = {key + phase: unit for key,
                 unit in (("v", "V"), ("i", "A")) for phase in "abc"}
MEASUREMENTS = {
    **dict.fromkeys((*RLC, SOURCE), PHASE_SIGNALS),
    "TransmissionLine": {"v1": "V", "i1": "A", "v2": "V", "i2": "A"},
    "ThreePhaseTransmissionLine": {**PHASE_SIGNALS, **{k + "2": v for k, v in PHASE_SIGNALS.items()}},
}
INITIAL = {key + phase: 0 for key in ("iL", "vC") for phase in "abc"}
OPTIONS = {"loadMode": (0, 1, 2), "rlcMode": (
    0, 1), "steadyState": (0, 1), "lineModel": (0, 1)}


def line(component, three_phase):
    # Per-metre data. The input tap refers the whole ladder to the output side.
    parameters = [
        ("model", "", 0, "lineModel"), ("length", "m", 50000, "positive"),
        ("sections", "", 1, "lineSections"), ("R", "Ω/m", 0.0001, "nonnegative"),
        ("L", "H/m", 1e-6, "nonnegative"), ("C", "F/m", 0, "nonnegative"),
        ("G", "S/m", 0, "nonnegative"),
    ]
    if three_phase:
        return component("ThreePhase.Basic", LINES[1], "TL3ph", *parameters,
                         ("tap", "", 1, "positive"), pins=("abc", "out"))
    return component("Electrical.Analog.Basic", LINES[0], "TL", *parameters, pins=("p1", "n1", "p2", "n2"))


def components(component):
    impedance = (("R", "Ω", 10, "nonnegative"), ("L", "H", 0, "nonnegative"),
                 ("C", "F", 0, "nonnegative"))
    rated = (("V", "V", 400, "positive"), ("f", "Hz", 60, "positive"),
             ("P", "W", 1000, "nonnegative"), ("Q", "var", 0))
    for kind, prefix, pins in (("DeltaConnectedLoad", "DeltaLoad", ("abc",)),
                               ("WyeConnectedLoad", "YLoad", ("abc", "n"))):
        yield component("ThreePhase.Basic", kind, prefix, ("mode", "", 0, "loadMode"),
                        *impedance, *rated, pins=pins)
    yield component("ThreePhase.Basic", "ThreePhaseRLC", "RLC", ("mode", "", 0, "rlcMode"),
                    *impedance, pins=("abc", "out"))
    yield line(component, True)
    yield component("ThreePhase.Sources", SOURCE, "Vac3ph", ("V", "V", 400, "nonnegative"),
                    ("f", "Hz", 60, "positive"), ("phase", "rad", 0),
                    ("steadyState", "", 0, "steadyState"), pins=("abc", "n"))


def validate(kind, name, params):
    if kind in RLC:
        keys = "PQ" if params["mode"] == 2 else "RLC"
        if not any(params[k] for k in keys):
            raise ValueError(tr("server.emptyImpedance",
                             name=name, keys=", ".join(keys)))
    if kind in LINES and not (params["R"] or params["L"]):
        raise ValueError(tr("server.emptyImpedance", name=name, keys="R, L"))


def steady_buses(parts, grounded):
    """Recover ordered, intact ABC buses from the flattened scalar pin topology."""
    if not any(p["type"] == SOURCE and p["parameters"]["steadyState"] for p in parts):
        return None
    buses = {}
    neutrals = set()
    earth = set(grounded)
    grounded_buses = set()
    terminals = {}
    frequencies = set()
    for part in parts:
        kind, pins, params = part["type"], part["pins"], part["parameters"]
        if kind == "Ground":
            neutrals.add(pins["p"])
            continue
        if kind not in MEASUREMENTS or kind == "TransmissionLine":
            return False
        if kind == SOURCE:
            if not params["steadyState"]:
                return False
            frequencies.add(params["f"])
        if "n" in pins:
            neutrals.add(pins["n"])
        ports = []
        for suffix in (("", "out") if "aout" in pins else ("",)):
            bus = tuple(pins[phase + suffix] for phase in "abc")
            index = buses.setdefault(bus, len(buses))
            if earth.intersection(bus):
                if not earth.issuperset(bus) or kind == SOURCE:
                    return False
                grounded_buses.add(index)
            ports.append(index)
        terminals[part["name"]] = tuple(ports)
    # A phase permutation or a tap from one conductor requires the time-domain solver.
    conductors = {pin for bus in buses for pin in bus}
    if len(frequencies) != 1 or len(conductors) != 3 * len(buses) or conductors & neutrals:
        return False
    return {"ports": terminals, "grounded": sorted(grounded_buses), "nodes": list(buses)}


def reference_nodes(parts, nodes, grounded):
    """Use one star point as the datum of each otherwise floating source island."""
    neighbors = {}
    references = set(grounded)
    for part in parts:
        pins = part["pins"]
        if part["type"] == "Ground":
            references.add(pins["p"])
        # Neither a shared mechanical shaft nor an isolated transformer
        # winding provides an electrical reference to another circuit.
        if part["type"] in ("Transformer", "NonlinearTransformer", "DCDCConverter"):
            secondary = tuple(pins[key]
                              for key in ("p2", "n2", "ct") if key in pins)
            groups = [(pins["p1"], pins["n1"]), secondary]
        else:
            groups = [tuple(node for node in pins.values()
                            if nodes[node] == "electrical")]
        for terminals in groups:
            for node in terminals:
                neighbors.setdefault(node, set()).update(terminals)
    for part in parts:
        if part["type"] != SOURCE:
            continue
        neutral = part["pins"]["n"]
        if neutral in references:
            continue
        pending = [neutral]
        island = set()
        while pending:
            node = pending.pop()
            if node not in island:
                island.add(node)
                pending.extend(neighbors[node])
        if island.isdisjoint(references):
            grounded.append(neutral)
        references.update(island)


def line_internals(kind, sections):
    """Branch current and intermediate shunt voltage for each line section."""
    for phase in ("abc" if kind == "ThreePhaseTransmissionLine" else ("",)):
        for j in range(int(sections)):
            yield f"iLine{phase}_{j}"
            if j:
                yield f"vLine{phase}_{j}"
