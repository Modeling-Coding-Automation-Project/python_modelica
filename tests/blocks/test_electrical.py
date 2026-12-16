import pytest

from src.python_modelica.blocks.electrical import CATALOG, COMPONENTS, validate_diagram
from src.python_modelica.simulations.settings import DEFAULT_SETTINGS


@pytest.fixture()
def diagram():
    blocks = [
        {
            "id": part["prefix"],
            "name": part["prefix"] + "1",
            "type": part["type"],
            "parameters": {p["name"]: p["default"] for p in part["parameters"]},
            "x": 100 * i,
            "y": -12.5,
            "rotation": i % 4 * 90,
        }
        for i, part in enumerate(CATALOG)
    ]
    return {
        "version": 1,
        "blocks": blocks,
        "connections": [
            {
                "id": "wire1",
                "from": {"block": "V", "pin": "p"},
                "to": {"block": "R", "pin": "p"},
                "points": [{"x": 0, "y": 40}, {"x": 100, "y": 40}],
            },
            {
                "id": "wire2",
                "from": {"block": "C", "pin": "n"},
                "to": {"block": "V", "pin": "p"},
            },
        ],
    }


def test_library_order_types_and_units():
    assert [(part["modelicaClass"], part["prefix"]) for part in CATALOG] == [
        ("Modelica.Electrical.Analog." + path, prefix) for path, prefix in [
            ("Basic.Ground", "GND"), ("Basic.Resistor", "R"),
            ("Basic.Capacitor", "C"), ("Basic.Inductor", "L"),
            ("Basic.ResistorWithHeatTransfer", "Rheat"),
            ("Ideal.IdealDiode", "Did"),
            ("Ideal.IdealClosingSwitch", "SW"), ("Semiconductors.Diode", "D"),
            ("Sources.ConstantVoltage", "V"), ("Sources.SineVoltage", "Vac"),
            ("Sources.ConstantCurrent", "I"), ("Sources.SineCurrent", "Iac"),
        ]
    ] + [
        ("Modelica.Thermal.HeatTransfer." + path, prefix) for path, prefix in [
            ("Sources.TemperatureSource", "Tsrc"), ("Sources.HeatFlowRateSource", "Qsrc"),
            ("Components.ConductiveHeatTransfer", "Cond"),
            ("Components.ConvectiveHeatTransfer", "Conv"),
            ("Components.RadiativeHeatTransfer", "Rad"),
            ("Components.PerfectInsulator", "Ins"), ("Components.ThermalMass", "Mass"),
            ("Components.ThermalResistance", "Rth"), ("Components.ThermalReference", "Tref"),
        ]
    ]
    units = {part["prefix"]: [p["unit"] for p in part["parameters"]] for part in CATALOG}
    assert units["SW"] == ["", "Ω", "S"] and units["I"] == ["A"]
    assert units["Vac"] == ["V", "Hz", "rad"] and units["Iac"] == ["A", "Hz", "rad"]
    assert units["Rheat"] == ["Ω", "s", ""]
    assert units["Tsrc"] == ["K"] and units["Qsrc"] == ["W"]
    assert units["Cond"] == ["W/(m·K)", "m²", "m"]
    assert units["Conv"] == ["W/(m²·K)", "m²"] and units["Rad"] == ["", "m²"]
    assert units["Mass"] == ["kg", "J/(kg·K)"] and units["Rth"] == ["K/W"]
    assert [(part["type"], p["name"], p["displayUnit"])
            for part in CATALOG for p in part["parameters"] if p["unit"] != p["displayUnit"]] == [
        ("SineVoltage", "phase", "deg"), ("SineCurrent", "phase", "deg"),
    ]


