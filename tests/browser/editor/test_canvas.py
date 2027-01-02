"""Block selection, wiring, rotation and undo on the canvas."""

import json

import pytest

from tests.browser.editor.helpers import switch_language
from tests.browser.helpers import choose_example, expect, file_command


@pytest.mark.parametrize("button", ["middle", "right"])
def test_mouse_button_drag_pans_without_changing_selection(page, button):
    choose_example(page, "boost")
    block = page.locator('#canvas [data-id="r"]')
    block.click()
    before_block = block.get_attribute("transform")
    drawing = page.locator("#drawing")
    before = drawing.evaluate(
        "node => [node.getScreenCTM().e, node.getScreenCTM().f]")
    box = block.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down(button=button)
    page.mouse.move(x + 80, y + 40, steps=4)
    page.mouse.up(button=button)
    after = drawing.evaluate(
        "node => [node.getScreenCTM().e, node.getScreenCTM().f]")
    assert after == pytest.approx([before[0] + 80, before[1] + 40])
    expect(block).to_have_attribute("transform", before_block)
    expect(block.locator(".body.selected")).to_have_count(1)
    assert not page.locator("#workspace").evaluate(
        "node => node.classList.contains('panning')")


def test_right_drag_preserves_wire_draft_but_right_click_cancels(page):
    choose_example(page, "boost")
    page.locator('#canvas [data-id="l"] [data-pin=p]').click()
    draft = page.locator("#drawing .draft")
    expect(draft).to_have_count(1)
    canvas = page.locator("#canvas").bounding_box()
    x, y = canvas["x"] + 80, canvas["y"] + 80
    page.mouse.move(x, y)
    page.mouse.down(button="right")
    page.mouse.move(x + 80, y + 40, steps=4)
    page.mouse.up(button="right")
    expect(draft).to_have_count(1)
    expect(page.locator("#workspace")).to_have_attribute("data-tool", "wire")
    # Some platforms dispatch the context menu after releasing the button.
    assert not page.locator("#canvas").evaluate("""node => node.dispatchEvent(
        new MouseEvent('contextmenu', {button: 2, bubbles: true, cancelable: true})
    )""")
    expect(draft).to_have_count(1)
    page.mouse.click(x + 80, y + 40, button="right")
    expect(draft).to_have_count(0)
    expect(page.locator("#workspace")).to_have_attribute("data-tool", "select")


def test_shift_selection_toggle_and_group_arrow_keys(page):
    choose_example(page, "boost")
    selected = page.locator("#canvas .block:has(.body.selected)")
    resistor = page.locator('#canvas [data-id="r"]')
    inductor = page.locator('#canvas [data-id="l"]')
    resistor.click()
    inductor.click(modifiers=["Shift"])
    expect(selected.locator(".block-name")).to_have_text(["L1", "R1"])
    expect(page.locator("#inspector")).to_contain_text("2 個のブロックを選択中")
    for action in ("rotate", "duplicate"):
        expect(page.locator(
            f"#toolbar [data-action={action}]")).to_be_disabled()
    expect(page.locator("#toolbar [data-action=delete]")).to_be_enabled()
    page.keyboard.press("ArrowRight")
    page.keyboard.press("s")  # disable snapping
    page.keyboard.press("ArrowUp")
    expect(resistor).to_have_attribute("transform", "translate(350 -1)")
    expect(inductor).to_have_attribute("transform", "translate(-250 -171)")
    inductor.click(modifiers=["Shift"])
    expect(selected.locator(".block-name")).to_have_text(["R1"])
    inductor.click(modifiers=["Shift"])
    switch_language(page, "en")
    expect(page.locator("#inspector")).to_contain_text("2 blocks selected")
    expect(selected).to_have_count(2)
    page.click('#canvas [data-id="c"]')
    expect(selected.locator(".block-name")).to_have_text(["C1"])
    expect(page.locator("#block-name")).to_have_value("C1")
    for action in ("rotate", "duplicate"):
        expect(page.locator(
            f"#toolbar [data-action={action}]")).to_be_enabled()
    resistor.click(modifiers=["Shift"])
    page.keyboard.press("Escape")
    expect(selected).to_have_count(0)


def test_delete_selected_blocks_and_incident_wires_as_one_edit(page):
    choose_example(page, "heatsink")
    blocks = page.locator("#canvas .block")
    wires = page.locator("#canvas .wire")
    page.click('#canvas [data-id="r"]')
    page.click('#canvas [data-id="contact"]', modifiers=["Shift"])
    page.keyboard.press("Delete")
    expect(blocks.locator(".block-name")).to_have_text(
        ["V1", "GND1", "Mass1", "Rth2", "Tsrc1", "Tref1"])
    # Keep only the wires with both ends outside the selection.
    assert set(wires.evaluate_all("nodes => nodes.map(n => n.dataset.id)")) == {
        "w3", "w7", "w8"}
    expect(page.locator("#toolbar [data-action=delete]")).to_be_disabled()
    page.keyboard.press("Control+z")
    expect(blocks).to_have_count(8)
    expect(wires).to_have_count(8)
    page.keyboard.press("Control+y")
    expect(blocks).to_have_count(6)
    expect(wires).to_have_count(3)

    page.keyboard.press("Control+a")
    page.keyboard.press("Delete")
    expect(blocks).to_have_count(0)
    expect(wires).to_have_count(0)


