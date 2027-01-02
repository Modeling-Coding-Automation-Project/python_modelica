"""Per-port liquid pressure, flow, temperature and enthalpy waveforms."""

import numpy as np

from src.python_modelica.app import _load_example
from tests.browser.helpers import expect
from tests.browser.viewer.helpers import PLOTS, filter_quantity, signal
from tests.support.circuits import circuit


def test_liquid_filters_and_pressure_flow_overlay(page, server):
    base, store = server
    diagram = circuit("V4_3CC1", "Reservoir1", "Spherical1")
    diagram["blocks"][0]["controller"] = {"write": ["control"]}
    store.create("", "liquid", diagram)
    keys = {
        "V4_3CC1": "pP qP pT qT pA qA pB qB spool control",
        "Reservoir1": "pA qA volume",
        "Spherical1": "qw qx qy qz wx wy wz",
    }
    columns = {f"{block}_{key}": [0, 1] for block,
               fields in keys.items() for key in fields.split()}
    np.savez_compressed(store.root / "liquid/result.npz",
                        time=[0, 1], **columns)
    page.goto(base + "?path=liquid")
    expect(page.locator('#list [data-block="V4_3CC1"]')
           ).to_have_attribute("data-domain", "isothermalLiquid")
    rows = page.locator("#list .signal:visible input")
    filter_quantity(page, "pressure")
    expect(rows).to_have_count(5)
    signal(page, "V4_3CC1_pA").check()
    filter_quantity(page, "volumeFlow")
    expect(rows).to_have_count(5)
    signal(page, "V4_3CC1_qA").check()
    page.click("#overlay")
    expect(page.locator(".plot-heading h3")).to_have_text("圧力・体積流量")
    expect(page.locator(PLOTS)).to_have_count(1)
    assert page.locator(PLOTS).evaluate("""p => [
        p.layout.yaxis.title.text, p.layout.yaxis2.title.text, p.data.map(s => s.yaxis)
    ]""") == ["Pa", "m³/s", ["y", "y2"]]

    # Spool position and orientation are dimensionless but have distinct filters.
    for kind, key in [("spool", "V4_3CC1_spool"), ("quaternion", "Spherical1_q"),
                      ("volume", "Reservoir1_volume"), ("write", "V4_3CC1_control")]:
        filter_quantity(page, kind)
        expect(rows).to_have_count(1)
        expect(rows).to_have_value(key)
    page.click("#lang-toggle")
    page.click('[data-lang="en"]')
    expect(page.locator(".plot-heading h3")
           ).to_have_text("Pressure and volumetric flow rate")


def test_thermal_liquid_mechanical_ports_and_valve_opening(page, server):
    base, store = server
    store.create("", "throttle", circuit("TLThrottle1", "TLMotor1"))
    liquid = "pA qA HA pB qB HB"
    keys = {"TLThrottle1": liquid + " liftFraction s v f",
            "TLMotor1": liquid + " phi w tau"}
    columns = {f"{block}_{key}": [0, 1] for block,
               fields in keys.items() for key in fields.split()}
    np.savez_compressed(store.root / "throttle/result.npz",
                        time=[0, 1], **columns)
    page.goto(base + "?path=throttle")
    descriptions = page.locator("#list .signal:visible small")
    for kind, label in [("s", "相対変位 [m]"), ("velocity", "相対速度 [m/s]"), ("f", "力 [N]"),
                        ("phi", "相対角度 [rad]"), ("w",
                                                "相対角速度 [rad/s]"), ("tau", "トルク [N·m]"),
                        ("liftFraction", "開度")]:
        filter_quantity(page, kind)
        expect(descriptions).to_have_text([label])
    signal(page, "TLThrottle1_liftFraction").check()
    expect(page.locator(".plot-heading h3")).to_have_text("開度")
    page.click("#lang-toggle")
    page.click('[data-lang="en"]')
    expect(page.locator(".plot-heading h3")).to_have_text("Opening fraction")