def test_one_port_branch_and_bends(diagram):
    params = {block["type"]: block["parameters"]
              for block in diagram["blocks"]}
    assert params == {
        "ConstantVoltage": {"V": 1},
        "ConstantCurrent": {"I": 1},
        "SineVoltage": {"V": 1, "f": 1, "phase": 0},
        "SineCurrent": {"I": 1, "f": 1, "phase": 0},
        "IdealDiode": {},
        "IdealClosingSwitch": {"control": 0, "Ron": 1e-5, "Goff": 1e-5},
        "Resistor": {"R": 1},
        "Capacitor": {"C": 1},
        "Inductor": {"L": 1},
        "Diode": {"Ids": 1e-6, "Vt": 0.04, "Maxexp": 15, "R": 1e8},
        "Ground": {},
        "ResistorWithHeatTransfer": {"R": 1, "tau": 0, "delaySteps": 0},
        "TemperatureSource": {"T0": 293.15},
        "HeatFlowRateSource": {"Q0": 1},
        "ConductiveHeatTransfer": {"k": 1, "A": 1, "L": 1},
        "ConvectiveHeatTransfer": {"h": 1, "A": 1},
        "RadiativeHeatTransfer": {"epsilon": 1, "A": 1},
        "PerfectInsulator": {},
        "ThermalMass": {"m": 1, "c": 1},
        "ThermalResistance": {"R": 1},
        "ThermalReference": {},
    }
    params["Resistor"]["R"] = -100
    params["Capacitor"]["C"] = 0
    params["Inductor"]["L"] = 0
    params["ResistorWithHeatTransfer"].update(R=0, delaySteps=4)
    params["TemperatureSource"]["T0"] = -10
    params["HeatFlowRateSource"]["Q0"] = -0.5
    params["RadiativeHeatTransfer"]["epsilon"] = 0
    params["IdealClosingSwitch"].update(control=1, Ron=0, Goff=0)
    params["SineCurrent"].update(I=-0.4, f=0, phase=-0.2)
    assert validate_diagram(diagram) == diagram
    assert "settings" not in diagram
    assert all("initial" not in block for block in diagram["blocks"])


def test_pin_domains_and_initial_defaults():
    for entry in CATALOG:
        prefix = entry["prefix"]
        if prefix == "Rheat":
            pins = {"p": "electrical", "n": "electrical", "heatPort": "thermal"}
            initial = {"v": 0, "i": 0, "T": 0, "Q_flow": 0}
        elif entry["modelicaClass"].startswith("Modelica.Thermal."):
            pins = {"p": "thermal"}
            if prefix not in ("Mass", "Ins", "Tref"):
                pins["n"] = "thermal"
            initial = {"T": 293.15 if prefix == "Mass" else 0, "Q_flow": 0}
        else:
            pins = {"p": "electrical"} if prefix == "GND" else {"p": "electrical", "n": "electrical"}
            initial = {"v": 0, "i": 0}
        assert entry["pins"] == list(pins)
        assert entry["pinDomains"] == pins
        assert entry["initial"] == initial


@pytest.mark.parametrize("single,other", [
    ("GND", "R"), ("Mass", "Cond"), ("Ins", "Conv"), ("Tref", "Tsrc")
])
def test_single_port_blocks(diagram, single, other):
    wire = diagram["connections"][0]
    wire["from"] = {"block": other, "pin": "p"}
    wire["to"] = {"block": single, "pin": "p"}
    assert validate_diagram(diagram) == diagram
    wire["to"]["pin"] = "n"
    with pytest.raises(ValueError, match="接続端子は p を"):
        validate_diagram(diagram)


def test_heat_port_connects_only_to_thermal_pins(diagram):
    wire = diagram["connections"][0]
    wire["to"] = {"block": "Rheat", "pin": "n"}
    thermal_wire = {"id": "heat", "from": {"block": "Rheat", "pin": "heatPort"},
                    "to": {"block": "Mass", "pin": "p"}}
    diagram["connections"].append(thermal_wire)
    assert validate_diagram(diagram) == diagram
    thermal_wire["from"]["pin"] = "p"
    with pytest.raises(ValueError, match="電気端子と熱端子"):
        validate_diagram(diagram)
    thermal_wire["from"]["pin"] = "heatPort"
    wire["to"]["pin"] = "heatPort"
    with pytest.raises(ValueError, match="電気端子と熱端子"):
        validate_diagram(diagram)


def test_simulation_settings_and_initial_values(diagram):
    assert DEFAULT_SETTINGS == {"time_step": 0.001, "end_time": 1, "solver": "rk4"}
    diagram["settings"] = DEFAULT_SETTINGS.copy()
    for block in diagram["blocks"]:
        block["initial"] = COMPONENTS[block["type"]]["initial"].copy()
        if "v" in block["initial"]:
            block["initial"]["v"] = -1.25
    assert validate_diagram(diagram) == diagram
    diagram["settings"].update(solver="euler", end_time=0)
    assert validate_diagram(diagram) == diagram


