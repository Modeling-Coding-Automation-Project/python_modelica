"""Project-specific waveform selections, sheet layouts and trace styles."""

import json

from tests.browser.helpers import expect
from tests.browser.viewer.helpers import PLOTS, signal
from tests.support.circuits import circuit, series


def test_rename_graph_tabs_and_restore_names(page, server):
    url, store = server
    path = "graph-tab-names"
    created = store.create("", path, series("R1"))
    store.run(path, created["revision"])
    page.goto(url + "?path=" + path)
    tabs = page.locator("#tabs button[aria-pressed]")
    name = page.get_by_role("textbox", name="グラフのタブ名")
    expect(tabs).to_have_text(["グラフ 1"])
    signal(page, "R1_i").check()
    page.click("#new-sheet")
    expect(tabs).to_have_text(["グラフ 1", "グラフ 2"])

    # Double-clicking an inactive page must switch to it and start editing.
    tabs.first.dblclick()
    expect(name).to_be_focused()
    expect(name).to_have_value("グラフ 1")
    expect(signal(page, "R1_i")).to_be_checked()
    name.fill("  電流 <A>  ")
    name.dispatch_event("keydown", {"key": "Enter", "isComposing": True})
    expect(name).to_be_focused()
    name.press("Enter")
    expect(tabs.first).to_have_text("電流 <A>")
    expect(tabs.first).to_be_focused()
    expect(page.locator("#tabs button[title]").first).to_have_attribute(
        "title", "電流 <A> を閉じる")

    tabs.last.click()
    page.keyboard.press("F2")
    expect(name).to_have_value("グラフ 2")
    name.fill("端子電圧")
    with page.expect_response("**/api/results/waveforms") as saved:
        page.keyboard.press("Control+s")
    assert saved.value.status == 204
    page.reload()
    expect(tabs).to_have_text(["電流 <A>", "端子電圧"])
    expect(tabs.last).to_have_attribute("aria-pressed", "true")
    tabs.last.dblclick()
    name.fill("破棄")
    name.press("Escape")
    expect(tabs.last).to_have_text("端子電圧")
    page.keyboard.press("F2")
    name.fill("　")
    page.click("#filter")
    expect(tabs.last).to_have_text("グラフ 2")
    page.keyboard.press("F2")
    expect(name).to_have_count(0)
    page.click("#lang-toggle")
    page.click('[data-lang="en"]')
    expect(tabs).to_have_text(["電流 <A>", "Graph 2"])
    with page.expect_response("**/api/results/waveforms"):
        page.click("#save-project")
    first, last = store.load(path)["diagram"]["waveforms"]["sheets"]
    assert first["name"] == "電流 <A>"
    assert "name" not in last


def test_close_tab_during_rename_and_reuse_its_number(page):
    tabs = page.locator("#tabs button[aria-pressed]")
    page.click("#new-sheet")
    tabs.first.dblclick()
    page.fill("#tabs input", "A")
    # Committing a short name on blur must not move the close button out from under the pointer.
    page.locator("#tabs button[title]").first.click()
    expect(tabs).to_have_text(["グラフ 2"])
    page.click("#new-sheet")
    expect(tabs).to_have_text(["グラフ 2", "グラフ 1"])


