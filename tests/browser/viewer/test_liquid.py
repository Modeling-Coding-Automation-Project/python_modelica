"""Per-port pressure and volumetric flow waveforms."""

import numpy as np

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