def test_controller_signals_and_decimal_period(diagram):
    diagram["settings"] = {**DEFAULT_SETTINGS, "time_step": 0.01, "controller_time_step": 0.07}
    for block in diagram["blocks"]:
        params = list(block["parameters"])
        variables = COMPONENTS[block["type"]]["initial"]
        block["controller"] = {"read": [*params, *variables],
                               "write": [p for p in params if p != "delaySteps"]}
    assert validate_diagram(diagram) == diagram
    for block in diagram["blocks"]:
        if block["id"] in ("V", "I"):
            block["controller"]["write"] = [block["id"].lower()]
    assert validate_diagram(diagram) == diagram


@pytest.mark.parametrize("period", [None, True, "1", 0, -1, 0.005, 0.025, float("nan"), float("inf")])
def test_invalid_controller_period(diagram, period):
    diagram["settings"] = {**DEFAULT_SETTINGS, "time_step": 0.01, "controller_time_step": period}
    with pytest.raises(ValueError, match="コントローラ"):
        validate_diagram(diagram)


@pytest.mark.parametrize("block, options", [
    ("R", None), ("R", {"mode": "read"}), ("R", {"read": "R"}),
    ("R", {"read": ["R", "R"]}), ("R", {"write": ["R", "R"]}),
    ("R", {"read": [{}]}), ("R", {"read": ["C"]}), ("R", {"write": ["v"]}),
    ("V", {"write": ["i"]}), ("V", {"write": ["V", "v"]}), ("GND", {"write": ["v"]}),
    ("I", {"write": ["v"]}), ("I", {"write": ["I", "i"]}),
    ("Vac", {"write": ["v"]}), ("Iac", {"write": ["i"]}), ("SW", {"write": ["i"]}),
    ("Rheat", {"write": ["delaySteps"]}), ("Rheat", {"write": ["Q_flow"]}),
    ("Qsrc", {"write": ["Q_flow"]}), ("Mass", {"write": ["T"]}),
    ("Mass", {"read": ["i"]}), ("R", {"read": ["T"]}),
])
def test_invalid_controller_signals(diagram, block, options):
    next(b for b in diagram["blocks"] if b["id"] == block)["controller"] = options
    with pytest.raises(ValueError, match=block + "1"):
        validate_diagram(diagram)


@pytest.mark.parametrize("settings", [
    None, [], {}, {"time_step": 1, "end_time": 0},
    {**DEFAULT_SETTINGS, "extra": 1},
    {**DEFAULT_SETTINGS, "time_step": 0},
    {**DEFAULT_SETTINGS, "time_step": -1},
    {**DEFAULT_SETTINGS, "time_step": float("inf")},
    {**DEFAULT_SETTINGS, "time_step": True},
    {**DEFAULT_SETTINGS, "end_time": -0.1},
    {**DEFAULT_SETTINGS, "end_time": float("nan")},
    {**DEFAULT_SETTINGS, "end_time": "0"},
    {**DEFAULT_SETTINGS, "solver": "unsupported"},
    {**DEFAULT_SETTINGS, "solver": []},
])
def test_invalid_simulation_settings(diagram, settings):
    diagram["settings"] = settings
    with pytest.raises(ValueError):
        validate_diagram(diagram)


@pytest.mark.parametrize("initial", [
    None, {"v": 1}, {"i": 1}, {"v": 0, "i": 0, "other": 1},
    {"v": float("nan"), "i": 0}, {"v": 0, "i": float("inf")},
    {"v": True, "i": 0}, {"v": 0, "i": "0"},
])
def test_invalid_initial_values(diagram, initial):
    diagram["blocks"][0]["initial"] = initial
    with pytest.raises(ValueError, match="初期"):
        validate_diagram(diagram)


