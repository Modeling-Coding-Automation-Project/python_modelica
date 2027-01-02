"""Horizontal reflection changes the drawing while preserving the circuit."""

import json

from tests.browser.editor.helpers import load_rc
from tests.browser.helpers import expect, file_command


def test_flip_wired_block_keep_terminal_identity_and_copy(page, server):
    load_rc(page)
    flip = page.locator("#toolbar [data-action=flip]")
    expect(flip).to_be_disabled()
    block = page.locator('#drawing [data-id="R1"]')
    wire = page.locator('#drawing [data-id="wire0"] .hit')
    block.click()
    page.check("[data-read=v]")
    page.check("[data-write=R]")
    page.focus("#canvas")
    assert wire.get_attribute("points").split()[-1] == "-60,-140"
    page.keyboard.down("t")
    page.keyboard.down("t")  # Auto-repeat must not toggle it back.
    page.keyboard.up("t")
    expect(flip).to_have_attribute("aria-pressed", "true")
    assert wire.get_attribute("points").split()[-1] == "60,-140"
    read = block.locator(".controller-port.read rect").bounding_box()
    write = block.locator(".controller-port.write rect").bounding_box()
    assert read["x"] < write["x"]
    assert block.locator("text").evaluate_all(
        "labels => labels.every(el => el.getCTM().a > 0)")

    page.keyboard.press("r")  # The right pin rotates clockwise to the bottom.
    assert wire.get_attribute("points").split()[-1] == "0,-80"
    page.keyboard.press("Control+z")
    assert wire.get_attribute("points").split()[-1] == "60,-140"
    page.keyboard.press("Control+c")
    page.keyboard.press("Control+v")
    expect(flip).to_have_attribute("aria-pressed", "true")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "flipped")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    saved = json.loads((server[0] / "flipped/diagram.json").read_bytes())
    assert [b["name"] for b in saved["blocks"] if b.get("flipped")] == [
        "R1", "R2"]
    assert saved["connections"][0]["to"] == {"block": "R1", "pin": "p"}
    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="flipped").click()
    page.click("#submit")
    expect(block).to_be_visible()
    assert wire.get_attribute("points").split()[-1] == "60,-140"


def test_flip_selection_is_one_edit_and_typing_does_not_flip(page):
    page.click("[data-type=IdealDiode]")
    flip = page.locator("#toolbar [data-action=flip]")
    page.focus("#block-name")
    page.keyboard.type("test")
    expect(flip).to_have_attribute("aria-pressed", "false")
    page.press("#block-name", "Escape")
    flip.click()
    page.click("[data-type=Resistor]")
    page.keyboard.press("Control+a")
    expect(flip).to_have_attribute("aria-pressed", "mixed")

    def mirrored():
        return page.locator("#drawing .block [data-pin=p]").evaluate_all(
            "pins => pins.map(pin => pin.getCTM().a < 0)")

    assert mirrored() == [True, False]
    page.click('[data-menu="Edit"]')
    page.click("#menu [data-action=flip]")
    assert mirrored() == [False, True]
    page.keyboard.press("Control+z")
    assert mirrored() == [True, False]
    page.keyboard.press("Control+y")
    assert mirrored() == [False, True]


def test_every_component_reflects_its_pins_and_keeps_labels_upright(page):
    # Work inside a subsystem so every catalog entry, including Port, can be created.
    page.click("#library [data-type=Subsystem]")
    page.locator("#drawing .subsystem").dblclick()
    failures = page.evaluate("""async () => {
        const {catalog, model} = await import('/static/build/model.js');
        const {draw, terminal} = await import('/static/build/drawing.js');
        const canvas = document.getElementById('drawing');
        const failures = [];
        for (const {type, pins} of catalog.values()) {
            const block = model.createBlock(type, {x: 37, y: 24});
            for (const rotation of [0, 90, 180, 270]) {
                const b = {...block, rotation};
                const flipped = {...b, flipped: true};
                canvas.innerHTML = draw({blocks: [flipped], connections: []}, null);
                for (const pin of pins) {
                    const before = terminal(b, pin);
                    const after = terminal(flipped, pin);
                    const el = canvas.querySelector('[data-pin="' + pin + '"]');
                    const pos = canvas.getCTM().inverse().multiply(el.getCTM());
                    if (before.x + after.x !== 2*b.x || before.y !== after.y ||
                        Math.abs(pos.e - after.x) > 1e-6 || Math.abs(pos.f + after.y) > 1e-6)
                        failures.push([type, rotation, pin]);
                }
                if ([...canvas.querySelectorAll('text')].some(el => el.getCTM().a <= 0 || el.getCTM().d <= 0))
                    failures.push([type, rotation, 'label']);
            }
        }
        return failures;
    }""")
    assert not failures
