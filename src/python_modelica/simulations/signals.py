"""Physical signals shared by the recorder and waveform viewer."""

from ..blocks import gas, liquid, magnetics, multibody, power, sensors, thermal_liquid, two_phase
from ..blocks.electrical import (
    AC_MOTOR_MEASUREMENTS, AC_MOTOR_STATES, CHANNEL_SIGNALS, COMPONENTS, DRIVELINE_PINS, THREE_PHASE_ROUTING,
    THYRISTOR_SIGNALS, TRANSFORMER_SIGNALS, TWO_PORT_SIGNALS, VARIABLE_UNITS, electrical_model, write_parameter,
)


def _fluid_ports(catalog, kind, quantities):
    return {key + pin: catalog.SIGNALS[kind][key + pin]
            for pin in catalog.PORTS[kind] for key in quantities}


def _port_units(kind, domain):
    if domain == liquid.DOMAIN:
        return _fluid_ports(liquid, kind, "pq")
    if domain == gas.DOMAIN:
        return _fluid_ports(gas, kind, "pTmH")
    if domain == thermal_liquid.DOMAIN and kind == "GasCombustor":
        return gas.FUEL_UNITS
    if domain == thermal_liquid.DOMAIN:
        return _fluid_ports(thermal_liquid, kind, "pqH")
    if domain == two_phase.DOMAIN:
        return _fluid_ports(two_phase, kind, "pumH")
    if domain == "multibody":
        if kind == "PropellerForce":
            return {"T": "N", "Q": "N·m"}
        if kind in gas.FRAME_MEASUREMENTS:
            return gas.FRAME_MEASUREMENTS[kind]
        return multibody.VARIABLES.get(kind, {})
    if domain in ("electrical", "threePhase"):
        if domain == "electrical" and "threePhase" in COMPONENTS[kind]["pinDomains"].values():
            return {}  # No independent neutral branch.
        if kind in power.MEASUREMENTS:
            return power.MEASUREMENTS[kind]
        if kind == "StepperMotor":
            return {"ia": "A", "ib": "A", "va": "V", "vb": "V"}
        if kind in AC_MOTOR_STATES:
            return power.PHASE_SIGNALS
        if kind == "Comparator":
            return {"v": "V", "i": "A", "vIn": "V"}
        if kind in CHANNEL_SIGNALS:
            return CHANNEL_SIGNALS[kind]
        if kind == "Transformer":
            return TRANSFORMER_SIGNALS
        if kind in ("NonlinearTransformer", "DCDCConverter"):
            return TWO_PORT_SIGNALS
        if electrical_model(kind) == "Thyristor":
            return {"v": "V", "i": "A", "vGK": "V", "iGK": "A"}
    return VARIABLE_UNITS[domain]


def _internal_units(kind, steady, sections):
    """Physical states and intermediates used in the component's constitutive laws.

    Controller Read also offers diagnostics. Numerical unknowns and quantities
    derived solely for observation do not define additional physical traces.
    """
    if kind in AC_MOTOR_STATES:
        terminals = _port_units(
            kind, "electrical" if kind == "StepperMotor" else "threePhase")
        motor = AC_MOTOR_STATES[kind] | AC_MOTOR_MEASUREMENTS[kind]
        return {key: unit for key, unit in motor.items() if key not in terminals}
    if kind == "Comparator":
        return {"iDivider": "A"}
    if kind == "BatteryCell":
        return {"soc": "", "vRC": "V"}
    if kind in magnetics.MODELS:
        return magnetics.INTERNAL
    if electrical_model(kind) == "Thyristor":
        return {"vControl": THYRISTOR_SIGNALS["vControl"]}
    if kind in power.RLC:
        units = {key: "A" if key.startswith(
            "i") else "V" for key in power.INITIAL}
        if kind == "DeltaConnectedLoad" and not steady:
            units.update(iab="A", ibc="A", ica="A")
        return units
    if kind in power.LINES and not steady:
        # The phasor solver uses the terminal admittance of the entire line.
        return {key: "A" if key.startswith("i") else "V"
                for key in power.line_internals(kind, sections)}
    if kind in liquid.INITIAL:
        return {key: liquid.SIGNALS[kind][key] for key in ("pMid", "volume", "spool")
                if key in liquid.INITIAL[kind]}
    if kind == "TLMechanicalValve":
        return {"liftFraction": ""}
    if kind == "TLPipe":
        return {"T": "K"}
    if kind in gas.PORTS:
        return gas.INTERNAL.get(kind, {})
    if kind in two_phase.PORTS:
        # Temperature and vapor fraction enter the specific volume calculation.
        units = _fluid_ports(two_phase, kind, "Tx")
        if kind in two_phase.STORAGE:
            units.update(h="J/kg", x="")
        if kind == "TPReceiverAccumulator":
            units.update(M="kg", U="J")
        return units
    if kind == "PropellerForce":
        return {"D": "m"}
    if kind in ("FrictionClutch", "TorqueConverter", "VariableRatioTransmission"):
        return COMPONENTS[kind]["measurements"]
    return {}


