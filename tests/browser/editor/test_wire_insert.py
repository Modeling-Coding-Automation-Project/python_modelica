"""Insert a block in series by dropping its two terminals on a straight wire run."""

import json
from runpy import run_path

import pytest

from tests.browser.editor.helpers import MODULE, open_diagram, screen
from tests.browser.helpers import expect
from tests.support.circuits import circuit


def drop_at(page, x, y):
    page.mouse.down()
    page.mouse.move(*screen(page, x, y), steps=5)
    page.mouse.up()


def test_insert_rotated_capacitor_in_bent_wire_is_one_saved_edit(page, server):
    # The return wire runs upwards past the drop target. Its lower end
    # must connect to C1.n, even though C1.p is the first pin in the catalog.
    data = circuit("Vac1", "R1", "C1", wires=[
                   ("Vac1.p", "R1.p"), ("Vac1.n", "R1.n")])
    data["blocks"][0]["rotation"] = data["blocks"][2]["rotation"] = 270
    data["connections"][1]["points"] = [
        {"x": -240, "y": -120}, {"x": 110, "y": -120}, {"x": 110, "y": 120},
    ]
    open_diagram(page, data, [(-240, 0), (-60, 120), (280, 0)])
    capacitor = page.locator("#drawing [data-id=C1]")
    wires = page.locator("#drawing .wire .hit")
    original = wires.evaluate_all(
        "lines => lines.map(line => line.getAttribute('points'))")
    page.mouse.move(*screen(page, 280, 0))
    drop_at(page, 110, 0)
    expect(wires).to_have_count(3)
    expect(capacitor).to_have_attribute("transform", "translate(110 0)")
    vertices = wires.evaluate_all(
        "lines => lines.flatMap(line => line.getAttribute('points').split(' '))")
    assert {"-240,120", "110,120", "110,-120",
            "110,60", "110,-60"} <= set(vertices)

    page.keyboard.press("Control+z")
    expect(capacitor).to_have_attribute("transform", "translate(280 0)")
    assert wires.evaluate_all(
        "lines => lines.map(line => line.getAttribute('points'))") == original
    page.keyboard.press("Control+y")
    expect(wires).to_have_count(3)
    page.keyboard.press("Control+s")
    page.fill("#dirname", "insert-capacitor")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    folder = server[0] / "insert-capacitor"
    saved = json.loads((folder / "diagram.json").read_bytes())
    assert len(saved["connections"]) == 3
    parts = run_path(str(folder / MODULE))["DiagramToSympyPhysical"]().blocks
    assert parts["Vac1"].p.node == parts["R1"].p.node
    assert parts["Vac1"].n.node == parts["C1"].n.node
    assert parts["R1"].n.node == parts["C1"].p.node
    assert parts["C1"].p.node != parts["C1"].n.node


def test_drop_from_library_splits_horizontal_wire_and_undo_removes_block(page):
    data = circuit("R1", "R2", wires=[("R2.p", "R1.n")])
    open_diagram(page, data, [(-230, 0), (230, 0)])
    tile = page.locator("#library [data-type=Capacitor]")
    tile.hover()
    page.mouse.down()
    page.mouse.move(*screen(page, 0, 0), steps=5)
    expect(page.locator("#drawing .wire")).to_have_count(2)
    targets = page.locator("#drawing .insertion-target")
    expect(targets).to_have_count(2)
    expect(page.locator("#ghost")).to_be_hidden()
    page.mouse.move(*screen(page, 0, 120))
    expect(page.locator("#drawing .wire")).to_have_count(1)
    expect(targets).to_have_count(0)
    expect(page.locator("#ghost")).to_be_visible()
    page.mouse.move(*screen(page, 0, 0))
    page.keyboard.press("Escape")
    page.mouse.up()
    expect(targets).to_have_count(0)
    expect(page.locator("#drawing .wire")).to_have_count(1)
    expect(page.locator("#drawing .block")).to_have_count(2)
    tile.hover()
    drop_at(page, 0, 0)
    expect(page.locator("#drawing .wire")).to_have_count(2)
    expect(targets).to_have_count(0)
    expect(page.locator("#inspector .target-link")
           ).to_have_text(["R1.n", "R2.p"])
    page.keyboard.press("Control+z")
    expect(page.locator("#drawing .block")).to_have_count(2)
    expect(page.locator("#drawing .wire .hit")
           ).to_have_attribute("points", "170,0 -170,0")


def test_flipped_block_only_splits_the_aligned_wire_at_a_crossing(page):
    data = circuit("R1", "R2", "R3", "R4", "C1", wires=[
                   ("R1.n", "R2.p"), ("R3.n", "R4.p")])
    data["blocks"][2]["rotation"] = data["blocks"][3]["rotation"] = 270
    data["blocks"][-1]["flipped"] = True
    data["connections"][0]["points"] = [{"x": 0, "y": 0}]
    open_diagram(page, data, [(-230, 0), (230, 0),
                 (0, 200), (0, -200), (180, 150)])
    page.mouse.move(*screen(page, 180, 150))
    drop_at(page, 0, 0)
    expect(page.locator("#drawing .wire")).to_have_count(3)
    expect(page.locator("#drawing [data-id=wire1] .hit")
           ).to_have_attribute("points", "0,-140 0,140")
    expect(page.locator("#inspector .target-link")
           ).to_have_text(["R2.p", "R1.n"])