def test_box_selection_drag_undo_and_waypoint_round_trip(page, server):
    choose_example(page, "heatsink")
    drawing = page.locator("#drawing")
    selected = drawing.locator(".block:has(.body.selected)")
    box = page.locator("#canvas .selection-box")
    view = drawing.get_attribute("transform")

    def drag(start, end, *, select=False):
        a, b = drawing.evaluate("""(svg, points) => points.map(([x, y]) => {
            const p = new DOMPoint(x, -y).matrixTransform(svg.getScreenCTM())
            return [p.x, p.y]
        })""", [start, end])
        page.mouse.move(*a)
        page.mouse.down()
        page.mouse.move(*b, steps=6)
        if select:
            expect(box).to_be_visible()
        page.mouse.up()
        expect(box).not_to_be_visible()

    def geometry():
        return drawing.locator(".block, .wire .hit").evaluate_all("""nodes => nodes.map(node =>
            node.getAttribute('transform') || node.getAttribute('points'))""")

    before = geometry()
    drag((-440, 100), (-70, -80), select=True)
    expect(selected.locator(".block-name")).to_have_text(["V1", "Rheat1"])
    # The smaller box clips the heater's body but excludes its center.
    drag((-440, 100), (-210, -80), select=True)
    expect(selected.locator(".block-name")).to_have_text(["V1"])
    page.keyboard.down("Shift")
    drag((-70, -80), (-250, 100), select=True)
    page.keyboard.up("Shift")
    expect(selected.locator(".block-name")).to_have_text(["V1", "Rheat1"])
    assert geometry() == before
    drag((-160, 0), (-110, -30))
    expect(selected).to_have_count(2)
    expect(drawing).to_have_attribute("transform", view)
    expect(drawing.locator(".draft, .wire.selected")).to_have_count(0)
    after = geometry()
    assert after != before
    page.keyboard.press("Control+z")
    assert geometry() == before
    page.keyboard.press("Control+y")
    assert geometry() == after

    page.keyboard.press("Control+s")
    page.fill("#dirname", "group-move")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    data = json.loads((server[0] / "group-move/diagram.json").read_bytes())
    assert [(b["x"], b["y"]) for b in data["blocks"][:3]] == [
        (-310, -30), (-110, -30), (-360, -260)]
    assert len(data["connections"]) == 8
    # Only w1 connects two selected blocks. The bend on w2 stays with the ground.
    assert {w["id"]: w["points"] for w in data["connections"] if w.get("points")} == {
        "w1": [{"x": -310, "y": 170}, {"x": -110, "y": 170}],
        "w2": [{"x": -160, "y": -200}],
    }
    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="group-move").click()
    page.click("#submit")
    expect(drawing.locator(".wire")).to_have_count(8)
    assert geometry() == after


def test_pin_drag_and_duplicate_prevention(page):
    choose_example(page, "boost")
    inductor = page.locator('#canvas [data-id="l"] [data-pin=p]')
    diode = page.locator('#canvas [data-id="d"] [data-pin=p]')
    inductor.drag_to(diode)
    wires = page.locator("#canvas .wire")
    expect(wires).to_have_count(12)
    points = wires.last.locator(".hit").get_attribute("points")
    assert len(set(point.split(",")[1] for point in points.split())) > 1
    diode.drag_to(inductor)
    expect(wires).to_have_count(12)
    expect(page.locator("#toast")).to_contain_text("すでに接続")
    page.keyboard.press("Control+z")
    expect(wires).to_have_count(11)


def test_ground_rotation_and_round_trip(page, server):
    canvas = page.locator("#canvas")
    page.locator("[data-type=ConstantVoltage]").drag_to(
        canvas, target_position={"x": 240, "y": 190})
    tile = page.locator("[data-type=Ground]")
    for term in ("GND", "Ground", "グラウンド"):
        page.fill("#search", term)
        expect(tile).to_be_visible()
    tile.drag_to(canvas, target_position={"x": 410, "y": 420})
    ground = canvas.locator(".block", has_text="GND1")
    expect(ground.locator("[data-pin]")).to_have_count(1)
    expect(ground.locator(".block-value")).to_have_text("0 V")
    expect(page.locator("#inspector")).to_contain_text("0 V")
    expect(page.locator("#inspector .connection")).to_have_count(1)
    expect(page.locator(
        "#inspector [data-initial], #inspector [data-param]")).to_have_count(0)

    canvas.locator("[data-pin=n]").drag_to(ground.locator("[data-pin=p]"))
    wire = canvas.locator(".wire .hit")
    expect(wire).to_have_count(1)
    upright = wire.get_attribute("points").split()[-1]
    ground.locator(".block-name").click()
    expect(page.locator("#inspector .target-link")).to_have_text("V1.n")
    page.keyboard.press("r")
    rotated = wire.get_attribute("points").split()[-1]
    page.keyboard.press("Control+s")
    page.fill("#dirname", "接地回路")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    data = json.loads((server[0] / "接地回路/diagram.json").read_bytes())
    block = data["blocks"][-1]
    assert block["type"] == "Ground" and block["parameters"] == {}
    assert "initial" not in block and block["rotation"] == 270
    assert data["connections"][0]["to"] == {"block": block["id"], "pin": "p"}
    assert upright == f"{block['x']},{-block['y'] - 60}"
    assert rotated == f"{block['x'] + 60},{-block['y']}"

    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="接地回路").click()
    page.click("#submit")
    expect(ground.locator("[data-pin=p]")).to_have_count(1)
    assert wire.get_attribute("points").split()[-1] == rotated
