"""Chart layout, signal selection, measurements and export."""

from unicodedata import normalize

import numpy as np
import pytest

from tests.browser.helpers import expect
from tests.browser.viewer.helpers import PLOTS, signal
from tests.support.circuits import circuit


def test_guide_explains_graph_controls(page):
    def compact(text):
        return "".join(normalize("NFKC", text).split())

    page.click("#guide")
    table = page.locator("#dialog .guide table")
    expect(table).to_be_visible()
    rows = table.locator("tbody tr")
    expect(rows).to_have_count(6)
    functions = {}
    for row in rows.all():
        action, description = row.locator("th, td").all_inner_texts()
        functions[compact(action)] = compact(description)

    assert "拡大" in functions["ドラッグ"]
    assert "移動" in functions["Shift+ドラッグ"]
    for action, axis in [("マウスホイール", "横軸"), ("Shift+マウスホイール", "縦軸")]:
        description = functions[action]
        assert axis in description and "拡大" in description and "縮小" in description
    assert any(term in functions["ダブルクリック"] for term in ("全体", "リセット"))
    measure = functions[compact("2点計測（Dual cursor mode）")]
    for term in ("クリック", "C1", "C2", "差分"):
        assert term in measure


def test_filter_select_and_overlay(page):
    voltage = signal(page, "R1_v")
    voltage.check()
    expect(page.locator(PLOTS)).to_be_visible()
    page.click("#clear")
    expect(page.locator("#no-plot")).to_be_visible()
    expect(voltage).not_to_be_checked()

    page.fill("#filter", "R1")
    expect(signal(page, "V1_v")).not_to_be_visible()
    voltage.check()
    plots = page.locator(PLOTS)
    expect(plots).to_have_count(1)
    expect(plots).to_be_visible()
    signal(page, "R1_i").check()
    page.click("#stack")
    expect(plots).to_have_count(2)
    page.click("#overlay")
    expect(plots).to_have_count(1)
    page.wait_for_function("selector => document.querySelector(selector)?.data?.length === 2",
                           arg=PLOTS)


def test_individual_charts_fill_three_by_three_in_check_order(page, server):
    base, store = server
    names = [f"R{i}" for i in range(1, 11)]
    store.create("", "individual-layout", circuit(*names))
    # Select in reverse list order to distinguish check order from diagram order.
    keys = [f"{name}_{q}" for name in reversed(names) for q in ("i", "v")]
    np.savez_compressed(store.root / "individual-layout/result.npz", time=[0., 1.],
                        **{key: [0., i] for i, key in enumerate(keys, 1)})
    page.set_viewport_size({"width": 1900, "height": 1180})
    page.goto(base + "?path=individual-layout")
    expect(signal(page, keys[0])).to_be_visible()
    expect(page.locator("#layout button").first).to_have_id("individual")
    expect(page.locator("#individual")).to_have_attribute("aria-pressed", "true")
    cards = page.locator("#graphs .plot-card")

    def check_positions(selected):
        expect(cards).to_have_count(len(selected))
        positions = cards.evaluate_all("""cards => cards.map(card => {
            const {left, top} = card.getBoundingClientRect()
            return [card.querySelector('.legend button').textContent, Math.round(left), Math.round(top)]
        })""")
        xs = sorted({x for _, x, _ in positions})
        ys = sorted({y for _, _, y in positions})
        cells = {label: (ys.index(y) + 1, xs.index(x) + 1) for label, x, y in positions}
        expected = [
            (1, 1), (2, 1), (3, 1), (1, 2), (2, 2), (3, 2), (1, 3), (2, 3), (3, 3),
            (4, 1), (5, 1), (6, 1), (4, 2), (5, 2), (6, 2), (4, 3), (5, 3), (6, 3),
            (7, 1), (8, 1),
        ]
        assert [cells[key.replace("_", ".")] for key in selected] == expected[:len(selected)]

    for n, key in enumerate(keys, 1):
        signal(page, key).check()
        check_positions(keys[:n])
        if n == 9:
            expect(cards.last).to_be_in_viewport(ratio=0.99)
            frame = cards.first.evaluate("card => [card.offsetWidth, card.offsetHeight]")
        if n in (10, 19):
            sizes = cards.evaluate_all("cards => cards.map(card => [card.offsetWidth, card.offsetHeight])")
            for size in sizes:
                assert size == pytest.approx(frame, abs=1)

    workspace = page.locator("#workspace-results")
    expect(cards.last).not_to_be_in_viewport()
    workspace.evaluate("el => el.scrollTop = el.scrollHeight")
    expect(cards.last).to_be_in_viewport(ratio=0.99)
    assert workspace.evaluate("el => el.scrollTop") > 0

    signal(page, keys[1]).uncheck()
    check_positions(keys[:1] + keys[2:])