def test_independent_overlapping_wires_are_not_joined(page):
    data = circuit("R1", "R2", "R3", "R4", "C1", wires=[
                   ("R1.n", "R2.p"), ("R3.n", "R4.p")])
    data["connections"][1]["points"] = [
        {"x": -120, "y": 0}, {"x": 120, "y": 0}]
    open_diagram(page, data, [(-230, 0), (230, 0),
                 (-230, 120), (230, 120), (0, -150)])
    page.mouse.move(*screen(page, 0, -150))
    drop_at(page, 0, 0)
    expect(page.locator("#drawing .wire")).to_have_count(2)
    expect(page.locator("#inspector .target-link")).to_have_count(0)


@pytest.mark.parametrize("name, x", [
    ("Rth1", 0),   # The terminals align, but belong to another domain.
    ("C1", 130),   # Only one terminal fits on the finite segment.
])
def test_drop_without_two_matching_terminals_only_moves_block(page, name, x):
    data = circuit("R1", "R2", name, wires=[("R1.n", "R2.p")])
    open_diagram(page, data, [(-230, 0), (230, 0), (0, 160)])
    page.mouse.move(*screen(page, 0, 160))
    drop_at(page, x, 0)
    expect(page.locator(
        f"#drawing [data-id={name}]")).to_have_attribute("transform", f"translate({x} 0)")
    expect(page.locator("#drawing .wire .hit")
           ).to_have_attribute("points", "-170,0 170,0")


def test_auto_bend_halfway_between_grid_lines_previews_cancels_and_snaps(page):
    data = circuit("R1", "R2", "C1", wires=[("R1.n", "R2.p")])
    data["blocks"][-1]["rotation"] = 90
    open_diagram(page, data, [(-230, 100), (240, -100), (190, 130)])
    wires = page.locator("#drawing .wire .hit")
    original = "-170,-100 5,-100 5,100 180,100"
    expect(wires).to_have_attribute("points", original)
    page.mouse.move(*screen(page, 190, 130))
    page.mouse.down()
    page.mouse.move(*screen(page, 5, 0), steps=5)
    expect(wires).to_have_count(2)
    expect(page.locator(
        "#drawing [data-id=C1] .insertion-target")).to_have_count(2)
    expect(page.locator("#drawing [data-id=C1]")
           ).to_have_attribute("transform", "translate(5 0)")
    page.keyboard.press("Escape")
    page.mouse.up()
    expect(wires).to_have_attribute("points", original)
    expect(page.locator("#drawing .insertion-target")).to_have_count(0)
    expect(page.locator("#toolbar [data-action=undo]")).to_be_disabled()
    page.mouse.move(*screen(page, 190, 130))
    drop_at(page, 5, 0)
    expect(wires.first).to_have_attribute("points", "-170,-100 5,-100 5,-60")
    expect(wires.last).to_have_attribute("points", "5,60 5,100 180,100")
    expect(page.locator("#inspector .target-link")
           ).to_have_text(["R2.p", "R1.n"])


@pytest.mark.parametrize("x", [-110, 0, 110])
def test_insert_on_either_side_of_a_branch_but_not_across_it(page, x):
    data = circuit("R1", "R2", "GND1", "C1", wires=[
                   ("R1.n", "R2.p"), ("GND1.p", "R1.n")])
    for wire in data["connections"]:
        wire["points"] = [{"x": 0, "y": 60}]
    open_diagram(page, data, [(-260, 60), (260, 60), (0, -160), (200, -140)])
    page.mouse.move(*screen(page, 200, -140))
    drop_at(page, x, 60)
    dot = page.locator("#drawing .junction")
    expect(dot).to_have_attribute("cx", "0")
    expect(dot).to_have_attribute("cy", "-60")
    expect(page.locator("#drawing .wire")).to_have_count(3 if x else 2)
    if not x:
        expect(page.locator("#inspector .target-link")).to_have_count(0)
        return
    # The ground remains at the tap. The shared trunk must have no bypass.
    page.click("#drawing [data-id=GND1] .block-name")
    connected = page.locator("#inspector .target-link").all_text_contents()
    assert set(connected) == ({"C1.n", "R2.p"} if x < 0 else {"R1.n", "C1.p"})


def test_occupied_terminals_and_commented_blocks_are_not_inserted(page):
    data = circuit("R1", "R2", "C1", "R3", "C2", wires=[
                   ("R1.n", "R2.p"), ("C1.n", "R3.p")])
    data["blocks"][-1]["commented"] = True
    open_diagram(page, data, [(-230, 0), (230, 0),
                 (-100, 160), (180, 160), (0, -160)])
    for x, y in [(-100, 160), (0, -160)]:
        page.mouse.move(*screen(page, x, y))
        drop_at(page, 0, 0)
        expect(page.locator("#drawing .wire")).to_have_count(2)
        expect(page.locator("#drawing [data-id=wire0] .hit")
               ).to_have_attribute("points", "-170,0 170,0")
        page.keyboard.press("Control+z")
