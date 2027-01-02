"""Mechanical waveform selection, dual axes and mixed-domain projects."""

import numpy as np
import pytest

from tests.browser.helpers import expect
from tests.browser.viewer.helpers import PLOTS, filter_quantity, signal
from tests.support.circuits import circuit


def test_driveline_state_ratios_and_mechanical_losses(page, server):
    base, store = server
    store.create("", "driveline", circuit("Clutch1", "Converter1"))
    fields = {"Clutch1": "phi w tau S M lossPower",
              "Converter1": "phi w tau wI wT tauT speedRatio torqueRatio lossPower"}
    columns = {f"{name}_{key}": [0, 1] for name,
               keys in fields.items() for key in keys.split()}
    np.savez_compressed(store.root / "driveline/result.npz",
                        time=[0, 1], **columns)
    page.goto(base + "?path=driveline")
    descriptions = page.locator("#list .signal:visible small")
    for kind, label in [("speedRatio", "速度比"), ("torqueRatio", "トルク比"), ("clutchState", "クラッチ状態")]:
        filter_quantity(page, kind)
        expect(descriptions).to_have_text([label])
    signal(page, "Clutch1_M").check()
    filter_quantity(page, "lossPower")
    expect(descriptions).to_have_text(["損失動力 [W]"] * 2)
    signal(page, "Converter1_lossPower").check()
    page.click("#overlay")
    expect(page.locator(".plot-heading h3")
           ).to_have_text(["クラッチ状態", "損失動力 [W]"])
    expect(page.locator(PLOTS)).to_have_count(2)
    assert page.locator(PLOTS).first.evaluate(
        "p => p.data[0].line.shape") == "hv"
    page.click("#lang-toggle")
    page.click('[data-lang="en"]')
    expect(page.locator(".plot-heading h3")
           ).to_have_text(["Clutch state", "Power loss [W]"])


@pytest.fixture(scope="module")
def motion(server):
    base, store = server
    diagram = circuit("M1", "F1", "Ref1", "J1", "Torque1", "RRef1", "V1", "GND1", "Mass1", wires=[
        ("F1.n", "Ref1.p"), ("F1.p", "M1.p"), ("Torque1.n",
                                               "RRef1.p"), ("Torque1.p", "J1.p"),
        ("V1.n", "GND1.p"),
    ])
    diagram["settings"] = {"time_step": 0.001,
                           "end_time": 0.2, "solver": "rk4"}
    diagram["blocks"][1]["controller"] = {"write": ["F"]}
    diagram["blocks"][4]["controller"] = {"write": ["tau0"]}
    diagram["controller_code"] = "F1_F = 2 if time < 0.1 else -2\nTorque1_tau0 = 1 if time < 0.05 else -0.5"
    project = store.create("", "motion", diagram)
    store.run(project["path"], project["revision"])
    return base + "?path=motion"


def test_mechanical_filters_separate_velocity_voltage_and_write_parameters(page, motion):
    page.goto(motion)
    toggle = page.locator("#quantity-toggle")
    expect(toggle).to_be_visible()
    top = page.locator("#list").bounding_box()["y"]
    toggle.click()
    options = page.locator("#quantity label:visible")
    expect(options).to_have_text([
        "すべて", "電圧", "電流", "温度", "熱流量", "位置", "速度", "力", "角度", "角速度", "トルク", "Write",
    ])
    assert options.evaluate_all(
        "items => items.every(item => item.scrollWidth <= item.clientWidth)")
    assert page.locator("#list").bounding_box()["y"] == top
    page.keyboard.press("Escape")
    descriptions = page.locator("#list .signal:visible small")
    filter_quantity(page, "v")
    expect(descriptions).to_have_text(["電圧 [V]"] * 2)
    filter_quantity(page, "velocity")
    expect(descriptions).to_have_text(["速度 [m/s]", "相対速度 [m/s]", "速度 [m/s]"])
    filter_quantity(page, "f")
    expect(descriptions).to_have_text(["力 [N]"] * 3)
    filter_quantity(page, "write")
    expect(page.locator("#list .signal:visible input")).to_have_count(2)
    page.click("#check-all")
    expect(page.locator(PLOTS)).to_have_count(2)
    assert page.locator(PLOTS).evaluate_all("ps => ps.map(p => [p.data[0].name, p.data[0].line.shape])") == [
        ["F1.F", "hv"], ["Torque1.tau0", "hv"],
    ]
    filter_quantity(page)
    page.fill("#filter", "relative angular velocity")
    expect(descriptions).to_have_text(["相対角速度 [rad/s]"])
    page.click("#lang-toggle")
    page.click('[data-lang="en"]')
    expect(descriptions).to_have_text(["Relative angular velocity [rad/s]"])
    toggle.click()
    expect(options).to_have_count(12)
    assert options.evaluate_all(
        "items => items.every(item => item.scrollWidth <= item.clientWidth)")


