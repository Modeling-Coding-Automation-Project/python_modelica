"""Passive three-terminal probes. Only the through path joins physical nodes."""

THREE_PHASE_POWER = {"activePower": "W",
                     "reactivePower": "var", "apparentPower": "VA"}

SPECS = {
    "ElectricalSensor": ("Electrical", "ES", {"v": "V", "i": "A", "power": "W"}),
    "ThreePhaseSensor": ("ThreePhase", "TPS", {
        "va": "V", "vb": "V", "vc": "V", "ia": "A", "ib": "A", "ic": "A", **THREE_PHASE_POWER,
    }),
    "ThermalSensor": ("Thermal", "TS", {
        "T": "K", "Q_flow": "W", "temperature": "K", "entropyFlow": "W/K",
    }),
    "TranslationalSensor": ("Mechanics.Translational", "TrS", {
        "s": "m", "v": "m/s", "f": "N", "power": "W",
    }),
    "RotationalSensor": ("Mechanics.Rotational", "RS", {
        "phi": "rad", "w": "rad/s", "tau": "N·m", "power": "W",
    }),
    "MultiBodySensor": ("MultiBody", "MBS", {
        "fx": "N", "fy": "N", "fz": "N", "tx": "N·m", "ty": "N·m", "tz": "N·m",
        "vx": "m/s", "vy": "m/s", "vz": "m/s", "wx": "rad/s", "wy": "rad/s", "wz": "rad/s",
        "dx": "m", "dy": "m", "dz": "m", "distance": "m", "power": "W",
    }),
    "IsothermalLiquidSensor": ("IsothermalLiquid", "ILS", {
        "dp": "Pa", "qFlow": "m³/s", "power": "W",
    }),
    "ThermalLiquidSensor": ("ThermalLiquid", "TLS", {
        "dp": "Pa", "qFlow": "m³/s", "dT": "K", "H": "W", "power": "W",
    }),
    "TwoPhaseFluidSensor": ("TwoPhaseFluid", "TPFS", {
        "dp": "Pa", "du": "J/kg", "m": "kg/s", "H": "W", "dT": "K", "x": "", "h": "J/kg",
    }),
}


def component(make, kind):
    package, prefix, measurements = SPECS[kind]
    parameters = (("movingAverageTime", "s", 0, "nonnegative"),
                  ) if kind == "ThreePhaseSensor" else ()
    return make(package + ".Sensors", kind, prefix, *parameters,
                pins=("p", "n", "ref"), measurements=measurements)


def branch(neighbors, grounded, labels, pins, p, n, ref):
    """Cut just this sensor's ideal wire, keeping branches and other probes.

    The sum of the currents entering the components on the n side is the
    current crossing the cut from p to n. A grounded ABC routing pin has no
    component current of its own, so use the opposite side in that case.
    """
    side = {n}
    stack = list(neighbors[n])
    stack.remove(p)
    while stack:
        pin = stack.pop()
        if pin not in side:
            side.add(pin)
            stack.extend(neighbors[pin])
    node, reference = labels.get(p), labels.get(ref)
    invert = bool(grounded & side)
    return {
        "node": node, "ref": reference,
        "bypass": p in side, "sign": -1 if invert else 1,
        "downstream": [part for pin, part in pins.items()
                       if labels[pin] == node and (pin in side) != invert],
        "terminals": [part for pin, part in pins.items() if labels[pin] == node],
        "reference": [part for pin, part in pins.items() if labels[pin] == reference],
    }
