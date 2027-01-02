"""The editor, waveforms and mechanism share a persistent display preference."""

from src.python_modelica.app import _load_example
from src.python_modelica.projects import ProjectStore
from tests.browser.editor.helpers import switch_language
from tests.browser.helpers import expect
from tests.browser.viewer.helpers import PLOTS, signal


def test_view_theme_order_and_persistence(page, server, chromium):
    expect(page.locator("html")).to_have_attribute("data-theme", "light")
    expect(page.locator("#workspace")).to_have_css(
        "background-color", "rgb(248, 250, 253)")
    page.click("[data-type=Resistor]")
    page.fill("[data-param=R]", "123")
    page.click("[data-menu=View]")
    options = page.locator("#menu button")
    expect(options.nth(0)).to_have_text("ライトモード")
    expect(options.nth(1)).to_have_text("ダークモード")
    expect(options.first).to_have_attribute("aria-pressed", "true")
    options.nth(1).click()
    expect(page.locator("#workspace")).to_have_css(
        "background-color", "rgb(16, 23, 37)")
    expect(page.locator("[data-param=R]")).to_have_value("123")
    expect(page.locator("#status")).to_contain_text("未保存の変更")

    # A fresh session only keeps persistent cookies. Check the initial HTML too,
    # so that a slow script load cannot briefly flash the light palette.
    state = page.context.storage_state()
    state["cookies"] = [c for c in state["cookies"] if c["expires"] > 0]
    with chromium.new_context(storage_state=state) as restored:
        tab = restored.new_page()
        for url in server[1:]:
            response = tab.goto(url)
            assert 'data-theme="dark"' in response.text()
            expect(tab.locator("header")).to_have_css(
                "background-color", "rgb(23, 31, 46)")
        tab.goto(server[1])
        switch_language(tab, "en")
        tab.click("[data-menu=View]")
        expect(tab.locator(
            "#menu button[aria-pressed=true]")).to_have_text("Dark mode")
        tab.get_by_role("button", name="Light mode").click()
        tab.reload()
        expect(tab.locator("html")).to_have_attribute("data-theme", "light")


def test_theme_switch_updates_open_viewers_and_keeps_state(page, server):
    root, _, plot_url, mechanism_url = server
    store = ProjectStore(root)
    project = store.create("", "theme-flow", _load_example("liquid_warming"))
    store.run(project["path"], project["revision"])
    store.create("", "theme-motion", _load_example("double_pendulum"))
    plot = page.context.new_page()
    motion = page.context.new_page()
    # Simulate a missed cookie notification on one port. The other viewer
    # receives changes normally, and neither needs to be reloaded or focused.
    plot.add_init_script("""
        window.cookieStore?.addEventListener('change', event => event.stopImmediatePropagation());
    """)
    plot.goto(plot_url + "?path=theme-flow")
    plot.click("#new-sheet")
    signal(plot, "Tank1_T").check()
    graph = plot.locator(PLOTS)
    expect(graph).to_be_visible()
    graph.evaluate(
        "el => Plotly.relayout(el, {'xaxis.range': [10, 20]}).then(() => null)")
    original = graph.evaluate("el => el.data[0].line.color")
    motion.goto(mechanism_url + "?path=theme-motion")
    joint = motion.locator("#joint-list input").first
    joint.check()
    background = motion.locator("#stage").evaluate(
        "el => getComputedStyle(el).backgroundImage")

    page.bring_to_front()
    for mode in ("dark", "light"):
        page.click("[data-menu=View]")
        page.click(f"[data-action={mode}Mode]")
        expect(page.locator("html")).to_have_attribute("data-theme", mode)
        for tab in (plot, motion):
            expect(tab.locator("html")).to_have_attribute("data-theme", mode)
        dark = mode == "dark"
        plot.wait_for_function("""dark => document.querySelector('.js-plotly-plot')
            ._fullLayout.plot_bgcolor === (dark ? '#171f2e' : '#ffffff')""", arg=dark)
        assert graph.evaluate("el => el._fullLayout.xaxis.range") == [10, 20]
        assert (graph.evaluate(
            "el => el.data[0].line.color") != original) == dark
        expect(signal(plot, "Tank1_T")).to_be_checked()
        expect(joint).to_be_checked()
        assert (motion.locator("#stage").evaluate(
            "el => getComputedStyle(el).backgroundImage") != background) == dark
