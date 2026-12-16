"""Playwright assertions and common editor actions for browser and desktop tests."""

import pytest

# Imported by the test modules so collection can skip them without Playwright.
expect = pytest.importorskip("playwright.sync_api").expect


def file_command(page, action):
    page.locator('[data-menu="File"]').click()
    page.locator(f'#menu [data-action="{action}"]').click()


def choose_example(page, name="boost"):
    page.get_by_role("button", name="Example", exact=True).click()
    page.locator(f"#dialog[open] [data-example={name}]").click()
