"""Gas signals, overlay axes and exhaust thrust in the waveform viewer."""

from tests.browser.helpers import expect
from tests.browser.viewer.helpers import PLOTS, filter_quantity, signal
from tests.support.circuits import circuit


def test_blowdown_nozzle_thrust_and_pressure_mass_flow_overlay(page, server):
    base, store = server
    diagram = circuit("GTank1", "GNozzle1", "GRes1", wires=[
        ("GTank1.A", "GNozzle1.A"), ("GNozzle1.B", "GRes1.A"),
    ])
    diagram["blocks"][0]["initial"] = {"P": 250000, "T": 1000}
    diagram["settings"]["end_time"] = .01
    project = store.create("", "blowdown", diagram)
    store.run(project["path"], project["revision"])
    page.goto(base + "?path=blowdown")
    expect(page.locator("#list [data-block=GNozzle1]")
           ).to_have_attribute("data-domain", "gas")
    filter_quantity(page, "pressure")
    signal(page, "GTank1_P").check()
    filter_quantity(page, "massFlow")
    signal(page, "GNozzle1_mA").check()
    page.click("#overlay")
    expect(page.locator(".plot-heading h3")).to_have_text("絶対圧力・質量流量")
    expect(page.locator(PLOTS)).to_have_count(1)
    filter_quantity(page, "f")
    signal(page, "GNozzle1_thrust").check()
    expect(page.locator(".plot-heading h3")
           ).to_have_text(["絶対圧力・質量流量", "推力 [N]"])
    thrust = page.locator(PLOTS).last.evaluate("p => Array.from(p.data[0].y)")
    assert thrust[0] > thrust[-1] > 0
