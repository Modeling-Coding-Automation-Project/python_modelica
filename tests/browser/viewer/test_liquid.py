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
    columns = {f"{block}_{key}": [0, 1] for block, fields in keys.items() for key in fields.split()}
    np.savez_compressed(store.root / "liquid/result.npz", time=[0, 1], **columns)
    page.goto(base + "?path=liquid")
    expect(page.locator('#list [data-block="V4_3CC1"]')).to_have_attribute("data-domain", "isothermalLiquid")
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
    expect(page.locator(".plot-heading h3")).to_have_text("Pressure and volumetric flow rate")


def test_thermal_liquid_example_temperature_and_distinct_energy_flows(page, server):
    base, store = server
    project = store.create("", "warming", _load_example("liquid_warming"))
    store.run(project["path"], project["revision"])
    page.goto(base + "?path=warming")
    tank = page.locator('#list [data-block="Tank1"]')
    expect(tank).to_have_attribute("data-domain", "thermalLiquid")
    rows = tank.locator(".signal:visible input")
    filter_quantity(page, "T")
    expect(rows).to_have_count(3)
    signal(page, "Tank1_T").check()
    expect(page.locator(PLOTS)).to_have_count(1)
    start, end = page.locator(PLOTS).evaluate("p => [p.data[0].y[0], p.data[0].y.at(-1)]")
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
    for key in ("Restriction1_qA", "Restriction1_qB"):
        signal(page, key).check()
    plots = page.locator(PLOTS)
    expect(plots).to_have_count(2)
    for plot, flow in zip(plots.all(), (1e-4, -1e-4)):
        value, (low, high) = plot.evaluate("p => [p.data[0].y[0], p._fullLayout.yaxis.range]")
        assert value == flow
        assert low < flow < high and low <= 0 <= high
        assert high - low < 2 * abs(flow)

    # A pressure trace on the left must not set the scale of the flow on the right.
    signal(page, "Restriction1_qB").uncheck()
    signal(page, "Restriction1_pA").check()
    expect(page.locator(".legend button")).to_have_text(["Restriction1.qA", "Restriction1.pA"])
    page.click("#overlay")
    expect(plots).to_have_count(1)
    plots.evaluate("p => Plotly.relayout(p, {'yaxis2.range': [-1, 1]}).then(() => null)")
    page.click("#fit")
    pressure, flow = plots.evaluate("p => [p._fullLayout.yaxis.range, p._fullLayout.yaxis2.range]")
    assert pressure[0] < 100000 < pressure[1]
    assert flow[0] <= 0 < 1e-4 < flow[1] < 2e-4
