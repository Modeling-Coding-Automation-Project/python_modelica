"""Find and navigate blocks already placed on the canvas."""

from tests.browser.editor.helpers import load_rc, switch_language
from tests.browser.helpers import choose_example, expect


def test_find_by_name_or_parameter_and_follow_edits(page):
    load_rc(page)
    canvas = page.locator("#canvas")
    full_height = canvas.bounding_box()["height"]
    pane = page.locator("#block-search")
    query = page.locator("#block-query")
    rows = page.locator("#block-results [data-block-id]")
    page.keyboard.press("f")
    expect(pane).to_be_visible()
    view = canvas.bounding_box()
    assert view["height"] < full_height
    assert pane.bounding_box()["y"] >= view["y"] + view["height"] - 1
    expect(query).to_be_focused()
    expect(rows).to_have_count(4)
    query.fill("nd1")
    expect(rows).to_have_attribute("data-block-id", "GND1")
    query.fill("0.0001")
    expect(rows).to_have_attribute("data-block-id", "C1")
    query.fill("Resistor")  # The component type belongs to library search.
    expect(rows).to_have_count(0)
    query.fill("")
    expect(rows).to_have_count(4)

    query.fill("100")
    expect(rows).to_have_attribute("data-block-id", "R1")
    rows.click()
    expect(page.locator("#block-name")).to_have_value("R1")
    expect(page.locator("#canvas .block:has(.body.selected) .block-name")
           ).to_have_text("R1")
    page.wait_for_function("""() => {
        const rect = document.querySelector('#canvas').getBoundingClientRect()
        const block = document.querySelector('#canvas [data-id="R1"]').getScreenCTM()
        return Math.abs(block.e - rect.left - rect.width / 2) < 1
            && Math.abs(block.f - rect.top - rect.height / 2) < 1
    }""")
    page.fill("[data-param=R]", "225.5")
    page.press("[data-param=R]", "Enter")
    expect(rows).to_have_count(0)
    page.keyboard.press("f")
    expect(query).to_be_focused()
    query.fill("225.5")
    expect(rows).to_have_attribute("data-block-id", "R1")
    query.press("Escape")
    expect(pane).to_be_hidden()
    assert canvas.bounding_box()["height"] == full_height


def test_find_secondary_parameter_in_inspector_units(page):
    page.click("[data-type=SineVoltage]")
    page.fill("[data-param=phase]", "-30")
    page.press("[data-param=phase]", "Enter")
    page.click("[data-menu=Edit]")
    page.click("#menu [data-action=find]")
    # Phase is stored in radians but entered in degrees.
    page.fill("#block-query", "-30")
    expect(page.locator(
        "#block-results [data-block-id]")).to_contain_text("Vac1")


def test_select_result_while_committing_an_inspector_edit(page):
    load_rc(page)
    page.keyboard.press("f")
    query = page.locator("#block-query")
    query.fill("R1")
    query.press("Enter")
    name = page.locator("#block-name")
    expect(name).to_have_value("R1")
    page.keyboard.press("f")
    query.fill("")
    name.fill("Load")
    page.click('#block-results [data-block-id="C1"]')
    expect(name).to_have_value("C1")
    expect(page.locator(
        '#block-results [data-block-id="R1"]')).to_contain_text("Load")


def test_sort_search_results_by_type_without_reordering_diagram(page):
    switch_language(page, "en")
    choose_example(page, "heatsink")
    page.keyboard.press("f")
    rows = page.locator("#block-results [data-block-id]")
    original = ["V1", "Rheat1", "GND1", "Rth1",
                "Mass1", "Rth2", "Tsrc1", "Tref1"]
    expect(rows).to_have_count(len(original))
    expect(rows).to_contain_text(original)
    # The two thermal resistances stay together in both directions.
    page.click("#block-sort")
    expect(rows).to_contain_text(
        ["V1", "GND1", "Rheat1", "Tsrc1", "Mass1", "Tref1", "Rth1", "Rth2"])
    page.click("#block-sort")
    expect(rows).to_contain_text(
        ["Rth1", "Rth2", "Tref1", "Mass1", "Tsrc1", "Rheat1", "GND1", "V1"])
    page.fill("#block-query", "r")
    expect(rows).to_have_count(5)
    expect(rows).to_contain_text(["Rth1", "Rth2", "Tref1", "Tsrc1", "Rheat1"])
    page.click("#close-block-search")
    expect(page.locator("#block-search")).to_be_hidden()
    expect(page.locator("#canvas .block-name")).to_have_text(original)
