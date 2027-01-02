"""Chart layout, signal selection, measurements and export."""

from unicodedata import normalize

import numpy as np
import pytest

from tests.browser.helpers import expect
from tests.browser.viewer.helpers import PLOTS, filter_quantity, plot_bounds, signal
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
    for term in ("左クリック", "右クリック", "C1", "C2", "差分"):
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


def test_thyristor_gate_and_control_signals_group_by_unit(page, server):
    base, store = server
    store.create("", "thyristor", circuit("Th1"))
    np.savez_compressed(store.root / "thyristor/result.npz", time=[0, 1e-5], Th1_v=[12, 0.04],
                        Th1_i=[0, 1], Th1_vGK=[0, 0.7], Th1_iGK=[0, 0.00964], Th1_vControl=[0, 5])
    page.goto(base + "?path=thyristor")
    labels = page.locator("#list .signal:visible small")
    filter_quantity(page, "i")
    expect(labels).to_have_text(["電流 [A]", "ゲート電流 [A]"])
    filter_quantity(page, "v")
    expect(labels).to_have_text(["電圧 [V]", "ゲート・カソード間電圧 [V]", "内部制御電圧 [V]"])
    page.click("#lang-toggle")
    page.click('[data-lang="en"]')
    signal(page, "Th1_vControl").check()
    expect(page.locator(".plot-heading h3")
           ).to_have_text("Internal control voltage [V]")
    expect(page.locator('.signal:has(input[value="Th1_vControl"])')).to_have_attribute(
        "title", "Th1_vControl  Internal physical variable")
    signal(page, "Th1_vGK").check()
    page.click("#stack")
    expect(page.locator(".plot-heading h3")).to_have_text("Voltage [V]")


def test_same_local_name_in_subsystems_has_distinct_signals(page, server):
    base, store = server
    diagram = circuit("R1")
    arrays = {"R1_v": [0, 10], "R1_i": [0, 0.1]}
    for group, voltage in [("Subsystem1", 20), ("Subsystem2", 30)]:
        child = circuit("R1")
        del child["settings"]
        child["blocks"][0]["id"] = group + "_resistor"
        diagram["blocks"].append(dict(id=group, name=group, type="Subsystem", diagram=child,
                                      x=0, y=0, rotation=0, parameters={}))
        arrays[group + ".R1_v"] = [0, voltage]
        arrays[group + ".R1_i"] = [0, voltage / 100]
    store.create("", "subsystems", diagram)
    np.savez_compressed(store.root / "subsystems/result.npz",
                        time=[0, 1], **arrays)
    page.goto(base + "?path=subsystems")
    expect(page.locator("#list > details > summary strong")
           ).to_have_text(["R1", "Subsystem1", "Subsystem2"])
    expect(page.locator(
        "#list details[data-block] > summary strong")).to_have_text(["R1"] * 3)
    page.fill("#filter", "Subsystem2.R1.v")
    expect(page.locator("#list summary:visible strong")
           ).to_have_text(["Subsystem2", "R1"])
    expect(page.locator("#list .signal:visible .description span")
           ).to_have_text("R1.v")
    expect(page.locator("#list .signal:visible input")
           ).to_have_value("Subsystem2.R1_v")
    signal(page, "Subsystem2.R1_v").check()
    page.fill("#filter", "r1.v")
    expect(page.locator("#list .signal:visible")).to_have_count(3)
    page.click("#check-all")
    page.click("#overlay")
    plot = page.locator(PLOTS)
    expect(plot).to_have_count(1)
    expect(page.locator(".legend button")).to_have_text(
        ["R1.v", "Subsystem1.R1.v", "Subsystem2.R1.v"])
    assert plot.evaluate("p => p.data.map(s => s.y[1])") == [10, 20, 30]