def test_new_sheet_starts_without_selected_signals(page):
    signal(page, "R1_v").check()
    signal(page, "R1_i").check()
    page.click("#overlay")
    expect(page.locator("#graphs .legend button")).to_have_count(2)
    expect(page.locator("#no-plot")).not_to_be_visible()
    page.click("#new-sheet")
    expect(page.locator("#individual")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#no-plot")).to_be_visible()
    expect(page.locator("#list input:checked")).to_have_count(0)
    expect(page.locator("#export")).to_be_disabled()

    page.locator("#tabs button[aria-pressed]").first.click()
    expect(page.locator("#overlay")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#list input:checked")).to_have_count(2)
    expect(page.locator(PLOTS)).to_have_count(1)
    expect(page.locator("#graphs .legend button")).to_have_count(2)


def test_switch_project_and_refresh_after_rerun(page, server):
    page.select_option("#project", "別回路")
    voltage = signal(page, "R2_v")
    expect(voltage).not_to_be_checked()
    voltage.check()
    plotted_voltage = """value =>
        document.querySelector('#graphs .js-plotly-plot')?.data?.[0]?.y?.[0] === value"""
    page.wait_for_function(plotted_voltage, arg=12)

    store = server[1]
    project = store.load("別回路")
    project["diagram"]["blocks"][0]["parameters"]["V"] = 9
    saved = store.save(**project)
    store.run(saved["path"], saved["revision"])
    page.click("#refresh")
    page.wait_for_function(plotted_voltage, arg=9)
    expect(page.locator("#project")).to_have_value("別回路")
    expect(voltage).to_be_checked()
    expect(page.locator("#list input:checked")).to_have_count(1)


def test_dual_cursors_zoom_and_reset(page):
    signal(page, "R1_v").check()
    signal(page, "R1_i").check()
    expect(page.locator(PLOTS)).to_have_count(2)
    graph = page.locator(PLOTS).first
    area = graph.locator(".nsewdrag")
    area.hover()
    page.mouse.wheel(0, -120)
    page.wait_for_function("""() => Array.from(document.querySelectorAll('#graphs .plot'))
        .every(plot => plot._fullLayout.xaxis.range[1] - plot._fullLayout.xaxis.range[0] < .002)""")
    page.click("#fit")
    page.click("#measure")
    expect(page.locator("#readout")).to_be_visible()
    page.wait_for_function("""() => document.querySelector('#graphs .plot')._fullLayout.height < 190""")
    bounds = area.bounding_box()
    for i, x in enumerate([0.04, 0.96], 1):
        page.mouse.click(bounds["x"] + bounds["width"] * x, bounds["y"] + bounds["height"] * .5)
        expect(graph.locator(".shapelayer path")).to_have_count(i)
    expect(page.locator("#values tbody tr").first.locator("td").last).to_have_text("0.002")
    expect(page.locator("#values tbody tr").last.locator("td").last).to_have_text("0")
    page.click("#reset-points")
    expect(graph.locator(".shapelayer path")).to_have_count(0)
    page.click("#exit-measure")
    expect(page.locator("#readout")).not_to_be_visible()


def test_style_xy_and_export(page, tmp_path):
    signal(page, "R1_i").check()
    page.select_option("#x-axis", "V1_v")
    page.wait_for_function("""() =>
        document.querySelector('#graphs .js-plotly-plot')?.data?.[0]?.x?.[0] === 12""")
    page.locator(".legend button").click()
    page.fill("#line-label", "負荷電流")
    page.select_option("#marker", "circle")
    page.select_option("#dash", "dash")
    page.click("#style-form .primary")
    expect(page.locator(".legend")).to_have_text("負荷電流")
    page.wait_for_function("""() => {
        const p = document.querySelector('#graphs .plot')
        return p.data[0].x[0] === 12 && p.data[0].line.dash === "dash" && p.data[0].mode === "lines+markers"
    }""")
    for ext in ("csv", "html"):
        page.click("#export")
        with page.expect_download() as download:
            page.click("#" + ext)
        download.value.save_as(tmp_path / ("result." + ext))
    assert (tmp_path / "result.csv").read_text().splitlines()[:2] == [
        "time,V1_v,R1_i", "0,12,0.12",
    ]
    page.context.set_offline(True)
    page.goto((tmp_path / "result.html").as_uri())
    expect(page.locator(".js-plotly-plot .legendtext")).to_have_text("負荷電流")