def test_save_and_restore_sheets_with_grouped_trace_styles(page, server):
    url, store = server
    path = "waveform-sheets"
    diagram = circuit("Body1")
    diagram["settings"].update(time_step=.01, end_time=.02)
    created = store.create("", path, diagram)
    store.run(path, created["revision"])
    file = store.root / path / "diagram.json"
    before = file.read_bytes()
    page.goto(url + "?path=" + path)
    signal(page, "Body1_z").check()
    signal(page, "Body1_x").check()
    page.click("#overlay")
    page.select_option("#x-axis", "Body1_y")
    # Remove the middle sheet so that its successor's index differs from its position.
    page.click("#new-sheet")
    page.click("#new-sheet")
    page.locator("#tabs .tab").nth(1).locator("button[title]").click()
    page.click("#stack")
    signal(page, "Body1_q").check()
    page.select_option("#x-axis", "Body1_qy")
    page.locator(".legend button").nth(1).click()
    page.fill("#line-label", "姿勢 X")
    page.fill("#color", "#cc2244")
    page.select_option("#dash", "dashdot")
    page.select_option("#marker", "diamond")
    page.click("#style-form .primary")
    expect(page.locator(".legend button").nth(1)).to_have_text("姿勢 X")
    assert file.read_bytes() == before

    with page.expect_response("**/api/results/waveforms") as saved:
        page.click("#save-project")
    assert saved.value.request.method == "PUT" and saved.value.status == 204
    state = json.loads(file.read_bytes())["waveforms"]
    assert state["active"] == 3 and state["phasors"] is False
    first, last = state["sheets"]
    assert (first["index"], first["layout"],
            first["x"]) == (1, "overlay", "Body1_y")
    assert [s["key"] for s in first["selected"]] == ["Body1_z", "Body1_x"]
    assert (last["index"], last["layout"], last["x"]) == (
        3, "stack", "Body1_qy")
    orientation, = last["selected"]
    assert orientation["key"] == "Body1_q"
    assert [t["key"] for t in orientation["traces"]] == [
        f"Body1_q{k}" for k in "wxyz"]
    assert orientation["traces"][1] == dict(key="Body1_qx", label="姿勢 X", color="#cc2244",
                                            dash="dashdot", marker="diamond")
    page.click("#clear")
    page.reload()
    expect(signal(page, "Body1_q")).to_be_checked()
    expect(page.locator("#stack")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#x-axis")).to_have_value("Body1_qy")
    expect(page.locator(".legend button")).to_have_text(
        ["Body1.qw", "姿勢 X", "Body1.qy", "Body1.qz"])
    plot = page.locator(PLOTS)
    expect(plot).to_have_count(1)
    assert plot.evaluate("""p => {
        const {line, marker} = p.data[1]
        return [line.color, line.dash, marker.symbol]
    }""") == ["#cc2244", "dashdot", "diamond"]
    page.locator("#tabs button[aria-pressed]").first.click()
    expect(page.locator("#overlay")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#x-axis")).to_have_value("Body1_y")
    expect(page.locator(".legend button")).to_have_text(["Body1.x", "Body1.z"])
    # Overlay groups by signal type. Individual panels follow selection order.
    page.click("#individual")
    expect(page.locator(".legend button")).to_have_text(["Body1.z", "Body1.x"])


def test_restore_after_results_arrive_and_skip_missing_columns(page, server):
    url, store = server
    path = "waveform-logs"
    diagram = series("R1", "R2")
    diagram["settings"].update(time_step=.001, end_time=.002)
    created = store.create("", path, diagram)
    store.run(path, created["revision"])
    file = store.root / path / "diagram.json"
    page.goto(url + "?path=" + path)
    signal(page, "R2_i").check()
    signal(page, "R1_i").check()
    page.select_option("#x-axis", "R2_v")
    with page.expect_response("**/api/results/waveforms") as saved:
        page.keyboard.press("Control+s")
    assert saved.value.status == 204
    before = file.read_bytes()

    file.with_name("result.npz").unlink()
    page.reload()
    expect(page.locator("#project")).to_have_value(path)
    expect(page.locator("#save-project")).to_be_disabled()
    store.run(path, created["revision"])
    # The open viewer notices a new result without a page reload or a button press.
    expect(page.locator(".legend button")).to_have_text(
        ["R2.i", "R1.i"], timeout=8000)
    expect(page.locator("#x-axis")).to_have_value("R2_v")
    assert file.read_bytes() == before
    # Rerunning after removing R2 invalidates a selected signal and the X axis.
    revised = store.save(
        path, {**series("R1"), "settings": diagram["settings"]}, created["revision"])
    store.run(path, revised["revision"])
    before = file.read_bytes()
    page.click("#refresh")
    expect(signal(page, "R2_i")).to_have_count(0)
    expect(signal(page, "R1_i")).to_be_checked()
    expect(page.locator("#x-axis")).to_have_value("time")
    expect(page.locator(".legend button")).to_have_text(["R1.i"])
    assert file.read_bytes() == before
    with page.expect_response("**/api/results/waveforms") as saved:
        page.keyboard.press("Control+s")
    assert saved.value.status == 204
    sheet, = json.loads(file.read_bytes())["waveforms"]["sheets"]
    assert sheet["x"] == "time"
    assert [s["key"] for s in sheet["selected"]] == ["R1_i"]
