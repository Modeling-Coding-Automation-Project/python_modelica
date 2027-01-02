"""Passive probes in the editor, controller and waveform viewer."""

import json

import numpy as np

from tests.browser.editor.helpers import open_diagram, screen, switch_language
from tests.browser.helpers import expect
from tests.browser.viewer.helpers import filter_quantity
from tests.support.circuits import circuit


def test_sensor_library_and_read_only_measurements(page):
    page.fill("#search", "センサ")
    tiles = page.locator("#library-tree .tile:visible")
    expect(tiles).to_have_text([
        "電気センサ", "三相交流センサ", "熱センサ", "並進運動センサ", "回転運動センサ",
        "マルチボディセンサ", "等温液体センサ", "熱液体センサ", "二相流体センサ",
    ])
    catalog = page.locator("#config").evaluate(
        "e => JSON.parse(e.textContent).catalog")
    for entry in (b for b in catalog if b["type"].endswith("Sensor")):
        page.locator(f"#library [data-type={entry['type']}]").click()
        block = page.locator("#drawing .block:last-child")
        domain = entry["pinDomains"]["p"]
        expect(block.locator(
            f"[data-pin][data-domain={domain}]")).to_have_count(3)
        for pin, pos in [("p", "-60 0"), ("n", "60 0"), ("ref", "0 60")]:
            expect(block.locator(
                f"[data-pin={pin}]")).to_have_attribute("transform", f"translate({pos})")
        expect(page.locator(
            "#inspector [data-write], #inspector [data-initial]")).to_have_count(0)
        reads = page.locator(
            "#inspector [data-read]").evaluate_all("els => els.map(el => el.dataset.read)")
        expected = [p["name"]
                    for p in entry["parameters"]] + list(entry["measurements"])
        assert sorted(reads) == sorted(expected)
        if entry["type"] == "ThreePhaseSensor":
            expect(page.locator(
                "[data-param=movingAverageTime]")).to_have_value("0")
            expect(page.locator("[data-read=power]")).to_have_count(0)
            for key, label in [("activePower", "有効電力"), ("reactivePower", "無効電力"), ("apparentPower", "皮相電力")]:
                expect(page.locator(
                    f".controller-io tr:has([data-read={key}]) th")).to_have_text(f"{label} {key}")
                page.check(f"[data-read={key}]")
                expect(block.locator(
                    f".controller-port.read[data-signal={key}]")).to_be_visible()
        expect(page.locator("#inspector")).not_to_contain_text("editor.")
    switch_language(page, "en")
    expect(page.locator("#inspector")).to_contain_text(
        "Two-Phase Fluid Sensor")
    expect(page.locator("#inspector")).to_contain_text(
        "Specific internal energy difference")


def test_three_phase_sensor_moving_average_setting(page, server):
    data = circuit("Vac3ph1", "TPS1", "YLoad1", wires=[
        ("Vac3ph1.abc", "TPS1.p"), ("TPS1.n", "YLoad1.abc"),
    ])
    data["blocks"][1]["parameters"].pop("movingAverageTime")
    open_diagram(page, data, [(-210, 0), (0, 0), (210, 0)])
    page.locator("#drawing [data-id=TPS1]").click()
    field = page.locator("[data-param=movingAverageTime]")
    expect(field).to_have_value("0")
    expect(field).to_be_editable()
    expect(page.locator(
        "[data-param=movingAverageTime] + span")).to_have_text("s")
    expect(page.locator("#inspector")).to_contain_text("移動平均時間")
    expect(page.locator("#inspector")).to_contain_text("各相の電圧と電流の瞬時値は変わりません")
    expect(page.locator("[data-write=movingAverageTime]")).to_have_count(0)
    field.fill("-0.02")
    field.press("Enter")
    expect(field).to_have_attribute("data-error", "editor.invalid.nonnegative")
    field.fill("0.02")
    field.press("Enter")
    page.check("[data-read=movingAverageTime]")
    page.check("[data-read=activePower]")
    switch_language(page, "en")
    expect(page.locator("#inspector")).to_contain_text("Moving average time")
    expect(page.locator("#inspector")).to_contain_text(
        "Set 0 s to disable averaging")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "averaging")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("Saved")
    folder = server[0] / "averaging"
    sensor = json.loads((folder / "diagram.json").read_bytes())["blocks"][1]
    assert sensor["parameters"]["movingAverageTime"] == 0.02
    assert sensor["controller"] == {
        "read": ["movingAverageTime", "activePower"]}


def test_series_insertion_controller_read_and_power_plot(page, server):
    data = circuit("V1", "R1", "GND1", wires=[
        ("V1.p", "R1.p"), ("V1.n", "GND1.p"), ("R1.n", "GND1.p"),
    ])
    data["blocks"][0]["rotation"] = 180
    open_diagram(page, data, [(-210, 0), (210, 0), (0, -210)])
    page.locator("#library [data-type=ElectricalSensor]").hover()
    page.mouse.down()
    page.mouse.move(*screen(page, 0, 0), steps=5)
    expect(page.locator("#drawing .insertion-target")).to_have_count(2)
    page.mouse.up()
    expect(page.locator("#inspector .target-link")
           ).to_have_text(["V1.p", "R1.p"])
    sensor = page.locator("#drawing .block:last-child")
    sensor.locator(
        "[data-pin=ref]").drag_to(page.locator("#drawing [data-id=GND1] [data-pin=p]"))
    expect(page.locator("#drawing .wire")).to_have_count(5)
    sensor.click()
    page.check("[data-read=power]")
    page.click("#run")
    page.fill("#dirname", "sensor")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    folder = server[0] / "sensor"
    assert "ES1_power" in (
        folder / "controller.py").read_text(encoding="utf-8")
    with np.load(folder / "result.npz", allow_pickle=False) as result:
        np.testing.assert_allclose(result["ES1_power"], 12**2 / 100)
    with page.context.expect_page() as opened:
        page.click("#viewer-link")
    viewer = opened.value
    group = viewer.locator("#list [data-block=ES1]")
    expect(group).to_have_attribute("data-domain", "electrical")
    filter_quantity(viewer, "power")
    expect(group.locator(".signal:visible")).to_have_count(1)
    group.locator("input[value=ES1_power]").check()
    expect(viewer.locator(".plot-heading h3")).to_have_text("瞬時電力 [W]")