def test_turbine_and_grid_exclude_power_signals(page, server):
    base, store = server
    store.create("", "steam", circuit("Turbine1", "Vac3ph1"))
    keys = {"Turbine1": "pA uA mA HA pB uB mB HB phi w tau TA xA TB xB",
            "Vac3ph1": "va vb vc ia ib ic"}
    columns = {f"{block}_{key}": [0, 1] for block,
               fields in keys.items() for key in fields.split()}
    np.savez_compressed(store.root / "steam/result.npz",
                        time=[0, 1], **columns)
    page.goto(base + "?path=steam")
    for kind, label in [("phi", "相対角度 [rad]"), ("w", "相対角速度 [rad/s]"),
                        ("tau", "トルク [N·m]")]:
        filter_quantity(page, kind)
        expect(page.locator("#list .signal:visible small")
               ).to_have_text([label])
    for key in ("Turbine1_shaftPower", "Vac3ph1_P"):
        expect(signal(page, key)).to_have_count(0)
    expect(page.locator(
        "#quantity [data-kind=P], #quantity [data-kind=shaftPower]")).to_have_count(0)
    filter_quantity(page, "enthalpyFlow")
    expect(page.locator("#list .signal:visible input")).to_have_count(2)
    signal(page, "Turbine1_HA").check()
    expect(page.locator(".plot-heading h3")).to_have_text("A のエンタルピー流量 [W]")


def test_thermal_liquid_example_temperature_and_distinct_energy_flows(page, server):
    base, store = server
    project = store.create("", "warming", _load_example("liquid_warming"))
    store.run(project["path"], project["revision"])
    page.goto(base + "?path=warming")
    tank = page.locator('#list [data-block="Tank1"]')
    expect(tank).to_have_attribute("data-domain", "thermalLiquid")
    rows = tank.locator(".signal:visible input")
    expect(signal(page, "Tank1_T")).to_be_checked()
    expect(page.locator(PLOTS)).to_have_count(2)
    page.click("#clear")
    filter_quantity(page, "T")
    expect(rows).to_have_count(1)
    signal(page, "Tank1_T").check()
    expect(page.locator(PLOTS)).to_have_count(1)
    start, end = page.locator(PLOTS).evaluate(
        "p => [p.data[0].y[0], p.data[0].y.at(-1)]")
    assert start == 293.15 and 333 < end < 333.15

    # Both enthalpy flow through a liquid port and heat transfer use watts.
    filter_quantity(page, "enthalpyFlow")
    expect(rows).to_have_count(2)
    for key in ("Tank1_HA", "Tank1_HB"):
        expect(signal(page, key)).to_be_visible()
    filter_quantity(page, "Q_flow")
    expect(rows).to_have_count(1)
    expect(rows).to_have_value("Tank1_Q_flow")


def test_small_constant_flow_is_distinct_from_zero_on_both_axes(page, server):
    base, store = server
    project = store.create("", "steady-flow", _load_example("liquid_warming"))
    store.run(project["path"], project["revision"])
    page.goto(base + "?path=steady-flow")
    page.click("#new-sheet")
    for key in ("Restriction1_qA", "Restriction1_qB"):
        signal(page, key).check()
    plots = page.locator(PLOTS)
    expect(plots).to_have_count(2)
    for plot, flow in zip(plots.all(), (1e-4, -1e-4)):
        value, (low, high) = plot.evaluate(
            "p => [p.data[0].y[0], p._fullLayout.yaxis.range]")
        assert value == flow
        assert low < flow < high and low <= 0 <= high
        assert high - low < 2 * abs(flow)

    # A pressure trace on the left must not set the scale of the flow on the right.
    signal(page, "Restriction1_qB").uncheck()
    signal(page, "Restriction1_pA").check()
    expect(page.locator(".legend button")).to_have_text(
        ["Restriction1.qA", "Restriction1.pA"])
    page.click("#overlay")
    expect(plots).to_have_count(1)
    plots.evaluate(
        "p => Plotly.relayout(p, {'yaxis2.range': [-1, 1]}).then(() => null)")
    page.click("#fit")
    pressure, flow = plots.evaluate(
        "p => [p._fullLayout.yaxis.range, p._fullLayout.yaxis2.range]")
    assert pressure[0] < 100000 < pressure[1]
    assert flow[0] <= 0 < 1e-4 < flow[1] < 2e-4