def _signal_groups(kind, steady, sections):
    if kind in THREE_PHASE_ROUTING or kind == "Subsystem":
        return
    domains = tuple(COMPONENTS[kind]["pinDomains"].values())
    if kind in sensors.SPECS or kind in DRIVELINE_PINS:
        yield domains[0], COMPONENTS[kind]["measurements"], False
        return
    for domain in dict.fromkeys(domains):
        relative = domains.count(
            domain) == 2 and kind not in ("Mass", "Inertia")
        yield domain, _port_units(kind, domain), relative
    internal = _internal_units(kind, steady, sections)
    if internal:
        yield "internal", internal, False


def scalar_keys(traces):
    """Expand grouped quaternions to their four scalar storage columns."""
    for signal in traces:
        if "components" in signal:
            yield from signal["components"].values()
        else:
            yield signal["key"]


def physical_names(parameters):
    """Use the viewer's signal list. The controller appends actual Write targets separately."""
    blocks = ({"name": name, "type": kind, "parameters": vars(data)}
              for name, _, kind, data in parameters if kind != "Subsystem")
    return tuple(scalar_keys(signals(blocks)))


def signals(blocks):
    """Group the four quaternion columns into one waveform selection."""
    blocks = tuple(blocks)
    steady = any(b["type"] == power.SOURCE and b.get(
        "parameters", {}).get("steadyState") for b in blocks)
    for block in blocks:
        name, kind = block["name"], block["type"]
        if kind == "FlexibleBeam" and "elements" in block.get("parameters", {}):
            # The viewer groups these under the beam, using the same pose
            # and velocity columns for waveforms and for 3D playback.
            nodes = multibody.beam_node_names(
                name, block["parameters"]["elements"])
            yield from signals({"name": node, "type": "Body"} for node in nodes)
        sections = block.get("parameters", {}).get("sections", 0)
        for domain, units, relative in _signal_groups(kind, steady, sections):
            for quantity in multibody.signal_keys(units):
                signal = {"key": f"{name}_{quantity}", "block": name,
                          "type": kind, "quantity": quantity}
                if domain == "internal":
                    signal["internal"] = True
                if domain == "multibody" and quantity == "q":
                    signal.update(unit="", components={
                                  k: f"{name}_{k}" for k in multibody.QUATERNION})
                else:
                    signal["unit"] = units[quantity]
                    if relative and (quantity in ("s", "phi", "w") or
                                     (quantity == "v" and domain == "translational") or
                                     (quantity == "T" and domain == "thermal") or
                                     kind in multibody.JOINT_COEFFICIENTS):
                        signal["difference"] = True
                yield signal
        for key in block.get("controller", {}).get("write", []):
            quantity = write_parameter(kind, key)
            unit = next(p["unit"] for p in COMPONENTS[kind]
                        ["parameters"] if p["name"] == quantity)
            yield {"key": f"{name}_{quantity}", "block": name, "type": kind,
                   "quantity": quantity, "unit": unit, "parameter": True}
