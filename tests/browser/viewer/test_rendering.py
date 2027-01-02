"""Plotly loading and recovery, drag previews and SVG fallback."""

import pytest

from tests.browser.helpers import expect
from tests.browser.viewer.helpers import PLOTS, plot_bounds, signal


def test_plotly_recovery_starts_in_parallel_before_first_selection(page):
    bundles, paused, series = [], [], []

    def interrupt_bundle(route):
        part = route.request.headers.get("range")
        bundles.append(part)
        if not part:
            return route.abort()
        # Hold the second byte range until after selection.
        if len(bundles) == 3:
            return paused.append(route)
        route.continue_()

    page.route("**/plotly.min.js", interrupt_bundle)
    page.on("request", lambda req: series.append(req)
            if "/api/results/series?" in req.url else None)
    # A later range must finish while the second is still in flight.
    with page.expect_response(lambda res: res.url.endswith("/plotly.min.js")
                              and res.status == 206 and len(bundles) >= 4):
        page.reload()
    expect(signal(page, "R1_v")).not_to_be_checked()
    assert not series
    signal(page, "R1_v").check()
    expect(page.locator("#plot-loading")).to_be_visible()
    paused.pop().continue_()
    expect(page.locator(PLOTS + " .nsewdrag")).to_be_visible()
    expect(page.locator("#plot-loading")).to_be_hidden()
    signal(page, "R1_i").check()
    expect(page.locator(PLOTS + " .nsewdrag")).to_have_count(2)
    assert bundles.count(None) == 1 and len(set(bundles)) == len(bundles)


def test_loading_indicator_waits_for_slow_render_and_tracks_language(page):
    page.clock.install(time="2026-01-01T00:00:00Z")
    page.reload()
    expect(signal(page, "R1_v")).to_be_visible()
    page.clock.pause_at("2026-01-01T00:01:00Z")
    # Hold rendering independently of the time needed to transfer the samples.
    page.evaluate("""() => {
        const draw = Plotly.newPlot
        Plotly.newPlot = (...args) => new Promise(resolve => {
            window.finishPlot = () => resolve(draw(...args))
        })
    }""")
    loading = page.locator("#plot-loading")
    expect(loading).to_be_hidden()
    signal(page, "R1_v").check()
    page.clock.run_for(249)
    expect(loading).to_be_hidden()
    page.clock.run_for(1)
    expect(loading).to_be_visible()
    page.clock.resume()
    page.wait_for_function("() => !!window.finishPlot")
    expect(loading).to_have_text("読み込み中…")
    page.click("#lang-toggle")
    page.click('[data-lang="en"]')
    expect(loading).to_have_text("Loading…")
    expect(loading).to_be_visible()
    page.evaluate("() => { window.finishPlot() }")
    expect(page.locator(PLOTS + " .nsewdrag")).to_be_visible()
    expect(loading).to_be_hidden()


@pytest.mark.parametrize("renderer", ["plotly", "retry", "svg"])
def test_drag_preview_dims_outside_selection_only(page, renderer):
    if renderer != "plotly":
        def interrupt_bundle(route):
            if renderer == "retry" and "range" in route.request.headers:
                return route.continue_()
            route.abort()

        page.route("**/plotly.min.js", interrupt_bundle)
        page.reload()

    signal(page, "R1_v").check()
    graph = page.locator("#graphs .plot")
    native = renderer == "svg"
    box = plot_bounds(
        page, ".native-plot > g > rect" if native else "#graphs .nsewdrag")
    expect(page.locator(".svg-badge")).to_have_count(int(native))
    mask = graph.locator(".native-zoom" if native else ".zoombox")
    page.mouse.move(box["x"] + .75 * box["width"],
                    box["y"] + .8 * box["height"])
    page.mouse.down()
    page.mouse.move(box["x"] + .25 * box["width"],
                    box["y"] + .2 * box["height"], steps=4)
    expect(mask).to_be_visible()
    expect(mask).to_have_css("fill", "rgba(0, 0, 0, 0.4)")
    # Test the actual cutout, independent of each renderer's SVG transforms.
    assert mask.evaluate("""(path, box) => {
        const inverse = path.getScreenCTM().inverse()
        return [0.1, 0.5, 0.9].map(f => path.isPointInFill(
            new DOMPoint(box.x + f * box.width, box.y + 0.5 * box.height).matrixTransform(inverse)))
    }""", box) == [True, False, True]
    page.mouse.up()
    expect(mask).to_have_count(0)
    if native:
        # The selected half of the original time range no longer contains zero.
        expect(graph.locator(".native-plot text",
               has_text="0.001")).not_to_have_count(0)
        expect(graph.locator(".native-plot").get_by_text("0",
               exact=True)).to_have_count(0)
    else:
        page.wait_for_function(
            "() => document.querySelector('#graphs .plot')._fullLayout.xaxis.range[0] > 0")


