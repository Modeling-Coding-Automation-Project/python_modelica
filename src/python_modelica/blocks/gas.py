"""Compressible, fixed-composition gas. All ports use absolute pressure and SI units."""

from ..i18n import tr
from . import gas_properties, thermal_liquid_properties

DOMAIN = "gas"
FLANGES = {"GasCompressor": "rotational",
           "GasTurbine": "rotational", "GasNozzle": "translational"}
STORAGE = {"GasChamber", "GasCombustor"}
_AREA = ("area", "m²", .001, "positive")
_SPEED = ("nominalSpeed", "rad/s", 1000, "positive")
_VOLUME = ("V", "m³", .1, "positive")
_SPECS = (
    ("Sources", "GasReservoir", "GRes", ("pressure", "Pa", 101325, "positive"),
     ("temperature", "K", 293.15, "positive")),
    ("Sources", "GasMassFlowSource", "GFlow", ("massFlowRate", "kg/s", .01)),
    ("Basic", "GasOrifice", "GOrifice", _AREA, ("opening", "", 1, "fraction")),
    ("Volumes", "GasChamber", "GTank", _VOLUME),
    ("Turbomachinery", "GasCompressor", "GComp", ("massFlowRate", "kg/s", .1, "positive"),
     _SPEED, ("efficiency", "", .84, "fraction")),
    ("Turbomachinery", "GasTurbine", "GTurb", _AREA,
     _SPEED, ("efficiency", "", .9, "fraction")),
    ("Combustion", "GasCombustor", "Burner", _VOLUME, ("fuelFlow", "kg/s", 0, "nonnegative"),
     ("heatingValue", "J/kg", 43e6, "positive"), ("efficiency", "", .98, "fraction")),
    ("Nozzles", "GasNozzle", "GNozzle", _AREA),
)
PORTS = {kind: ("A",) if kind == "GasReservoir" else ("A", "B")
         for _, kind, *_ in _SPECS}
# The spatial solver consumes one live scalar per gas device at each stage.
FRAME_INPUTS = {"JetForce": "f", "IntakeDrag": "mA"}
FRAME_MEASUREMENTS = {
    "JetForce": {"fx": "N", "fy": "N", "fz": "N"},
    "IntakeDrag": {"speed": "m/s", "drag": "N", "axialDrag": "N", "fx": "N", "fy": "N", "fz": "N"},
}
PORTS.update(dict.fromkeys(FRAME_INPUTS, ("A", "B")))
PORT_UNITS = {"p": "Pa", "T": "K", "m": "kg/s", "H": "W"}
FUEL_UNITS = {"pfuel": "Pa", "qfuel": "m³/s", "Tfuel": "K", "Hfuel": "W"}
INTERNAL = {
    "GasChamber": {"P": "Pa"},
    "GasCombustor": {"P": "Pa", "T": "K", "fuelRate": "kg/s", "heatRate": "W"},
    "GasCompressor": {"power": "W"}, "GasTurbine": {"power": "W"},
    "GasNozzle": {"thrust": "N", "exitVelocity": "m/s", "exitPressure": "Pa", "exitTemperature": "K"},
}
INTERNAL["JetForce"] = INTERNAL["GasNozzle"] | {"f": "N"}
SIGNALS = {kind: {k + pin: unit for pin in pins for k, unit in PORT_UNITS.items()} | INTERNAL.get(kind, {})
           for kind, pins in PORTS.items()}
SIGNALS["GasCombustor"].update(FUEL_UNITS)
SIGNALS["GasChamber"].update(T="K", Q_flow="W")


def jet_force(component, axis):
    """A gas nozzle with a rigid mount and a force applied at its outlet frame."""
    # A controllable reaction jet can close completely between commands.
    return component("MultiBody.Sources", "JetForce", "JetForce", ("area", "m²", .001, "nonnegative"), *axis,
                     ("intakeDrag", "N", 0, "nonnegative"), pins=PORTS["JetForce"],
                     measurements=SIGNALS["JetForce"] | FRAME_MEASUREMENTS["JetForce"])


