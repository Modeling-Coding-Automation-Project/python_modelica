"""Exercise keyboard and button navigation across the three HTTP origins."""

from urllib.parse import parse_qs, urljoin, urlsplit

import pytest

from tests.browser.editor.helpers import switch_language
from tests.browser.helpers import choose_example, expect, file_command


def test_help_opens_local_documentation_from_each_screen(page, server):
    for source in (page.url, *server[2:]):
        if page.url != source:
            page.goto(source)
        link = page.locator(".menubar nav").get_by_role(
            "link", name="Help", exact=True)
        page.evaluate("window.intact = true")
        page.set_viewport_size({"width": 390, "height": 740})
        expect(link).to_be_in_viewport(ratio=1)
        with page.context.expect_page() as opened:
            link.click()
        manual = opened.value
        expect(manual).to_have_url(
            urljoin(source, "/help/documents/README.html"))
        expect(manual.locator("h1")).to_have_text("Python Modelica ドキュメント")
        assert manual.evaluate("window.opener === null")
        manual.close()
        expect(page).to_have_url(source)
        assert page.evaluate("window.intact")


def test_block_help_follows_the_selected_block_at_the_end_of_properties(page):
    choose_example(page, "boost")
    link = page.locator("#inspector > #block-help:last-child")
    expect(link).to_have_count(0)
    page.click('#canvas [data-id="d"]')
    base = "/help/documents/reference/blocks/Electrical/Analog/Basic/"
    expect(link).to_have_attribute("href", base + "IdealDiode.html")
    page.locator("#inspector .target-link", has_text="R1.p").click()
    expect(link).to_have_text("ブロックの説明を見る")
    with page.context.expect_page() as opened:
        link.click()
    manual = opened.value
    expect(manual).to_have_url(urljoin(page.url, base + "Resistor.html"))
    expect(manual.locator("h1")).to_have_text("抵抗（Resistor）")
    assert manual.evaluate("window.opener === null")
    manual.close()
    expect(page.locator("#block-name")).to_have_value("R1")
    switch_language(page, "en")
    expect(link).to_have_text("View block reference")


@pytest.mark.parametrize("siblings", [False, True])
def test_linked_tabs_reuse_windows_and_follow_saved_project(page, server, siblings):
    choose_example(page, "double_pendulum")
    name = f"画面切替 & #{int(siblings)}"
    page.keyboard.press("Control+s")
    page.fill("#dirname", name)
    page.click("#submit")
    expect(page.locator("#status")).to_have_text("保存済み")

    def open_tab(source, shortcut, base):
        with page.context.expect_page() as opened:
            source.keyboard.press(shortcut)
        tab = opened.value
        tab.set_default_timeout(5000)
        tab.wait_for_load_state()
        assert tab.url.startswith(base)
        assert parse_qs(urlsplit(tab.url).query) == {"path": [name]}
        expect(tab.locator("#project")).to_have_value(name)
        expect(tab.locator("header .actions a")).to_have_count(2)
        return tab

    viewer = open_tab(page, "Control+r", server[2])
    mechanism = open_tab(page if siblings else viewer, "Control+t", server[3])
    for tab, keys in ((page, "RT"), (viewer, "ET"), (mechanism, "ER")):
        links = tab.locator("header .actions a")
        for index, key in enumerate(keys):
            expect(links.nth(index)).to_have_attribute(
                "aria-keyshortcuts", f"Control+{key} Control+Alt+{key}")
            assert f"Ctrl+{key}" in links.nth(index).get_attribute("title")
        tab.evaluate("""() => {
            window.intact = true;
            window.projects = [];
            window.addEventListener('message', e => {
                if (e.data?.type === 'pm-project') window.projects.push(e.data.path);
            });
            const parent = window.opener;
            const open = window.open;
            window.open = (...args) => {
                const target = open(...args);
                if (target === parent) window.returned = true;
                return target;
            };
        }""")

    # No reload when moving back to a tab that owns unsaved changes.
    page.fill("[data-setting=end_time]", "1.25")
    page.locator("[data-setting=end_time]").blur()
    viewer.keyboard.press("Control+e")
    viewer.wait_for_function("window.returned")
    expect(page.locator("[data-setting=end_time]")).to_have_value("1.25")
    viewer.click("#mechanism-link")
    mechanism.wait_for_function("window.projects.length === 1")
    mechanism.keyboard.press("Control+Alt+r")
    viewer.wait_for_function("window.projects.length === 1")
    viewer.evaluate("window.returned = false")
    mechanism.click("#editor-link")
    (mechanism if siblings else viewer).wait_for_function("window.returned")

    # Existing tabs can select a different project without opening more tabs.
    file_command(page, "saveAs")
    page.fill("#dirname", name + " B")
    page.click("#submit")
    expect(page.locator("#project-name")).to_have_text(name + " B")
    page.keyboard.press("Control+Alt+t")
    expect(mechanism.locator("#project")).to_have_value(name + " B")
    mechanism.click("#viewer-link")
    expect(viewer.locator("#project")).to_have_value(name + " B")
    assert len(page.context.pages) == 3
    for tab in (page, viewer, mechanism):
        assert tab.evaluate("window.intact")


def test_popup_blocked_reports_failure(page):
    page.evaluate("window.open = () => null")
    page.keyboard.press("Control+r")
    expect(page.locator("#toast.error")).to_contain_text("ポップアップ")


def test_navigation_leaves_number_shortcuts_to_browser(page):
    for key in "123":
        assert page.evaluate("""key => window.dispatchEvent(new KeyboardEvent('keydown', {
            key, code: 'Digit' + key, ctrlKey: true, cancelable: true
        }))""", key)
