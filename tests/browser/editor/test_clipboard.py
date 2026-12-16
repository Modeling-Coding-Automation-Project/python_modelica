"""Block shortcuts, clipboard snapshots and connections within pasted selections."""

import json

from tests.browser.helpers import choose_example, expect


def test_copy_uses_original_parameters_and_increments_custom_names(page):
    page.click("[data-type=Capacitor]")
    name = page.locator("#block-name")
    capacitance = page.locator("[data-param=C]")
    name.fill("Buffer9")
    capacitance.fill("0.002")
    page.fill("[data-initial=v]", "7.5")
    page.check("[data-read=v]")
    page.locator("#canvas").focus()
    page.keyboard.press("r")
    page.keyboard.press("Control+c")
    # Edits after copying must not change the clipboard.
    capacitance.fill("0.004")
    capacitance.press("Enter")
    for expected in ("Buffer10", "Buffer11"):
        page.keyboard.press("Control+v")
        expect(name).to_have_value(expected)
        expect(capacitance).to_have_value("0.002")
        expect(page.locator("[data-initial=v]")).to_have_value("7.5")
        expect(page.locator("[data-read=v]")).to_be_checked()
        expect(page.locator(".rotation")).to_contain_text("270°")
    expect(page.locator("#canvas .block-name")).to_have_text(["Buffer9", "Buffer10", "Buffer11"])
    name.fill("Filter")
    name.press("Enter")
    page.keyboard.press("Control+c")
    page.keyboard.press("Control+v")
    expect(name).to_have_value("Filter1")


def test_select_all_paste_and_undo_as_one_edit(page):
    choose_example(page, "heatsink")
    selected = page.locator("#canvas .block:has(.body.selected)")
    blocks = page.locator("#canvas .block")
    wires = page.locator("#canvas .wire")
    page.keyboard.press("Control+a")
    expect(selected).to_have_count(8)
    page.keyboard.press("Control+c")
    page.keyboard.press("Control+v")
    expect(blocks).to_have_count(16)
    expect(wires).to_have_count(16)
    expect(selected).to_have_count(8)
    assert len(set(blocks.locator(".block-name").all_text_contents())) == 16
    page.keyboard.press("Control+z")
    expect(blocks).to_have_count(8)
    expect(wires).to_have_count(8)
    page.keyboard.press("Control+y")
    expect(blocks).to_have_count(16)
    expect(wires).to_have_count(16)


def test_paste_remaps_only_internal_connections_and_translates_bends(page, server):
    choose_example(page, "heatsink")
    page.click('#canvas [data-id="v"]')
    page.click('#canvas [data-id="r"]', modifiers=["Shift"])
    page.keyboard.press("Control+c")
    page.keyboard.press("Control+v")
    expect(page.locator("#canvas .block:has(.body.selected) .block-name")).to_have_text(["V2", "Rheat2"])
    page.keyboard.press("Control+s")
    page.fill("#dirname", "pasted-pair")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    data = json.loads((server[0] / "pasted-pair/diagram.json").read_bytes())
    original, heater = data["blocks"][:2]
    source_copy, heater_copy = data["blocks"][-2:]
    dx, dy = source_copy["x"] - original["x"], source_copy["y"] - original["y"]
    assert (dx, dy) != (0, 0)
    assert (heater_copy["x"], heater_copy["y"]) == (heater["x"] + dx, heater["y"] + dy)
    assert len(data["connections"]) == 9
    wire = data["connections"][-1]
    assert wire["from"] == {"block": source_copy["id"], "pin": "p"}
    assert wire["to"] == {"block": heater_copy["id"], "pin": "p"}
    assert wire["points"] == [
        {"x": point["x"] + dx, "y": point["y"] + dy}
        for point in data["connections"][0]["points"]
    ]


def test_clipboard_shortcuts_edit_text_in_name_field(page):
    choose_example(page, "heatsink")
    page.click('#canvas [data-id="r"]')
    page.keyboard.press("Control+c")
    name = page.locator("#block-name")
    name.click()
    for key in ("Control+a", "Control+c", "End", "Control+v"):
        name.press(key)
    expect(name).to_have_value("Rheat1Rheat1")
    expect(page.locator("#canvas .block")).to_have_count(8)
    expect(page.locator("#canvas .body.selected")).to_have_count(1)
