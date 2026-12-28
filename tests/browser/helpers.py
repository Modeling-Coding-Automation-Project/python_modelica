"""Playwright assertions and common editor actions for browser and desktop tests."""

import pytest

# Imported by the test modules so collection can skip them without Playwright.
expect = pytest.importorskip("playwright.sync_api").expect


def file_command(page, action):
    page.locator('[data-menu="File"]').click()
    page.locator(f'#menu [data-action="{action}"]').click()


def example_card(page, name):
    """Select the card's domain in an open gallery, preserving the UI's tab order."""
    selector = f"[data-example={name}]"
    panel = page.locator(f"#examples section:has({selector})")
    if not panel.is_visible():
        panel_id = panel.get_attribute("id")
        page.locator(f'#example-tabs [aria-controls="{panel_id}"]').click()
    return panel.locator(selector)


def choose_example(page, name="boost"):
    page.get_by_role("button", name="Example", exact=True).click()
    example_card(page, name).click()
