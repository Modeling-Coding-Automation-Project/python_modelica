"""Exercise keyboard and button navigation across the three HTTP origins."""

from urllib.parse import parse_qs, urlsplit

import pytest

from tests.browser.helpers import choose_example, expect, file_command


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

    viewer = open_tab(page, "Control+2", server[2])
    mechanism = open_tab(page if siblings else viewer, "Control+3", server[3])
    for tab in (page, viewer, mechanism):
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
    viewer.keyboard.press("Control+1")
    viewer.wait_for_function("window.returned")
    expect(page.locator("[data-setting=end_time]")).to_have_value("1.25")
    viewer.click("#mechanism-link")
    mechanism.wait_for_function("window.projects.length === 1")
    mechanism.keyboard.press("Control+Alt+2")
    viewer.wait_for_function("window.projects.length === 1")
    viewer.evaluate("window.returned = false")
    mechanism.click("#editor-link")
    (mechanism if siblings else viewer).wait_for_function("window.returned")

    # Existing tabs can select a different project without opening more tabs.
    file_command(page, "saveAs")
    page.fill("#dirname", name + " B")
    page.click("#submit")
    expect(page.locator("#project-name")).to_have_text(name + " B")
    page.keyboard.press("Control+Alt+3")
    expect(mechanism.locator("#project")).to_have_value(name + " B")
    mechanism.click("#viewer-link")
    expect(viewer.locator("#project")).to_have_value(name + " B")
    assert len(page.context.pages) == 3
    for tab in (page, viewer, mechanism):
        assert tab.evaluate("window.intact")


def test_popup_blocked_reports_failure(page):
    page.evaluate("window.open = () => null")
    page.keyboard.press("Control+2")
    expect(page.locator("#toast.error")).to_contain_text("ポップアップ")
