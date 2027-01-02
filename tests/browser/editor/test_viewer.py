"""Opening and synchronizing the results viewer from the editor."""

import json
from urllib.parse import parse_qs, urlsplit

import numpy as np

from src.python_modelica import ProjectStore
from tests.browser.editor.helpers import load_rc
from tests.browser.helpers import choose_example, expect, file_command


def test_viewer_opens_in_new_tab_with_current_project(page, server):
    base = server[2]
    link = page.get_by_role("link", name="結果波形を可視化")

    def open_viewer():
        with page.context.expect_page() as opened:
            link.click()
        tab = opened.value
        tab.wait_for_load_state()
        assert tab.url.startswith(base)
        return tab

    choose_example(page)
    tab = open_viewer()
    assert tab.url == base
    tab.close()
    page.keyboard.press("Control+s")
    page.locator("#folders button", has_text="作業").click()
    expect(page.locator("#path")).to_contain_text("作業")
    page.fill("#dirname", "可視化 & #1")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    tab = open_viewer()
    assert parse_qs(urlsplit(tab.url).query) == {"path": ["作業/可視化 & #1"]}
    expect(tab.locator("#no-plot")).to_contain_text("結果がありません")
    page.fill("[data-setting=end_time]", "0.0001")
    page.keyboard.press("Control+Enter")
    expect(page.locator("footer #status")).to_contain_text(
        "実行完了", timeout=15000)
    expect(tab.locator("#samples")).to_have_text("3 点", timeout=8000)
    expect(tab.locator(
        "#tabs button[aria-pressed=true]")).to_have_text("入出力電圧とデューティ比")
    expect(tab.locator("#list input:checked")).to_have_count(3)
    expect(tab.locator("#no-plot")).to_be_hidden()
    expect(tab.locator(".legend button")).to_have_text(
        ["V1.v", "R1.v", "Pulse1.duty"])
    tab.click("#clear")
    expect(tab.locator("#no-plot")).to_be_visible()
    tab.locator('#list input[value="C1_v"]').check()
    tab.locator('#list input[value="L1_i"]').check()
    expect(tab.locator("#graphs .js-plotly-plot")).to_have_count(2)
    tab.close()
    file_command(page, "close")
    expect(link).to_have_attribute("href", base)


def test_run_notifies_viewer_and_updates_waveform_without_polling(page, server):
    load_rc(page)
    page.fill("[data-setting=end_time]", "0.002")
    page.click("#run")
    page.fill("#dirname", "event-first")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)

    tab = page.context.new_page()
    # Only the simulation-complete event should trigger a reload in this tab.
    tab.add_init_script("""
        window.setInterval = () => 0;
        document.addEventListener('visibilitychange', e => e.stopImmediatePropagation(), true);
    """)
    with tab.expect_response("**/api/results/events"):
        tab.goto(server[2] + "?path=event-first")
    expect(tab.locator("#project")).to_have_value("event-first")
    expect(tab.locator("#samples")).to_have_text("3 点")
    tab.locator('#list input[value="R1_i"]').check()
    expect(tab.locator("#graphs .js-plotly-plot")).to_be_visible()

    file_command(page, "saveAs")
    page.fill("#dirname", "自動更新 A")
    page.click("#submit")
    expect(page.locator("#project-name")).to_have_text("自動更新 A")
    page.click('#canvas [data-id="C1"]')
    for voltage in (1, 2):
        page.fill("[data-initial=v]", str(voltage))
        page.click("#run")
        expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
        expect(tab.locator("#project")).to_have_value("自動更新 A")
        assert parse_qs(urlsplit(tab.url).query) == {"path": ["自動更新 A"]}
        voltage_box = tab.locator('#list input[value="C1_v"]')
        if voltage == 1:
            # Save As carries the active selection into the copy, even before its first run.
            expect(voltage_box).to_be_visible()
            current_box = tab.locator('#list input[value="R1_i"]')
            expect(current_box).to_be_checked()
            expect(tab.locator("#list input:checked")).to_have_count(1)
            current_box.uncheck()
            voltage_box.check()
        tab.wait_for_function("""v =>
            document.querySelector('#graphs .js-plotly-plot')?.data?.[0]?.y?.[0] === v
        """, arg=voltage, timeout=5000)
        expect(voltage_box).to_be_checked()
        expect(tab.locator("#list input:checked")).to_have_count(1)
    # Reruns preserve live edits without committing them to either project.
    assert "waveforms" not in json.loads(
        (server[0] / "event-first/diagram.json").read_bytes())
    copy = json.loads((server[0] / "自動更新 A/diagram.json").read_bytes())
    assert [s["key"] for s in copy["waveforms"]
            ["sheets"][0]["selected"]] == ["R1_i"]
    tab.close()


def test_refresh_follows_editor_project_and_clears_old_plots(page, server):
    root, _, viewer_url, _ = server
    load_rc(page)
    page.fill("[data-setting=end_time]", "0.002")
    page.click("#run")
    page.fill("#dirname", "再読込 A")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)

    # B is the newest result, but the editor still has A open.
    store = ProjectStore(root)
    diagram = store.load("再読込 A")["diagram"]
    diagram["settings"]["end_time"] = 0.001
    other = store.create("", "refresh-B", diagram)
    store.run(other["path"], other["revision"])
    store.create("", "再読込 C", diagram)
    tab = page.context.new_page()
    tab.goto(viewer_url)
    expect(tab.locator("#project")).to_have_value("再読込 A")
    expect(tab.locator("#samples")).to_have_text("3 点")
    tab.select_option("#project", "refresh-B")
    expect(tab.locator("#project")).to_have_value("refresh-B")
    expect(tab.locator("#samples")).to_have_text("2 点")

    tab.click("#refresh")
    expect(tab.locator("#project")).to_have_value("再読込 A")
    expect(tab.locator("#samples")).to_have_text("3 点")
    assert parse_qs(urlsplit(tab.url).query) == {"path": ["再読込 A"]}
    tab.locator('#list input[value="C1_v"]').check()
    voltage = tab.locator(
        "#graphs .js-plotly-plot").evaluate("plot => Array.from(plot.data[0].y)")
    with np.load(root / "再読込 A/result.npz", allow_pickle=False) as result:
        np.testing.assert_allclose(voltage, result["C1_v"])

    file_command(page, "open")
    page.locator("#folders button", has_text="再読込 C").click()
    page.click("#submit")
    expect(page.locator("#project-name")).to_have_text("再読込 C")
    tab.click("#refresh")
    expect(tab.locator("#project")).to_have_value("再読込 C")
    assert parse_qs(urlsplit(tab.url).query) == {"path": ["再読込 C"]}
    expect(tab.locator("#connection")).to_contain_text("実行待ち")
    expect(tab.locator("#no-plot")).to_contain_text("結果がありません")
    expect(tab.locator("#graphs .plot")).to_have_count(0)
    tab.close()
