"""Show scalar controller observations alongside ordinary project measurements."""

import csv

import pytest

from tests.browser.helpers import expect
from tests.browser.viewer.helpers import PLOTS, filter_quantity, signal
from tests.support.circuits import circuit, series


@pytest.fixture(scope="module")
def logged(server):
    url, store = server
    diagram = series("R1")
    diagram["settings"].update(
        time_step=.001, controller_time_step=.002, end_time=.02)
    # A block with the same name must retain its own group and units.
    diagram["blocks"][2]["name"] = "controller_log"
    diagram["blocks"][0]["controller"] = {"read": ["v"]}
    diagram["controller_code"] = """
        import numpy as np
        controller["log"]["gain"] = np.int64(round(time * 1000))
        controller["log"]["current"] = {"target": np.float32(V1_v / 2)}
        controller["log"]["power"] = 3
        controller["log"]["flux"] = 4
        controller["log"]['<b>信号, "A"'] = 5
        controller["log"]["skipped"] = [0]
        controller["simulation"]["end_flag"] = time >= .004
    """
    saved = store.create("", "controller-observations", diagram)
    store.run(saved["path"], saved["revision"])
    return url + "?path=" + saved["path"]


def test_controller_filter_step_waveforms_xy_and_restore(page, logged):
    page.goto(logged)
    expect(signal(page, "controller_log_v")).to_be_visible()
    group = page.locator('#list details[data-domain="controllerLog"]')
    expect(group.locator("summary strong")).to_have_text("Controller ログ")
    expect(group.locator(".signal")).to_have_count(5)
    page.fill("#filter", "controller.py")
    expect(page.locator("#list .signal:visible")).to_have_count(5)
    page.fill("#filter", "current.target")
    expect(page.locator("#list .signal:visible input")
           ).to_have_value("controller_log:current.target")
    page.fill("#filter", "")
    filter_quantity(page, "controllerLog")
    expect(signal(page, "controller_log_v")).to_be_hidden()
    expect(signal(page, "controller_log:power")).to_be_visible()
    expect(signal(page, "controller_log:flux")).to_be_visible()
    signal(page, "controller_log:gain").check()
    plot = page.locator(PLOTS)
    expect(plot).to_be_visible()
    assert plot.evaluate("p => Array.from(p.data[0].y)") == [0, 0, 2, 2, 4]
    assert plot.evaluate("p => p.data[0].line.shape") == "hv"
    page.click("#lang-toggle")
    page.click('[data-lang="en"]')
    expect(group.locator("summary strong")).to_have_text("Controller log")
    expect(page.locator("#quantity-summary")).to_have_text("Controller log")
    page.click("#overlay")
    signal(page, "controller_log:current.target").check()
    signal(page, "controller_log:power").check()
    expect(page.locator(".legend button")).to_have_count(3)
    expect(page.locator(".plot-heading h3")).to_have_text("Controller log")
    page.select_option("#x-axis", "controller_log:gain")
    expect(plot).to_be_visible()
    assert plot.evaluate("p => p.data[0].line.shape") == "linear"
    with page.expect_response("**/api/results/waveforms") as saved:
        page.keyboard.press("Control+s")
    assert saved.value.status == 204
    page.reload()
    expect(page.locator("#x-axis")).to_have_value("controller_log:gain")
    expect(signal(page, "controller_log:current.target")).to_be_checked()
    expect(page.locator(".legend button")).to_have_count(3)
    expect(plot).to_be_visible()
    assert plot.evaluate("p => Array.from(p.data[0].x)") == [0, 0, 2, 2, 4]


def test_log_names_are_literal_text_and_valid_csv_columns(page, logged):
    page.goto(logged)
    page.click("#new-sheet")
    page.fill("#filter", "信号")
    row = page.locator("#list .signal:visible")
    expect(row).to_have_text('<b>信号, "A"')
    expect(row.locator("b")).to_have_count(0)
    row.locator("input").check()
    page.select_option("#x-axis", "time")
    expect(page.locator(".legend button")).to_have_text(
        'controller_log.<b>信号, "A"')
    page.click("#file-menu-button")
    with page.expect_download() as download:
        page.click("#csv")
    with download.value.path().open(encoding="utf-8") as source:
        header, *rows = csv.reader(source)
    assert header == ["time", 'controller_log:<b>信号, "A"']
    assert all(float(value) == 5 for _, value in rows)


def test_log_in_steady_state_project_only_appears_as_waveform(page, server):
    url, store = server
    diagram = circuit("Vac3ph1", "YLoad1", wires=[
                      ("Vac3ph1.abc", "YLoad1.abc")])
    diagram["blocks"][0]["parameters"]["steadyState"] = 1
    diagram["blocks"][0]["controller"] = {"read": ["va"]}
    diagram["settings"].update(time_step=.001, end_time=.002)
    diagram["controller_code"] = 'controller["log"]["counter"] = round(1000 * time)'
    saved = store.create("", "controller-steady", diagram)
    store.run(saved["path"], saved["revision"])
    page.goto(url + "?path=" + saved["path"])
    expect(page.locator("#show-phasors")
           ).to_have_attribute("aria-pressed", "true")
    signal(page, "controller_log:counter").check()
    expect(page.locator("#show-waveforms")
           ).to_have_attribute("aria-pressed", "true")
    expect(page.locator(PLOTS)).to_be_visible()
    assert page.locator(PLOTS).evaluate(
        "p => Array.from(p.data[0].y)") == [0, 1, 2]
    page.click("#show-phasors")
    expect(page.locator(
        '#phasor-table [data-signal="controller_log:counter"]')).to_have_count(0)
    expect(page.locator(
        '#phasor-table [data-signal="Vac3ph1_va"]')).to_be_visible()