def test_water_boiling_example_has_temperature_and_internal_energy_traces(page, server):
    base, store = server
    project = store.create("", "boiling", _load_example("water_boiling"))
    store.run(project["path"], project["revision"])
    page.goto(base + "?path=boiling")
    boiler = page.locator('#list [data-block="Boiler"]')
    expect(boiler).to_have_attribute("data-domain", "twoPhaseFluid")
    expect(signal(page, "Boiler_T")).to_be_checked()
    expect(signal(page, "Boiler_x")).to_be_checked()
    page.click("#clear")
    filter_quantity(page, "specificEnergy")
    expect(boiler.locator(".signal:visible input")).to_have_count(3)
    expect(signal(page, "Boiler_h")).to_be_visible()
    signal(page, "Boiler_uA").check()
    filter_quantity(page, "quality")
    expect(boiler.locator(".signal:visible input")).to_have_count(3)
    signal(page, "Boiler_x").check()
    filter_quantity(page, "T")
    signal(page, "Boiler_T").check()
    expect(page.locator(".plot-heading h3")
           ).to_have_text(["A の比内部エネルギー [J/kg]", "乾き度", "温度 [K]"])
    energy, quality, temperature = page.locator(PLOTS).evaluate_all("""plots => plots.map(plot => {
        const {x, y} = plot.data[0]
        return [y[0], y[x.indexOf(120)], y.at(-1)]
    })""")
    assert quality[0] == 0 and 0 < quality[1] < 1 and quality[2] == 1
    assert 0 < energy[0] < energy[1] < energy[2]
    assert 292 < temperature[0] < 294 and 373 < temperature[1] < 374 < temperature[2]
    page.click("#lang-toggle")
    page.click('[data-lang="en"]')
    expect(page.locator(".plot-heading h3")).to_have_text(
        ["Specific internal energy at A [J/kg]", "Vapor quality", "Temperature [K]"])


def test_receiver_port_filters_and_mass_flow_overlay(page, server):
    base, store = server
    diagram = circuit("TPRec1")
    diagram["settings"]["end_time"] = .002
    project = store.create("", "receiver", diagram)
    store.run(project["path"], project["revision"])
    page.goto(base + "?path=receiver")
    rows = page.locator("#list .signal:visible input")
    expect(signal(page, "TPRec1_level")).to_have_count(0)
    for kind, key in [("T", "T"), ("quality", "x"), ("specificEnergy", "h")]:
        filter_quantity(page, kind)
        expect(rows).to_have_count(5)
        expect(signal(page, "TPRec1_" + key)).to_be_visible()
    for kind, key in [("mass", "M"), ("energy", "U"), ("Q_flow", "Q_flow")]:
        filter_quantity(page, kind)
        expect(rows).to_have_count(1)
        expect(rows).to_have_value("TPRec1_" + key)
    for kind, key in [("enthalpyFlow", "H"), ("pressure", "p"), ("massFlow", "m")]:
        filter_quantity(page, kind)
        expect(rows).to_have_count(4)
        for pin in ("AL", "BL", "AV", "BV"):
            expect(signal(page, "TPRec1_" + key + pin)).to_be_visible()
    signal(page, "TPRec1_mAL").check()
    filter_quantity(page, "pressure")
    signal(page, "TPRec1_pAL").check()
    page.click("#overlay")
    expect(page.locator(".plot-heading h3")).to_have_text("絶対圧力・質量流量")
    expect(page.locator(PLOTS)).to_have_count(1)
    assert page.locator(PLOTS).evaluate("""p => [
        p.layout.yaxis.title.text, p.layout.yaxis2.title.text, p.data.map(s => s.yaxis)
    ]""") == ["Pa", "kg/s", ["y", "y2"]]
