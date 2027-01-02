"""Disconnect a wired block by Shift-dragging it on the canvas."""

from tests.browser.editor.helpers import load_rc, open_diagram, screen
from tests.browser.helpers import expect
from tests.support.circuits import circuit


def drag(page, start, end):
    page.mouse.move(*screen(page, *start))
    page.mouse.down()
    page.mouse.move(*screen(page, *end), steps=5)


def test_shift_drag_disconnects_only_the_dragged_block_in_one_edit(page):
    load_rc(page)
    capacitor = page.locator("#drawing [data-id=C1]")
    wires = page.locator("#drawing .wire")
    # Shift-click still toggles selection. The voltage source remains selected
    # when the drag begins, and its other wires must survive.
    page.mouse.click(*screen(page, -180, 0))
    page.keyboard.down("Shift")
    page.mouse.click(*screen(page, 180, 0))
    expect(page.locator("#drawing .body.selected")).to_have_count(2)
    page.mouse.click(*screen(page, 180, 0))
    expect(page.locator("#drawing .body.selected")).to_have_count(1)
    expect(wires).to_have_count(4)
    expect(page.locator("#toolbar [data-action=undo]")).to_be_disabled()

    drag(page, (180, 0), (280, -40))
    expect(wires).to_have_count(2)
    page.mouse.up()
    page.keyboard.up("Shift")
    expect(capacitor).to_have_attribute("transform", "translate(280 40)")
    expect(page.locator("#drawing [data-id=V1]")
           ).to_have_attribute("transform", "translate(-180 0)")
    assert set(wires.evaluate_all("nodes => nodes.map(n => n.dataset.id)")) == {
        "wire0", "wire3"}
    page.keyboard.press("Control+z")
    expect(capacitor).to_have_attribute("transform", "translate(180 0)")
    expect(wires).to_have_count(4)
    page.keyboard.press("Control+y")
    expect(capacitor).to_have_attribute("transform", "translate(280 40)")
    expect(wires).to_have_count(2)


def test_shift_drag_cancel_restores_all_leads_and_normal_drag_keeps_them(page):
    load_rc(page)
    source = page.locator("#drawing [data-id=V1]")
    wires = page.locator("#drawing .wire")
    # V1.n has two wires, in addition to the wire on V1.p.
    page.keyboard.down("Shift")
    drag(page, (-180, 0), (-280, 40))
    expect(wires).to_have_attribute("data-id", "wire1")
    page.keyboard.press("Escape")
    page.mouse.up()
    page.keyboard.up("Shift")
    expect(source).to_have_attribute("transform", "translate(-180 0)")
    expect(wires).to_have_count(4)
    expect(page.locator("#toolbar [data-action=undo]")).to_be_disabled()

    drag(page, (-180, 0), (-280, 40))
    page.mouse.up()
    expect(source).to_have_attribute("transform", "translate(-280 -40)")
    expect(wires).to_have_count(4)


def test_shift_drag_to_another_wire_highlights_only_new_electrical_terminals(page):
    data = circuit("R1", "R2", "R3", "R4", "Rheat1", wires=[
        ("R1.n", "R2.p"), ("R3.n", "Rheat1.p"), ("Rheat1.n", "R4.p"),
    ])
    data["blocks"][-1]["rotation"] = 90
    open_diagram(page, data, [(-230, 100), (230, 100),
                 (-230, -130), (230, -130), (0, -130)])
    heater = page.locator("#drawing [data-id=Rheat1]")
    targets = page.locator("#drawing .insertion-target")
    page.keyboard.down("Shift")
    drag(page, (0, -130), (0, 100))
    expect(targets).to_have_count(2)
    for pin in ("p", "n"):
        expect(heater.locator(f"[data-pin={pin}] .pin")
               ).to_have_css("fill", "rgb(255, 225, 0)")
    expect(heater.locator(
        "[data-pin=heatPort].insertion-target")).to_have_count(0)
    page.keyboard.up("Shift")
    page.mouse.up()
    expect(targets).to_have_count(0)
    expect(page.locator("#drawing .wire")).to_have_count(2)
    expect(page.locator("#inspector .target-link")
           ).to_have_text(["R1.n", "R2.p"])
    page.keyboard.press("Control+z")
    expect(heater).to_have_attribute("transform", "translate(0 130)")
    expect(page.locator("#drawing .wire")).to_have_count(3)