def test_partial_thermal_initial_values(diagram):
    blocks = {b["id"]: b for b in diagram["blocks"]}
    blocks["Mass"]["initial"] = {"T": 0}
    blocks["Cond"]["initial"] = {"T": -10}
    blocks["Rheat"]["initial"] = {"i": -0.1, "Q_flow": -2}
    assert validate_diagram(diagram) == diagram


@pytest.mark.parametrize("prefix, initial", [
    ("Mass", {"T": -1}), ("Mass", {"v": 0}), ("Cond", {"T": float("nan")}),
    ("Ins", {"Q_flow": True}), ("Rheat", {"other": 1}), ("Rheat", None),
])
def test_invalid_thermal_initial_values(diagram, prefix, initial):
    next(b for b in diagram["blocks"] if b["id"] == prefix)["initial"] = initial
    with pytest.raises(ValueError, match="初期"):
        validate_diagram(diagram)


def test_reversed_connection_is_duplicate(diagram):
    first = diagram["connections"][0]
    diagram["connections"].append(
        {"id": "wire3", "from": first["to"], "to": first["from"]})
    with pytest.raises(ValueError, match="重複"):
        validate_diagram(diagram)


@pytest.mark.parametrize("change", [
    {"type": "Transformer"}, {"type": "Ground"}, {"type": []},
    {"name": "R1"}, {"name": "equation"},
    {"name": "1source"}, {"id": "R"}, {"rotation": 45}, {"rotation": False},
    {"x": float("nan")}, {"y": 10**400}, {"parameters": {}},
    {"parameters": {"V": True}}, {"parameters": {"V": float("inf")}},
    {"type": "Inductor", "parameters": {"L": -1}},
])
def test_invalid_block(diagram, change):
    next(block for block in diagram["blocks"] if block["id"] == "V").update(change)
    with pytest.raises(ValueError):
        validate_diagram(diagram)


@pytest.mark.parametrize("prefix, key, value", [
    ("SW", "control", -1), ("SW", "control", 0.5), ("SW", "control", 2),
    ("SW", "control", True), ("SW", "Ron", -1e-6), ("SW", "Goff", -1e-6),
    ("I", "I", None), ("Vac", "V", True), ("Vac", "f", float("inf")),
    ("Iac", "I", "1"), ("Iac", "phase", float("nan")),
])
def test_invalid_source_or_switch_parameter(diagram, prefix, key, value):
    block = next(b for b in diagram["blocks"] if b["id"] == prefix)
    block["parameters"][key] = value
    with pytest.raises(ValueError, match=key):
        validate_diagram(diagram)


@pytest.mark.parametrize("prefix, key, value", [
    ("Cond", "k", 0), ("Cond", "A", 0), ("Cond", "L", 0),
    ("Conv", "h", -1), ("Conv", "A", 0), ("Rad", "A", 0),
    ("Rad", "epsilon", -0.01), ("Rad", "epsilon", 1.01),
    ("Mass", "m", 0), ("Mass", "c", -1), ("Rth", "R", 0),
    ("Rheat", "R", -1), ("Rheat", "tau", -1), ("Rheat", "delaySteps", -1),
    ("Rheat", "delaySteps", 0.5), ("Rheat", "delaySteps", True),
])
def test_invalid_thermal_parameter(diagram, prefix, key, value):
    block = next(b for b in diagram["blocks"] if b["id"] == prefix)
    block["parameters"][key] = value
    with pytest.raises(ValueError, match=key):
        validate_diagram(diagram)


@pytest.mark.parametrize("key", ["Vt", "Maxexp", "R"])
def test_positive_diode_parameters(diagram, key):
    diode = next(
        block for block in diagram["blocks"] if block["type"] == "Diode")
    diode["parameters"][key] = 0
    with pytest.raises(ValueError, match=key):
        validate_diagram(diagram)


@pytest.mark.parametrize("change", [
    {"id": "wire2"}, {"from": {"block": "R", "pin": "p"}},
    {"to": {"block": "unknown", "pin": "n"}}, {
        "to": {"block": "R", "pin": "q"}}, {"from": {"block": "R", "pin": []}},
    {"points": None}, {"points": [{"x": 0, "y": "bad"}]},
])
def test_invalid_connection(diagram, change):
    diagram["connections"][0].update(change)
    with pytest.raises(ValueError):
        validate_diagram(diagram)