def test_svg_recolors_on_focus_and_preserves_explicit_line_color(page):
    page.route("**/plotly.min.js", lambda route: route.abort())
    page.reload()
    signal(page, "R1_v").check()
    page.locator(".legend button").click()
    page.fill("#color", "#df579a")
    page.click("#style-form .primary")
    curve = page.locator(".native-plot path.series")
    expect(curve).to_have_attribute("stroke", "#df579a")
    # Simulate returning to a tab after a preference change in the editor.
    page.evaluate("""() => {
        document.cookie = 'pm_theme=dark; Path=/'
        window.dispatchEvent(new Event('focus'))
    }""")
    expect(page.locator(".native-plot > rect")
           ).to_have_attribute("fill", "#171f2e")
    expect(curve).to_have_attribute("stroke", "#df579a")
    expect(page.locator(".legend i")).to_have_css(
        "background-color", "rgb(223, 87, 154)")


def test_svg_drag_preview_clears_on_cancel_and_skips_pan(page):
    page.route("**/plotly.min.js", lambda route: route.abort())
    page.reload()
    signal(page, "R1_v").check()
    svg = page.locator(".native-plot")
    box = plot_bounds(page, ".native-plot > g > rect")

    def drag():
        page.mouse.move(box["x"] + 50, box["y"] + 80)
        page.mouse.down()
        page.mouse.move(box["x"] + 250, box["y"] + 80, steps=3)

    mask = svg.locator(".native-zoom")
    drag()
    expect(mask).to_be_visible()
    # A horizontal drag selects the entire height.
    assert mask.evaluate("""path => [0.05, 0.95].every(f => {
        const box = path.getBBox()
        return !path.isPointInFill(new DOMPoint(box.x + 150, box.y + f * box.height))
    })""")
    svg.dispatch_event("pointercancel", {"pointerId": 1})
    expect(mask).to_have_count(0)
    page.mouse.up()
    page.keyboard.down("Shift")
    drag()
    expect(mask).to_have_count(0)
    page.mouse.up()
    page.keyboard.up("Shift")
    page.click("#pan")
    drag()
    expect(mask).to_have_count(0)
    page.mouse.up()


@pytest.mark.parametrize("failure", ["unavailable", "throw", "reject"])
def test_plotly_failure_preserves_signals_and_graphs(page, failure):
    def fail_plotly(route):
        if failure == "unavailable":
            return route.abort()
        body = "throw Error('plot')" if failure == "throw" else "return Promise.reject(Error('plot'))"
        route.fulfill(content_type="application/javascript", body=f"""
            window.Plotly = {{
                newPlot() {{ window.plotAttempted = true; {body} }},
                purge() {{}}
            }};
        """)

    page.route("**/plotly.min.js", fail_plotly)
    page.reload()
    signals = page.locator('#list input[type="checkbox"]')
    plots = page.locator("#graphs .plot svg.native-plot")
    expect(signals).to_have_count(6)
    signal(page, "R1_v").check()
    signal(page, "R1_i").check()
    expect(plots).to_have_count(2)
    expect(plots.locator("path.series")).to_have_count(2)
    expect(page.locator("#no-plot")).not_to_be_visible()
    expect(page.locator("#connection")).not_to_contain_text("読み込みエラー")
    if failure != "unavailable":
        assert page.evaluate("window.plotAttempted === true")

    page.click("#clear")
    expect(page.locator("#no-plot")).to_be_visible()
    signal(page, "R1_v").check()
    expect(plots).to_have_count(1)
    expect(plots).to_be_visible()
    expect(plots.locator("path.series")).to_have_count(1)
    expect(page.locator("#no-plot")).not_to_be_visible()
    expect(signals).to_have_count(6)