def test_plots_fill_available_width_when_toggling_variable_list(page):
    page.set_viewport_size({"width": 1920, "height": 1080})
    signal(page, "R1_v").check()
    plots = page.locator("#plots")
    full_width = page.locator("main").bounding_box()["width"]
    sidebar_width = page.locator("#signals").bounding_box()["width"]
    initial_width = full_width - sidebar_width
    assert plots.bounding_box()["width"] == initial_width
    chart_width = page.locator(PLOTS).bounding_box()["width"]

    for button, extra in [("#hide-list", sidebar_width), ("#show-list", 0)]:
        page.click(button)
        assert plots.bounding_box()["width"] == initial_width + extra
        page.wait_for_function("""([selector, width]) =>
            document.querySelector(selector)?._fullLayout?.width === width""",
                               arg=[PLOTS, chart_width + extra])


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
    expect(page.locator("#individual")).to_have_attribute(
        "aria-pressed", "true")
    cards = page.locator("#graphs .plot-card")

    def check_positions(selected):
        expect(cards).to_have_count(len(selected))
        positions = cards.evaluate_all("""cards => cards.map(card => {
            const {left, top} = card.getBoundingClientRect()
            return [card.querySelector('.legend button').textContent, Math.round(left), Math.round(top)]
        })""")
        xs = sorted({x for _, x, _ in positions})
        ys = sorted({y for _, _, y in positions})
        cells = {label: (ys.index(y) + 1, xs.index(x) + 1)
                 for label, x, y in positions}
        expected = [
            (1, 1), (2, 1), (3, 1), (1, 2), (2, 2), (3, 2), (1, 3), (2, 3), (3, 3),
            (4, 1), (5, 1), (6, 1), (4, 2), (5, 2), (6, 2), (4, 3), (5, 3), (6, 3),
            (7, 1), (8, 1),
        ]
        assert [cells[key.replace("_", ".")]
                for key in selected] == expected[:len(selected)]

    for n, key in enumerate(keys, 1):
        signal(page, key).check()
        check_positions(keys[:n])
        if n == 9:
            expect(cards.last).to_be_in_viewport(ratio=0.99)
            frame = cards.first.evaluate(
                "card => [card.offsetWidth, card.offsetHeight]")
        if n in (10, 19):
            sizes = cards.evaluate_all(
                "cards => cards.map(card => [card.offsetWidth, card.offsetHeight])")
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
    expect(page.locator("#individual")).to_have_attribute(
        "aria-pressed", "true")
    expect(page.locator("#no-plot")).to_be_visible()
    expect(page.locator("#list input:checked")).to_have_count(0)
    expect(page.locator("#csv")).to_be_disabled()
    expect(page.locator("#html")).to_be_disabled()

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
    page.wait_for_function(
        """() => document.querySelector('#graphs .plot')._fullLayout.height < 190""")
    bounds = area.bounding_box()
    for i, (button, x) in enumerate([("left", 0.04), ("right", 0.96)], 1):
        page.mouse.click(bounds["x"] + bounds["width"] * x, bounds["y"] + bounds["height"] * .5,
                         button=button)
        expect(graph.locator(".shapelayer path")).to_have_count(i)
    expect(page.locator("#values tbody tr").first.locator(
        "td").last).to_have_text("0.002")
    expect(page.locator("#values tbody tr").last.locator(
        "td").last).to_have_text("0")
    page.click("#reset-points")
    expect(graph.locator(".shapelayer path")).to_have_count(0)
    page.click("#exit-measure")
    expect(page.locator("#readout")).not_to_be_visible()


