"""Two-phase fluid components. Each fluid port has two across and two through variables."""

from math import pi

from ..i18n import tr

DOMAIN = "twoPhaseFluid"
FLANGES = {"TPTurbine": "rotational"}
STORAGE = {"TPChamber": {"h": 83600},
           "TPReceiverAccumulator": {"M": 1, "U": 430000}}
_R = ("R", "Pa·s/kg", 1e7, "positive")
_SPECS = (
    ("Sources", "TPReservoir", "TPRes", ("pressure", "Pa", 101325, "twoPhasePressure"),
     ("specificEnthalpy", "J/kg", 83600, "nonnegative")),
    ("Sources", "TPMassFlowSource", "TPFlow", ("massFlowRate", "kg/s", .001)),
    ("Basic", "TPResistance", "TPR", _R),
    ("Basic", "TPValve", "TPValve", _R, ("opening", "", 1, "fraction")),
    ("Basic", "TPTurbine", "Turbine", _R, ("efficiency", "", .8, "fraction"),
     ("nominalSpeed", "rad/s", 100 * pi, "positive")),
    ("Volumes", "TPChamber", "TPTank", ("mass", "kg", .1, "positive")),
    ("Volumes", "TPReceiverAccumulator", "TPRec", ("V", "m³", .01, "positive")),
)
PORTS = {kind: ("A", "B") for _, kind, *_ in _SPECS}
PORTS["TPReservoir"] = ("A",)
PORTS["TPReceiverAccumulator"] = ("AL", "BL", "AV", "BV")
PORT_UNITS = {"p": "Pa", "u": "J/kg", "m": "kg/s", "H": "W", "T": "K", "x": ""}
SIGNALS = {kind: {key + pin: unit for pin in pins for key, unit in PORT_UNITS.items()}
           for kind, pins in PORTS.items()}
for _kind in STORAGE:
    SIGNALS[_kind].update(T="K", x="", h="J/kg", Q_flow="W")
SIGNALS["TPReceiverAccumulator"].update(M="kg", U="J", level="")


def components(component):
    for group, kind, prefix, *parameters in _SPECS:
        measurements = {k: unit for k, unit in SIGNALS[kind].items(
        ) if k not in STORAGE.get(kind, {})}
        yield component(f"TwoPhaseFluid.{group}", kind, prefix, *parameters,
                        pins=PORTS[kind], measurements=measurements)


def validate_initial(name, key, value):
    if value < 0 or (key == "M" and value == 0):
        rule = "positiveParameter" if key == "M" else "nonnegativeParameter"
        raise ValueError(tr("server." + rule, name=name, field=key))
