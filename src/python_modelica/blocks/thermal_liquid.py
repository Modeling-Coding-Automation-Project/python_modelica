"""Incompressible liquid with advective heat transport and constant water properties."""

import numpy as np


DOMAIN = "thermalLiquid"
STORAGE = {"TLChamber", "TLPipe"}
_RESISTANCE = ("R", "Pa·s/m³", 1e9, "positive")
_SPECS = (
    ("Sources", "TLReservoir", "TLRes", ("pressure", "Pa", 100000), ("temperature", "K", 293.15, "nonnegative")),
    ("Sources", "TLFlowSource", "TLFlow", ("flowRate", "m³/s", .0001)),
    ("Sources", "TLPump", "TLPump", ("pressureRise", "Pa", 100000)),
    ("Basic", "TLResistance", "TLR", _RESISTANCE),
    ("Basic", "TLValve", "TLValve", _RESISTANCE, ("opening", "", 1, "fraction")),
    ("Lines", "TLPipe", "TLPipe", ("D", "m", .01, "positive"), ("L", "m", 1, "positive"),
     ("viscosity", "Pa·s", .001, "positive")),
    ("Volumes", "TLChamber", "TLTank", ("V", "m³", .001, "positive")),
)
PORTS = {kind: ("A",) if kind == "TLReservoir" else ("A", "B") for _, kind, *_ in _SPECS}
SIGNALS = {
    kind: {**{key + pin: unit for pin in ports for key, unit in
              (("p", "Pa"), ("q", "m³/s"), ("T", "K"), ("H", "W"))},
           **({"T": "K"} if kind in STORAGE else {}),
           **({"Q_flow": "W"} if kind == "TLChamber" else {})}
    for kind, ports in PORTS.items()
}


def components(component):
    for group, kind, prefix, *parameters in _SPECS:
        measurements = {k: unit for k, unit in SIGNALS[kind].items() if k != "T"}
        yield component(f"ThermalLiquid.{group}", kind, prefix, *parameters,
                        pins=PORTS[kind], measurements=measurements)


def _streams(nodes, branches):
    """Mix incoming streams at junctions, then pick the actual stream at each port.

    The directed network changes on flow reversal. An adiabatic link carries
    the upstream node temperature. A storage element supplies its own outlet.
    """
    matrix = np.zeros((nodes, nodes))
    heat = np.zeros(nodes)
    for a, b, flow, stores, temperature in branches:
        a, b = int(a), int(b)
        start, end = (a, b) if flow > 0 else (b, a)
        if end < 0 or flow == 0:  # A reservoir accepting liquid has no downstream node.
            continue
        matrix[end, end] += abs(flow)
        if stores:
            heat[end] += abs(flow) * temperature
        else:
            matrix[end, start] -= abs(flow)

    # Isolated nodes and closed loops without liquid inventory have no
    # temperature datum. Pick 20 °C for the undetermined part only.
    idle = ~matrix.any(axis=1)
    matrix[idle, idle] = 1
    heat[idle] = 293.15
    try:
        mixed = np.linalg.solve(matrix, heat)
    except np.linalg.LinAlgError:
        mixed = 293.15 + np.linalg.lstsq(matrix, heat - 293.15 * matrix.sum(axis=1), rcond=None)[0]

    actual = []
    for a, b, flow, stores, temperature in branches:
        a, b = int(a), int(b)
        if stores:
            actual.append(mixed[a] if flow > 0 else temperature)
            if b >= 0:
                actual.append(mixed[b] if flow < 0 else temperature)
        elif flow == 0:
            actual.extend((mixed[a], mixed[b]))
        else:
            upstream = mixed[a if flow > 0 else b]
            actual.extend((upstream, upstream))
    return actual


def stream_temperatures(nodes, *fields):
    """Accept a single integration stage or vectorized SymPy observations."""
    if all(np.ndim(value) == 0 for value in fields):
        return _streams(nodes, np.asarray(fields, dtype=float).reshape(-1, 5))
    rows = np.stack(np.broadcast_arrays(*fields), axis=-1)
    return np.asarray([_streams(nodes, row.reshape(-1, 5)) for row in rows]).T
