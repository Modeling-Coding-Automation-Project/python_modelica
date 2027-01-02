"""Plot parameters sampled by the same runner as the electrical and thermal signals."""

import json

import numpy as np
import pytest

from tests import ROOT
from tests.browser.helpers import expect
from tests.browser.viewer.helpers import PLOTS, filter_quantity, signal
from tests.support.circuits import circuit

EXAMPLES = ROOT / "src/python_modelica/examples"


@pytest.fixture(scope="module")
def boost(server):
    url, store = server
    diagram = json.loads((EXAMPLES / "boost.json").read_bytes())
    project = store.create("", "controlled-boost", diagram)
    store.run(project["path"], project["revision"])
    return url + "?path=controlled-boost"


def test_write_filter_and_step_plot_match_saved_duty_cycle(page, boost, server):
    page.click("#quantity-toggle")
    expect(page.locator('#quantity [data-kind="write"]')).to_be_hidden()
    page.goto(boost)
    page.click("#new-sheet")
    filter_quantity(page, "write")
    expect(page.locator("#list .signal:visible small")
           ).to_have_text(["デューティー比"])
    expect(signal(page, "Pulse1_duty")).to_be_visible()
    expect(signal(page, "Pulse1_f")).to_have_count(0)
    page.click("#check-all")
    expect(page.locator(".plot-heading h3")).to_have_text("デューティー比")
    plot = page.locator(PLOTS)
    expect(plot).to_be_visible()
    assert plot.evaluate("p => p.data[0].line.shape") == "hv"
    page.click("#measure")
    expect(page.locator("#values tbody th").last).to_have_text("Pulse1.duty")
    page.click("#file-menu-button")
    with page.expect_download() as download:
        page.click("#csv")
    csv = download.value.path()
    assert csv.read_text().splitlines()[0] == "time,Pulse1_duty"
    with np.load(server[1].root / "controlled-boost/result.npz", allow_pickle=False) as archive:
        np.testing.assert_array_equal(plot.evaluate(
            "p => Array.from(p.data[0].y)"), archive["Pulse1_duty"])
        np.testing.assert_array_equal(np.loadtxt(csv, delimiter=",", skiprows=1, unpack=True),
                                      [archive["time"], archive["Pulse1_duty"]])

    filter_quantity(page)
    page.fill("#filter", "duty cycle")
    expect(page.locator("#list .signal:visible input")
           ).to_have_value("Pulse1_duty")
    page.click("#lang-toggle")
    page.click('[data-lang="en"]')
    expect(page.locator(".plot-heading h3")).to_have_text("Duty cycle")
    page.select_option("#x-axis", "Q1_v")
    expect(plot).to_be_visible()
    assert plot.evaluate("p => p.data[0].line.shape") == "linear"


def test_duty_and_drain_voltage_in_svg_fallback(page, boost):
    page.route("**/plotly.min.js", lambda route: route.abort())
    page.goto(boost)
    page.click("#new-sheet")
    signal(page, "Pulse1_duty").check()
    signal(page, "Q1_v").check()
    page.click("#overlay")
    curves = page.locator(".native-plot path.series")
    expect(curves).to_have_count(2)
    assert curves.evaluate_all(
        "paths => paths.map(p => p.getAttribute('d').includes('H'))") == [False, True]
    page.select_option("#x-axis", "Pulse1_duty")
    expect(page.locator("#x-axis option:checked")).to_have_text("Pulse1.duty")
    expect(curves).to_have_count(2)
    assert not curves.evaluate_all(
        "paths => paths.some(p => p.getAttribute('d').includes('H'))")


def test_pulse_voltage_is_stepped_on_the_time_axis(page, boost):
    page.goto(boost)
    page.click("#new-sheet")
    signal(page, "Pulse1_v").check()
    plot = page.locator(PLOTS)
    expect(plot).to_be_visible()
    assert plot.evaluate("p => p.data[0].line.shape") == "hv"
    assert plot.evaluate("p => [...new Set(p.data[0].y)].sort()") == [0, 5]
    page.select_option("#x-axis", "Q1_i")
    expect(plot).to_be_visible()
    assert plot.evaluate("p => p.data[0].line.shape") == "linear"


def test_comparator_shows_trapezoid_and_stepped_output(page, server):
    url, store = server
    diagram = circuit("Cmp1")
    diagram["settings"]["end_time"] = 0.1
    project = store.create("", "comparator", diagram)
    store.run(project["path"], project["revision"])
    page.goto(url + "?path=comparator")
    signal(page, "Cmp1_v").check()
    signal(page, "Cmp1_vIn").check()
    expect(page.locator(
        '.signal:has(input[value="Cmp1_iDivider"]) small')).to_have_text("分圧電流 [A]")
    plots = page.locator(PLOTS)
    expect(plots).to_have_count(2)
    assert plots.evaluate_all("plots => plots.map(p => [p.data[0].name, p.data[0].line.shape])") == [
        ["Cmp1.v", "hv"], ["Cmp1.vIn", "linear"],
    ]


def test_write_groups_separate_electrical_and_thermal_resistance(page, server):
    url, store = server
    diagram = json.loads((EXAMPLES / "heatsink.json").read_bytes())
    for block in diagram["blocks"]:
        if block["type"] in ("ResistorWithHeatTransfer", "ThermalResistance"):
            block["controller"] = {"write": ["R"]}
    project = store.create("", "resistances", diagram)
    store.run(project["path"], project["revision"])
    page.goto(url + "?path=resistances")
    page.click("#new-sheet")
    filter_quantity(page, "write")
    expect(page.locator("#list .signal:visible small")).to_have_text(
        ["抵抗値 [Ω]", "熱抵抗 [K/W]", "熱抵抗 [K/W]"])
    page.click("#check-all")
    expect(page.locator(PLOTS)).to_have_count(3)
    for layout in ("stack", "side", "overlay"):
        page.click("#" + layout)
        expect(page.locator(".plot-heading h3")
               ).to_have_text(["抵抗値 [Ω]", "熱抵抗 [K/W]"])
        expect(page.locator(PLOTS)).to_have_count(2)
        assert page.locator(PLOTS).evaluate_all("plots => plots.map(p => p.data.map(t => t.name))") == [
            ["Rheat1.R"], ["Rth1.R", "Rth2.R"]]