def test_quantity_dropdown_scrolls_on_short_screens_and_translates_selection(page, motion):
    page.set_viewport_size({"width": 1024, "height": 440})
    page.goto(motion)
    menu = page.locator("#quantity")
    page.click("#quantity-toggle")
    assert menu.evaluate(
        "m => m.scrollHeight > m.clientHeight && m.getBoundingClientRect().bottom <= innerHeight")
    for kind in ("v", "velocity", "write"):
        menu.locator(f'[data-kind="{kind}"]').check()
    expect(page.locator("#quantity-summary")).to_have_text("3 種類を選択中")
    page.click("#lang-toggle")
    page.click('[data-lang="en"]')
    expect(page.locator("#quantity-summary")).to_have_text("3 selected")
    expect(page.locator("#quantity-toggle")
           ).to_have_attribute("title", "Voltage, Velocity, Write")
    page.click("#quantity-toggle")
    menu.locator('[data-kind=""]').check()
    expect(page.locator("#quantity-summary")).to_have_text("All")


def test_motion_overlay_and_csv(page, motion, server):
    page.goto(motion)
    page.click("#overlay")
    keys = ["M1_s", "M1_v", "M1_f", "J1_phi", "J1_w", "J1_tau", "V1_v"]
    for key in keys:
        signal(page, key).check()
    expect(page.locator(".plot-heading h3")).to_have_text([
        "電圧 [V]", "位置 [m]", "速度・力", "角度 [rad]", "角速度・トルク",
    ])
    expect(page.locator(PLOTS)).to_have_count(5)
    assert page.locator(PLOTS).evaluate_all("""plots => plots.filter(p => p.layout.yaxis2).map(p => [
        p.layout.yaxis.title.text, p.layout.yaxis2.title.text, p.data.map(s => [s.name, s.yaxis])
    ])""") == [
        ["m/s", "N", [["M1.v", "y"], ["M1.f", "y2"]]],
        ["rad/s", "N·m", [["J1.w", "y"], ["J1.tau", "y2"]]],
    ]
    page.click("#file-menu-button")
    with page.expect_download() as download:
        page.click("#csv")
    csv = download.value.path()
    assert csv.read_text().splitlines()[0] == ",".join(["time", *keys])
    with np.load(server[1].root / "motion/result.npz") as data:
        np.testing.assert_array_equal(np.loadtxt(csv, delimiter=",", skiprows=1, unpack=True),
                                      [data[key] for key in ["time", *keys]])
    page.click("#stack")
    expect(page.locator(PLOTS)).to_have_count(7)
    page.select_option("#x-axis", "J1_phi")
    expect(page.locator(PLOTS).first.locator(
        ".xtitle")).to_have_text("J1.phi [rad]")


def test_rotational_units_fit_svg_overlay(page, motion):
    page.route("**/plotly.min.js", lambda route: route.abort())
    page.goto(motion)
    page.click("#overlay")
    signal(page, "J1_w").check()
    signal(page, "J1_tau").check()
    graph = page.locator(".native-plot")
    expect(graph.locator("path.series")).to_have_count(2)
    for unit in ("rad/s", "N·m"):
        label = graph.get_by_text(unit, exact=True)
        expect(label).to_be_visible()
        # Resolve and measure in one browser call, since resize replaces the SVG text nodes.
        assert label.evaluate_all("""([text]) => {
            const bounds = text.ownerSVGElement.getBoundingClientRect()
            const label = text.getBoundingClientRect()
            return label.left >= bounds.left && label.right <= bounds.right
        }""")
