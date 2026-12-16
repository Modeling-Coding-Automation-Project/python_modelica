"""Thermal signal selection, plotting and export."""

import numpy as np
import pytest

from tests.browser.helpers import expect
from tests.browser.viewer.helpers import PLOTS, signal
from tests.support.circuits import circuit


@pytest.fixture(scope="module")
def thermal_project(server):
    base, store = server
    store.create("", "thermal", circuit("Rheat1", "Mass1", "Rth1"))
    np.savez_compressed(store.root / "thermal/result.npz", time=[0, 1], Rheat1_v=[2, 3], Rheat1_i=[2, 3],
                        Rheat1_T=[293, 294], Rheat1_Q_flow=[-4, -9], Mass1_T=[293, 294],
                        Mass1_Q_flow=[4, 5], Rth1_T=[2, 3], Rth1_Q_flow=[2, 3])
    return base + "?path=thermal"


def test_thermal_only_simulation_and_csv(page, server):
    base, store = server
    diagram = circuit("Tsrc1", "Tref1", "Rth1", wires=[
        ("Tsrc1.n", "Tref1.p"), ("Tsrc1.p", "Rth1.p"), ("Rth1.n", "Tref1.p"),
    ])
    diagram["settings"] = {"time_step": 0.001, "end_time": 0.002, "solver": "euler"}
    project = store.create("", "thermal-only", diagram)
    store.run(project["path"], project["revision"])
    page.goto(base + "?path=thermal-only")
    expect(page.locator("#quantity button:visible")).to_have_text(["すべて", "温度", "熱流量"])
    page.fill("#filter", "Rth1")
    page.click("#check-all")
    expect(page.locator(PLOTS)).to_have_count(2)
    page.click("#export")
    with page.expect_download() as download:
        page.click("#csv")
    csv = download.value.path()
    assert csv.read_text().splitlines()[0] == "time,Rth1_T,Rth1_Q_flow"
    with np.load(store.root / "thermal-only/result.npz") as data:
        np.testing.assert_array_equal(np.loadtxt(csv, delimiter=",", skiprows=1, unpack=True),
                                      [data["time"], data["Rth1_T"], data["Rth1_Q_flow"]])


def test_thermal_filters_and_mixed_layouts(page, thermal_project):
    expect(page.locator('#quantity [data-kind="T"]')).not_to_be_visible()
    page.goto(thermal_project)
    expect(page.locator("#quantity button:visible")).to_have_text(["すべて", "電圧", "電流", "温度", "熱流量"])
    expect(page.locator("#list summary span")).to_have_text(["熱出力抵抗", "熱質量", "熱抵抗"])
    page.fill("#filter", "temperature difference")
    expect(page.locator("#list .signal:visible small")).to_have_text(["温度差 [K]"])
    signal(page, "Rth1_T").check()
    expect(page.locator(".plot-heading h3")).to_have_text("温度差 [K]")
    page.fill("#filter", "")
    page.click('#quantity [data-kind="Q_flow"]')
    expect(page.locator("#list .signal:visible small")).to_have_text(["熱流量 [W]"] * 3)
    page.click("#check-all")
    expect(page.locator(PLOTS)).to_have_count(4)
    page.click('#quantity [data-kind="T"]')
    expect(page.locator("#list .signal:visible small")).to_have_text(["温度 [K]", "温度 [K]", "温度差 [K]"])
    page.click('#quantity [data-kind=""]')
    page.click("#check-all")
    expect(page.locator(PLOTS)).to_have_count(8)
    for layout in ("stack", "side"):
        page.click("#" + layout)
        expect(page.locator(".plot-heading h3")).to_have_text(["電圧 [V]", "電流 [A]", "温度・温度差 [K]", "熱流量 [W]"])
    page.click("#overlay")
    page.select_option("#x-axis", "Mass1_T")
    expect(page.locator(PLOTS)).to_have_count(2)
    assert page.locator(PLOTS).evaluate_all("""plots => plots.map(p => [
        p.layout.yaxis.title.text, p.layout.yaxis2.title.text,
        p.data.map(s => s.yaxis), Array.from(p.data[0].x)
    ])""") == [
        ["V", "A", ["y", "y2"], [293, 294]],
        ["K", "W", ["y", "y2"] * 3, [293, 294]],
    ]
    page.click("#lang-toggle")
    page.click('[data-lang="en"]')
    expect(signal(page, "Rth1_T")).to_have_accessible_name("Rth1.T Temperature difference")
    expect(page.locator(".plot-heading h3")).to_have_text(["Voltage and current", "Temperature and heat flow rate"])
    page.click("#measure")
    expect(page.locator("#values tbody")).to_contain_text("Rheat1.Q_flow [W]")


def test_thermal_overlay_uses_separate_svg_scales(page, thermal_project):
    page.route("**/plotly.min.js", lambda route: route.abort())
    page.goto(thermal_project)
    page.click("#overlay")
    signal(page, "Rheat1_Q_flow").check()
    signal(page, "Mass1_T").check()
    curves = page.locator(".native-plot path.series")
    expect(curves).to_have_count(2)
    assert curves.evaluate_all("""paths => paths.every(path => {
        const {height} = path.getBBox()
        return height > path.ownerSVGElement.height.baseVal.value * .8
    })""")
