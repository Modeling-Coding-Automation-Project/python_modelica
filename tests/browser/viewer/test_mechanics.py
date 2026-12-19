"""Mechanical waveform selection, dual axes and mixed-domain projects."""

import numpy as np
import pytest

from tests.browser.helpers import expect
from tests.browser.viewer.helpers import PLOTS, signal
from tests.support.circuits import circuit


@pytest.fixture(scope="module")
def motion(server):
    base, store = server
    diagram = circuit("M1", "F1", "Ref1", "J1", "Torque1", "RRef1", "V1", "GND1", "Mass1", wires=[
        ("F1.n", "Ref1.p"), ("F1.p", "M1.p"), ("Torque1.n", "RRef1.p"), ("Torque1.p", "J1.p"),
        ("V1.n", "GND1.p"),
    ])
    diagram["settings"] = {"time_step": 0.001, "end_time": 0.2, "solver": "rk4"}
    diagram["blocks"][1]["controller"] = {"write": ["F"]}
    diagram["blocks"][4]["controller"] = {"write": ["tau0"]}
    diagram["controller_code"] = "F1_F = 2 if time < 0.1 else -2\nTorque1_tau0 = 1 if time < 0.05 else -0.5"
    project = store.create("", "motion", diagram)
    store.run(project["path"], project["revision"])
    return base + "?path=motion"


def test_mechanical_filters_separate_velocity_voltage_and_write_parameters(page, motion):
    page.goto(motion)
    buttons = page.locator("#quantity button:visible")
    expect(buttons).to_have_text([
        "すべて", "電圧", "電流", "温度", "熱流量", "位置", "速度", "力", "角度", "角速度", "トルク", "Write",
    ])
    assert buttons.evaluate_all("buttons => buttons.every(b => b.scrollWidth <= b.clientWidth)")
    descriptions = page.locator("#list .signal:visible small")
    page.click('#quantity [data-kind="v"]')
    expect(descriptions).to_have_text(["電圧 [V]"] * 2)
    page.click('#quantity [data-kind="velocity"]')
    expect(descriptions).to_have_text(["速度 [m/s]", "相対速度 [m/s]", "速度 [m/s]"])
    page.click('#quantity [data-kind="f"]')
    expect(descriptions).to_have_text(["力 [N]"] * 3)
    page.click('#quantity [data-kind="write"]')
    expect(page.locator("#list .signal:visible input")).to_have_count(2)
    page.click("#check-all")
    expect(page.locator(PLOTS)).to_have_count(2)
    assert page.locator(PLOTS).evaluate_all("ps => ps.map(p => [p.data[0].name, p.data[0].line.shape])") == [
        ["F1.F", "hv"], ["Torque1.tau0", "hv"],
    ]
    page.click('#quantity [data-kind=""]')
    page.fill("#filter", "relative angular velocity")
    expect(descriptions).to_have_text(["相対角速度 [rad/s]"])
    page.click("#lang-toggle")
    page.click('[data-lang="en"]')
    expect(descriptions).to_have_text(["Relative angular velocity [rad/s]"])
    assert buttons.evaluate_all("buttons => buttons.every(b => b.scrollWidth <= b.clientWidth)")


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
    page.click("#export")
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
    expect(page.locator(PLOTS).first.locator(".xtitle")).to_have_text("J1.phi [rad]")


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
