"""Move a visible wire segment without changing its physical connections."""

import json

from tests.browser.editor.helpers import open_diagram, screen
from tests.browser.helpers import expect, file_command
from tests.support.circuits import circuit


def drag(page, start, end):
    page.mouse.move(*screen(page, *start))
    page.mouse.down()
    page.mouse.move(*screen(page, *end), steps=5)


def test_drag_auto_bend_previews_and_saves_one_undoable_edit(page, server):
    data = circuit("R1", "R2", wires=[("R1.n", "R2.p")])
    open_diagram(page, data, [(-230, 100), (230, -60)])
    wire = page.locator("#drawing .wire .hit")
    original = "-170,-100 0,-100 0,60 170,60"
    expect(wire).to_have_attribute("points", original)
    page.keyboard.press("+")
    # Off-center hit. Only the horizontal displacement of the vertical edge matters.
    drag(page, (2, 10), (84, 36))
    moved = "-170,-100 80,-100 80,60 170,60"
    expect(wire).to_have_attribute("points", moved)
    page.mouse.up()
    expect(page.locator("#drawing .selected .hit")
           ).to_have_attribute("points", moved)
    page.keyboard.press("Control+z")
    expect(wire).to_have_attribute("points", original)
    page.keyboard.press("Control+y")
    expect(wire).to_have_attribute("points", moved)
    page.keyboard.press("Control+s")
    page.fill("#dirname", "wire-drag")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    saved = json.loads((server[0] / "wire-drag/diagram.json").read_bytes())
    assert saved["blocks"] == data["blocks"]
    assert saved["connections"] == [dict(data["connections"][0], points=[
                                         {"x": 80, "y": 100}, {"x": 80, "y": -60}])]
    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="wire-drag").click()
    page.click("#submit")
    expect(wire).to_have_attribute("points", moved)


def test_drag_manual_horizontal_segment_preserves_other_corners_and_cancel(page):
    data = circuit("R1", "R2", wires=[("R1.n", "R2.p")])
    data["connections"][0]["points"] = [
        {"x": -110, "y": 0}, {"x": -110, "y": 100}, {"x": 100,
                                                     "y": 100}, {"x": 100, "y": 0},
    ]
    open_diagram(page, data, [(-250, 0), (250, 0)])
    wire = page.locator("#drawing .wire .hit")
    original = wire.get_attribute("points")
    page.mouse.click(*screen(page, 0, 100))
    expect(page.locator("#drawing .wire.selected")).to_have_count(1)
    expect(page.locator("#toolbar [data-action=undo]")).to_be_disabled()
    drag(page, (0, 100), (32, 134))
    expect(wire).to_have_attribute(
        "points", "-190,0 -110,0 -110,-130 100,-130 100,0 190,0")
    page.keyboard.press("Escape")
    page.mouse.up()
    expect(wire).to_have_attribute("points", original)
    expect(page.locator("#toolbar [data-action=undo]")).to_be_disabled()
    page.keyboard.press("s")
    drag(page, (0, 100), (32, 134))
    page.mouse.up()
    expect(wire).to_have_attribute(
        "points", "-190,0 -110,0 -110,-134 100,-134 100,0 190,0")


def test_drag_straight_wire_keeps_both_pins_and_leaves_crossing_alone(page):
    data = circuit("R1", "R2", "R3", "R4", wires=[
                   ("R1.n", "R2.p"), ("R3.n", "R4.p")])
    for block in data["blocks"][2:]:
        block["rotation"] = 270
    open_diagram(page, data, [(-210, 0), (210, 0), (0, 200), (0, -200)])
    wires = page.locator("#drawing .wire .hit")
    vertical = wires.last.get_attribute("points")
    drag(page, (-80, 0), (-80, 60))
    page.mouse.up()
    expect(wires.first).to_have_attribute(
        "points", "-150,0 -150,-60 150,-60 150,0")
    expect(wires.last).to_have_attribute("points", vertical)
    expect(page.locator("#drawing .junction")).to_have_count(0)
    drag(page, (70, 60), (70, 0))
    page.mouse.up()
    expect(wires.first).to_have_attribute("points", "-150,0 150,0")


def test_drag_branched_wire_moves_shared_waypoints_together(page):
    data = circuit("V1", "R1", "GND1", wires=[("V1.n", "R1.p")])
    open_diagram(page, data, [(-240, 90), (240, 90), (-50, -150)])
    page.locator('#drawing [data-id="GND1"] [data-pin=p]').hover()
    page.mouse.down()
    page.mouse.move(*screen(page, -50, 90), steps=4)
    page.mouse.up()
    wires = page.locator("#drawing .wire .hit")
    dot = page.locator("#drawing .junction")
    expect(dot).to_have_attribute("cy", "-90")
    # Grab the shared side, whose topmost SVG line is the newer branch.
    drag(page, (-100, 90), (-100, 150))
    expect(dot).to_have_attribute("cy", "-150")
    page.mouse.up()
    expect(wires.first).to_have_attribute(
        "points", "-180,-90 -180,-150 -50,-150 180,-150 180,-90")
    assert "-50,-150" in wires.last.get_attribute("points").split()
    page.keyboard.press("Control+z")
    expect(dot).to_have_attribute("cy", "-90")
    page.keyboard.press("Control+y")
    expect(dot).to_have_attribute("cy", "-150")
