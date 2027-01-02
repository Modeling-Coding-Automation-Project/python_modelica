"""Thermal signal selection, plotting and export."""

import numpy as np
import pytest

from tests.browser.helpers import expect
from tests.browser.viewer.helpers import PLOTS, filter_quantity, signal
from tests.support.circuits import circuit


@pytest.fixture(scope="module")
def thermal_project(server):
    base, store = server
    store.create("", "thermal", circuit("Rheat1", "Mass1", "Rth1"))
    np.savez_compressed(store.root / "thermal/result.npz", time=[0, 1], Rheat1_v=[2, 3], Rheat1_i=[2, 3],
                        Rheat1_T=[293, 294], Rheat1_Q_flow=[-4, -9], Mass1_T=[293, 294],
                        Mass1_Q_flow=[4, 5], Rth1_T=[2, 3], Rth1_Q_flow=[2, 3])
    return base + "?path=thermal"


def test_thyristor_heat_combines_gate_thermal_and_write_signals(page, server):
    base, store = server
    data = circuit("Thheat1", "V1", "V2", "Mass1", "GND1", wires=[
        ("V1.p", "Thheat1.A"), ("V2.p", "Thheat1.G"), ("Thheat1.K", "GND1.p"),
        ("V1.n", "GND1.p"), ("V2.n", "GND1.p"), ("Thheat1.heatPort", "Mass1.p"),
    ])
    device, supply, gate = data["blocks"][:3]
    device.update(initial={"vControl": 5}, controller={
                  "write": ["IGT", "tau"]})
    supply["parameters"]["V"] = 0.2
    gate["parameters"]["V"] = 0.7
    data["controller_code"] = "Thheat1_IGT = 0.005\nThheat1_tau = 0.00001"
    data["settings"].update(time_step=1e-6, end_time=20e-6)
    project = store.create("", "thyristor-heat", data)
    store.run(project["path"], project["revision"])
    page.goto(base + "?path=thyristor-heat")
    page.fill("#filter", "ThyristorwithHeat")
    expect(page.locator("#list summary:visible span")).to_have_text("熱出力サイリスタ")
    small = page.locator("#list .signal:visible small")
    expect(small).to_have_text([
        "電圧 [V]", "電流 [A]", "ゲート・カソード間電圧 [V]", "ゲート電流 [A]",
        "温度 [K]", "熱流量 [W]", "内部制御電圧 [V]", "ゲートトリガ電流 [A]", "時定数 [s]",
    ])
    page.click("#lang-toggle")
    page.click('[data-lang="en"]')
    expect(page.locator("#list summary:visible span")
           ).to_have_text("ThyristorwithHeat")
    signal(page, "Thheat1_Q_flow").check()
    expect(page.locator(".plot-heading h3")).to_have_text("Heat flow rate [W]")
    filter_quantity(page, "write")
    expect(small).to_have_text(
        ["Gate trigger current [A]", "Time constant [s]"])


def test_thermal_only_simulation_and_csv(page, server):
    base, store = server
    diagram = circuit("Tsrc1", "Tref1", "Rth1", wires=[
        ("Tsrc1.n", "Tref1.p"), ("Tsrc1.p", "Rth1.p"), ("Rth1.n", "Tref1.p"),
    ])
    diagram["settings"] = {"time_step": 0.001,
                           "end_time": 0.002, "solver": "euler"}
    project = store.create("", "thermal-only", diagram)
    store.run(project["path"], project["revision"])
    page.goto(base + "?path=thermal-only")
    page.click("#quantity-toggle")
    expect(page.locator("#quantity label:visible")
           ).to_have_text(["すべて", "温度", "熱流量"])
    page.keyboard.press("Escape")
    page.fill("#filter", "Rth1")
    page.click("#check-all")
    expect(page.locator(PLOTS)).to_have_count(2)
    page.click("#file-menu-button")
    with page.expect_download() as download:
        page.click("#csv")
    csv = download.value.path()
    assert csv.read_text().splitlines()[0] == "time,Rth1_T,Rth1_Q_flow"
    with np.load(store.root / "thermal-only/result.npz") as data:
        np.testing.assert_array_equal(np.loadtxt(csv, delimiter=",", skiprows=1, unpack=True),
                                      [data["time"], data["Rth1_T"], data["Rth1_Q_flow"]])


def test_quantity_dropdown_combines_types_with_search_and_resets(page, thermal_project):
    page.goto(thermal_project)
    toggle = page.locator("#quantity-toggle")
    menu = page.locator("#quantity")
    all_types = menu.locator('[data-kind=""]')
    voltage = menu.locator('[data-kind="v"]')
    temperature = menu.locator('[data-kind="T"]')
    rows = page.locator("#list .signal:visible")
    expect(toggle).to_contain_text("すべて")
    expect(menu).to_be_hidden()
    toggle.click()
    expect(menu.locator("label:visible")).to_have_text(
        ["すべて", "電圧", "電流", "温度", "熱流量"])
    expect(all_types).to_be_checked()
    voltage.check()
    expect(all_types).not_to_be_checked()
    temperature.check()
    expect(rows).to_have_count(4)
    page.keyboard.press("Escape")
    expect(menu).to_be_hidden()
    expect(toggle).to_contain_text("電圧")
    expect(toggle).to_contain_text("温度")
    page.fill("#filter", "Rheat1")
    expect(rows.locator("small")).to_have_text(["電圧 [V]", "温度 [K]"])
    toggle.click()
    expect(voltage).to_be_checked()
    expect(temperature).to_be_checked()
    all_types.check()
    expect(voltage).not_to_be_checked()
    expect(temperature).not_to_be_checked()
    expect(rows).to_have_count(4)
    voltage.check()
    expect(rows).to_have_count(1)
    voltage.uncheck()
    expect(all_types).to_be_checked()
    page.click("#filter")
    expect(menu).to_be_hidden()
    expect(rows).to_have_count(4)


def test_thermal_filters_and_mixed_layouts(page, thermal_project):
    page.click("#quantity-toggle")
    expect(page.locator('#quantity [data-kind="T"]')).not_to_be_visible()
    page.goto(thermal_project)
    expect(page.locator("#list summary span")
           ).to_have_text(["熱出力抵抗", "熱質量", "熱抵抗"])
    page.fill("#filter", "temperature difference")
    expect(page.locator("#list .signal:visible small")
           ).to_have_text(["温度差 [K]"])
    signal(page, "Rth1_T").check()
    expect(page.locator(".plot-heading h3")).to_have_text("温度差 [K]")
    page.fill("#filter", "")
    filter_quantity(page, "Q_flow")
    expect(page.locator("#list .signal:visible small")
           ).to_have_text(["熱流量 [W]"] * 3)
    page.click("#check-all")
    expect(page.locator(PLOTS)).to_have_count(4)
    filter_quantity(page, "T")
    expect(page.locator("#list .signal:visible small")
           ).to_have_text(["温度 [K]", "温度 [K]", "温度差 [K]"])
    filter_quantity(page)
    page.click("#check-all")
    expect(page.locator(PLOTS)).to_have_count(8)
    for layout in ("stack", "side"):
        page.click("#" + layout)
        expect(page.locator(".plot-heading h3")
               ).to_have_text(["電圧 [V]", "電流 [A]", "温度・温度差 [K]", "熱流量 [W]"])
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
    expect(signal(page, "Rth1_T")).to_have_accessible_name(
        "Rth1.T Temperature difference")
    expect(page.locator(".plot-heading h3")
           ).to_have_text(["Voltage and current", "Temperature and heat flow rate"])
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