@pytest.mark.parametrize("renderer", ["plotly", "svg"])
def test_cursor_buttons_move_only_their_own_line_on_all_panels(page, renderer):
    native = renderer == "svg"
    if native:
        page.route("**/plotly.min.js", lambda route: route.abort())
        page.reload()
    signal(page, "R1_v").check()
    signal(page, "R1_i").check()
    page.click("#side")
    panels = page.locator("#graphs .plot")
    area = ".native-plot > g > rect" if native else "#graphs .nsewdrag"
    cursors = ".native-plot svg path:not(.series)" if native else ".shapelayer path"
    expect(page.locator(area)).to_have_count(2)
    page.click("#measure")
    expect(page.locator(".cursor-bar [data-cursor]")
           ).to_have_text(["C1 左クリック", "C2 右クリック"])
    values = page.locator("#values tbody tr").first.locator("td")

    def position(panel, fraction):
        box = plot_bounds(page, area, panel)
        return box["x"] + fraction * box["width"], box["y"] + .5 * box["height"]

    # C2 can be placed first. The browser menu must not cover the readout.
    page.evaluate("""() => document.addEventListener('contextmenu', event => {
        window.plotMenu = event
    }, {capture: true, once: true})""")
    page.mouse.click(*position(1, .5), button="right")
    expect(values).to_have_text(["—", "0.001", "—"])
    assert page.evaluate("window.plotMenu.defaultPrevented")
    for panel in panels.all():
        expect(panel.locator(cursors)).to_have_css(
            "stroke", "rgb(36, 103, 231)")
    page.mouse.click(*position(0, .96), button="right")
    expect(values).to_have_text(["—", "0.002", "—"])
    page.mouse.click(*position(0, .5))
    expect(values).to_have_text(["0.001", "0.002", "0.001"])
    page.mouse.click(*position(1, .04))
    expect(values).to_have_text(["0", "0.002", "0.002"])
    for panel in panels.all():
        lines = panel.locator(cursors)
        expect(lines).to_have_count(2)
        expect(lines.first).to_have_css("stroke", "rgb(228, 66, 85)")
        expect(lines.last).to_have_css("stroke", "rgb(36, 103, 231)")

    # Dragging to zoom should preserve both cursor positions.
    page.mouse.move(*position(0, .25))
    page.mouse.down()
    page.mouse.move(*position(0, .75), steps=5)
    expect(panels.first.locator(
        ".native-zoom" if native else ".zoombox")).to_be_visible()
    page.mouse.up()
    expect(values).to_have_text(["0", "0.002", "0.002"])

    # Repeated right clicks must not trigger Plotly's double-click zoom reset.
    x_range = "el => (el.native?.axes ?? el._fullLayout).xaxis.range"
    zoomed = panels.first.evaluate(x_range)
    assert zoomed[0] > 0 and zoomed[1] < .002
    page.mouse.dblclick(*position(0, .5), button="right")
    expect(values).to_have_text(["0", "0.001", "0.001"])
    assert panels.first.evaluate(x_range) == zoomed
    page.click("#reset-points")
    expect(values).to_have_text(["—", "—", "—"])
    expect(panels.locator(cursors)).to_have_count(0)


def test_file_menu_before_help_and_keyboard_navigation(page):
    toggle = page.locator("#file-menu-button")
    menu = page.locator("#file-actions")
    expect(page.locator(".menubar nav > button, .menubar nav > a")
           ).to_have_text(["File", "Help"])
    expect(page.locator(".actions #export")).to_have_count(0)
    toggle.click()
    expect(menu).to_be_visible()
    expect(menu.get_by_role("menuitem")).to_have_count(2)
    expect(page.locator("#html")).to_be_disabled()
    expect(page.locator("#csv")).to_be_disabled()
    page.click("#filter")
    expect(menu).to_be_hidden()

    signal(page, "R1_i").check()
    expect(page.locator("#csv")).to_be_enabled()
    page.set_viewport_size({"width": 390, "height": 760})
    toggle.press("ArrowDown")
    expect(menu).to_be_in_viewport(ratio=1)
    expect(page.locator("#html")).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(page.locator("#csv")).to_be_focused()
    page.keyboard.press("Escape")
    expect(menu).to_be_hidden()
    expect(toggle).to_be_focused()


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
        page.click("#file-menu-button")
        with page.expect_download() as download:
            page.click("#" + ext)
        expect(page.locator("#file-actions")).to_be_hidden()
        download.value.save_as(tmp_path / ("result." + ext))
    assert (tmp_path / "result.csv").read_text().splitlines()[:2] == [
        "time,V1_v,R1_i", "0,12,0.12",
    ]
    page.context.set_offline(True)
    page.goto((tmp_path / "result.html").as_uri())
    expect(page.locator(".js-plotly-plot .legendtext")).to_have_text("負荷電流")
