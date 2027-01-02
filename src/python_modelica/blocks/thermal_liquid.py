"""Incompressible liquid with advective heat transport and project-specific properties."""

import numpy as np


DOMAIN = "thermalLiquid"
STORAGE = {"TLChamber", "TLPipe"}
FLANGES = {"TLMechanicalValve": "translational",
           "TLHydraulicMotor": "rotational"}
_RESISTANCE = ("R", "Pa·s/m³", 1e9, "positive")
_SPECS = (
    ("Sources", "TLReservoir", "TLRes", ("pressure", "Pa", 100000),
     ("temperature", "K", 293.15, "nonnegative")),
    ("Sources", "TLFlowSource", "TLFlow", ("flowRate", "m³/s", .0001)),
    ("Sources", "TLPump", "TLPump", ("pressureRise", "Pa", 100000)),
    ("Basic", "TLResistance", "TLR", _RESISTANCE),
    ("Basic", "TLValve", "TLValve", _RESISTANCE, ("opening", "", 1, "fraction")),
    ("Basic", "TLMechanicalValve", "TLThrottle",
     _RESISTANCE, ("stroke", "m", .1, "positive")),
    ("Basic", "TLHydraulicMotor", "TLMotor", ("Dconst", "m³/rev", 2e-5, "positive"),
     ("leakage", "m³/(s·Pa)", 1e-12, "nonnegative")),
    ("Lines", "TLPipe", "TLPipe", ("D", "m", .01, "positive"), ("L", "m", 1, "positive"),
     ("viscosity", "Pa·s", .001, "positive")),
    ("Volumes", "TLChamber", "TLTank", ("V", "m³", .001, "positive")),
)
PORTS = {kind: ("A",) if kind == "TLReservoir" else ("A", "B")
         for _, kind, *_ in _SPECS}
SIGNALS = {
    kind: {**{key + pin: unit for pin in ports for key, unit in
              (("p", "Pa"), ("q", "m³/s"), ("T", "K"), ("H", "W"))},
           **({"T": "K"} if kind in STORAGE else {}),
           **({"liftFraction": ""} if kind == "TLMechanicalValve" else {}),
           **({"Q_flow": "W"} if kind == "TLChamber" else {})}
    for kind, ports in PORTS.items()
}


def components(component):
    for group, kind, prefix, *parameters in _SPECS:
        measurements = {k: unit for k,
                        unit in SIGNALS[kind].items() if k != "T"}
        yield component(f"ThermalLiquid.{group}", kind, prefix, *parameters,
                        pins=PORTS[kind], measurements=measurements)


def _mix(nodes, branches, idle_energy, solve):
    """Conserve transported energy at each junction, including on flow reversal."""
    matrix = np.zeros((nodes, nodes))
    heat = np.zeros(nodes)
    for a, b, flow, energy, *_ in branches:
        start, end = (a, b) if flow > 0 else (b, a)
        if end < 0 or flow == 0:  # An absorbing reservoir has no downstream node.
            continue
        matrix[end, end] += abs(flow)
        if energy is not None:
            heat[end] += abs(flow) * energy
        else:
            matrix[end, start] -= abs(flow)

    # Isolated nodes and closed loops without liquid inventory have no
    # temperature datum. Pick 20 °C for the undetermined part only.
    idle = ~matrix.any(axis=1)
    matrix[idle, idle] = 1
    heat[idle] = idle_energy
    try:
        return solve(matrix, heat)
    except np.linalg.LinAlgError:
        return idle_energy + np.linalg.lstsq(matrix, heat - idle_energy * matrix.sum(axis=1), rcond=None)[0]


class ThermalLiquidNetwork:
    """Bind a working fluid to this project's symbolic operators."""

    def __init__(self, name, concentration, basis):
        from .thermal_liquid_properties import get_fluid

        self.fluid = get_fluid(name, concentration, basis)
        self.constant = name == "ConstantWater"
        self.idle_energy = self.fluid.energy(293.15)

    def viscosity(self, temperature, manual):
        return manual if self.constant else self.fluid.viscosity(temperature)

    def _streams(self, nodes, fields, solve):
        branches = []
        # A prescribed stream can cross many adiabatic links. Only invert
        # the caloric curve for new mixtures, once per distinct energy.
        temperatures = {self.idle_energy: 293.15}
        for i in range(0, len(fields), 7):
            a, b, flow, stores, temperature, pa, pb = fields[i:i + 7]
            energy = None
            if stores:
                energy = self.fluid.energy(temperature)
                temperatures[energy] = temperature
            branches.append((int(a), int(b), flow, energy, pa, pb))
        mixed = _mix(nodes, branches, self.idle_energy, solve)
        actual = []
        for a, b, flow, energy, pa, pb in branches:
            for node, incoming, pressure in ((a, flow, pa), (b, -flow, pb)):
                if node < 0:
                    continue
                if energy is not None:
                    value = mixed[node] if incoming > 0 else energy
                elif flow == 0:
                    value = mixed[node]
                else:
                    value = mixed[a if flow > 0 else b]
                if value not in temperatures:
                    temperatures[value] = self.fluid.temperature(value)
                temperature = temperatures[value]
                if not self.constant:
                    # Network pressures are gauge values. The fluid validity
                    # region (including the saturation boundary) uses absolute Pa.
                    self.fluid.check_state(temperature, pressure + 101325)
                actual.extend((temperature, value))
        return actual

    def streams(self, nodes, *fields, solve=np.linalg.solve):
        """Accept a single integration stage or vectorized SymPy observations."""
        if all(np.ndim(value) == 0 for value in fields):
            return self._streams(int(nodes), fields, solve)
        rows = np.stack(np.broadcast_arrays(*fields), axis=-1)
        return np.asarray([self._streams(int(nodes), row, solve) for row in rows]).T