def intake_drag(component):
    """An ideal gas passage mounted at the air capture point."""
    return component("MultiBody.Sources", "IntakeDrag", "IntakeDrag",
                     *(("wind" + axis, "m/s", 0) for axis in "XYZ"), pins=PORTS["IntakeDrag"],
                     measurements=SIGNALS["IntakeDrag"] | FRAME_MEASUREMENTS["IntakeDrag"])


def components(component):
    for group, kind, prefix, *params in _SPECS:
        measurements = {k: unit for k,
                        unit in SIGNALS[kind].items() if k not in ("P", "T")}
        yield component(f"Gas.{group}", kind, prefix, *params, pins=PORTS[kind], measurements=measurements)


def validate_initial(name, key, value):
    if value <= 0:
        raise ValueError(tr("server.positiveParameter", name=name, field=key))


class GasNetwork:
    """Stage-local branch and control-volume laws, shared by all simulation modes."""

    def __init__(self, config, liquid_args=()):
        self.gas = gas_properties.get_fluid(config)
        self.liquid = thermal_liquid_properties.get_fluid(*liquid_args)

    def rates(self, p, t, volume, dm, energy):
        # U = M u(T), pV = MRT. Integrate P and T to make initial conditions
        # directly editable while conserving the incoming mass and energy.
        if p <= 0:
            raise ValueError(tr("server.gasPositivePressure"))
        gas = self.gas
        u, cv = gas.u(t), gas.cv(t)
        mass = p * volume / (gas.R * t)
        capacity = mass * cv
        dt = (energy - u * dm) / capacity
        return gas.R * (dm * t + mass * dt) / volume, dt, capacity

    def fuel(self, flow, temp):
        """Map the liquid volume flow to fuel mass and sensible heat above the gas datum."""
        if flow < -1e-14:
            raise ValueError(tr("server.gasFuelReverse"))
        liquid = self.liquid
        rho = liquid.density(temp)
        q = max(flow, 0.)
        return q * rho, q * (liquid.energy(temp) - liquid.energy(self.gas.reference_temperature))

    def branch(self, kind, pa, ta, pb, tb, size, speed=0., nominal=1., efficiency=1.):
        """Return m, stream temperatures, inward H at A/B, then device-specific outputs."""
        gas = self.gas
        if min(pa, pb) <= 0:
            raise ValueError(tr("server.gasPositivePressure"))
        if kind == 1:  # Imposed mass flow, positive from A to B
            m = size
        elif kind == 2:  # Adiabatic restriction, kinetic energy recovered downstream
            if pa < pb:
                m = -size * gas.nozzle(pb, tb, pa)[0]
            else:
                m = size * gas.nozzle(pa, ta, pb)[0]
        # Ideal converging exhaust, station A is a low-speed plenum.
        elif kind == 3:
            if size == 0:
                # Closed outlet. Use the same exit state as for zero pressure drop.
                return 0., ta, ta, 0., 0., 0., 0., pb, ta
            flux, v, pe, te = gas.nozzle(pa, ta, pb)
            m = size * flux
            flow = m * gas.h(ta)
            # H is a total enthalpy rate (including jet kinetic energy at exit).
            return m, ta, ta, flow, -flow, m * v + (pe - pb) * size, v, pe, te
        elif kind == 4:  # Positive-displacement compressor, one-way
            m = size * max(0., speed) / nominal
            ha = gas.h(ta)
            rise = (gas.h(gas.isentropic(ta, max(1., pb / pa))) - ha) / \
                efficiency if m else 0.
            torque = rise * size / nominal
            return m, ta, gas.temperature(ha + rise), m * ha, -m * (ha + rise), m * rise, torque
        elif kind == 5:  # Turbine throat and expansion to the exhaust plenum
            m = size * gas.nozzle(pa, ta, pb)[0]
            ha = gas.h(ta)
            drop = efficiency * (ha - gas.h(gas.isentropic(ta, pb / pa))
                                 ) if m else 0.
            # Finite starting torque. At low speed the unused work leaves as heat.
            torque = m * drop / max(.5 * nominal, speed)
            power = torque * speed
            hb = ha - power / m if m else ha
            return m, ta, gas.temperature(hb), m * ha, -m * hb, power, -torque
        else:
            raise ValueError(kind)
        upstream = ta if m >= 0 else tb
        energy = m * gas.h(upstream)
        return m, upstream, upstream, energy, -energy
