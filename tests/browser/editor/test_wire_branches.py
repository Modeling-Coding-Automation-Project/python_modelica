"""Connect a terminal to a routed wire without adding a component."""

import json
from runpy import run_path

import pytest

from tests.browser.editor.helpers import open_diagram, screen
from tests.browser.helpers import expect, file_command
from tests.support.circuits import circuit


def drag_to_wire(page, block, pin, x, y):
    page.locator(f'#drawing [data-id="{block}"] [data-pin="{pin}"]').hover()
    page.mouse.down()
    page.mouse.move(*screen(page, x, y), steps=5)


@pytest.mark.parametrize("horizontal", [True, False])
def test_off_grid_tap_is_straight_in_preview_and_saved_on_both_wires(page, server, horizontal):
    data = circuit("R1", "R2", "R3", wires=[("R1.n", "R2.p")])
    if horizontal:
        for block in data["blocks"][:2]:
            block["rotation"] = 270
        positions = [(0, 240), (0, -240), (200, 35)]
        cursor, tap, lead = (0, 37), {"x": 0, "y": 35}, "140,-35 0,-35"
    else:
        data["blocks"][2]["rotation"] = 270
        positions = [(-240, 0), (240, 0), (35, -200)]
        cursor, tap, lead = (33, 0), {"x": 35, "y": 0}, "35,140 35,0"
    open_diagram(page, data, positions)
    drag_to_wire(page, "R3", "p", *cursor)
    expect(page.locator("#drawing .draft")).to_have_attribute("points", lead)
    page.mouse.up()
    expect(page.locator("#drawing .wire")).to_have_count(2)
    assert page.locator("#drawing .wire .hit").last.get_attribute(
        "points").startswith(lead + " ")
    page.keyboard.press("Control+s")
    folder = "straight-horizontal" if horizontal else "straight-vertical"
    page.fill("#dirname", folder)
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    saved = json.loads((server[0] / folder / "diagram.json").read_bytes())
    assert [wire["points"] for wire in saved["connections"]] == [[tap], [tap]]


@pytest.mark.parametrize("snapped_y", [30, 40])
def test_saved_branch_aligns_with_subsystem_pin_between_grid_lines(page, snapped_y):
    data = circuit("R1", "R2", wires=[("R1.n", "R2.p"), ("Arm.Port1", "R1.n")])
    for block in data["blocks"]:
        block["rotation"] = 270
    port = dict(id="Port1", name="Port1", type="Port", parameters={},
                domain="electrical", x=0, y=0, rotation=180)
    data["blocks"].append(dict(id="Arm", name="Arm", type="Subsystem", parameters={}, rotation=0,
                               width=180, height=120, diagram=dict(version=1, blocks=[port], connections=[])))
    data["connections"][0]["points"] = [{"x": 0, "y": 40}, {"x": 0, "y": 30}]
    data["connections"][1]["points"] = [{"x": 0, "y": snapped_y}]
    open_diagram(page, data, [(0, 240), (0, -240), (250, 35)])
    branch = page.locator('#drawing [data-id="wire1"] .hit')
    assert branch.get_attribute("points").startswith("140,-35 0,-35 ")
    expect(page.locator("#drawing .junction")).to_have_attribute("cy", "-35")


def test_off_grid_tap_respects_a_manual_bend(page):
    data = circuit("R1", "R2", "R3", wires=[("R1.n", "R2.p")])
    for block in data["blocks"][:2]:
        block["rotation"] = 270
    open_diagram(page, data, [(0, 240), (0, -240), (200, 35)])
    page.click('#drawing [data-id="R3"] [data-pin="p"]')
    page.mouse.click(*screen(page, 80, 41))
    page.mouse.click(*screen(page, 0, 41))
    expect(page.locator("#drawing .junction")).to_have_attribute("cy", "-40")
    assert "80,-40" in page.locator(
        "#drawing .wire .hit").last.get_attribute("points").split()


def test_ground_branch_undo_reject_same_node_and_reload(page, server):
    data = circuit("V1", "R1", "GND1", wires=[("V1.n", "R1.p")])
    open_diagram(page, data, [(-240, 90), (240, 90), (-50, -150)])
    wires = page.locator("#drawing .wire")
    junction = page.locator("#drawing .junction")
    original = wires.locator(".hit").get_attribute("points")
    # The cursor is a few pixels off the line. Snap to the segment itself.
    drag_to_wire(page, "GND1", "p", -51, 87)
    expect(page.locator("#drawing .branch-target")).to_be_visible()
    page.mouse.up()
    expect(wires).to_have_count(2)
    expect(junction).to_have_attribute("cx", "-50")
    expect(junction).to_have_attribute("cy", "-90")
    expect(page.locator("#drawing .draft")).to_have_count(0)
    page.keyboard.press("Control+z")
    expect(wires.locator(".hit")).to_have_attribute("points", original)
    expect(junction).to_have_count(0)
    page.keyboard.press("Control+y")
    expect(junction).to_have_count(1)
    # Dropping onto the other half would create a redundant path to R1.p.
    drag_to_wire(page, "GND1", "p", 120, 90)
    page.mouse.up()
    expect(wires).to_have_count(2)
    expect(page.locator("#toast")).to_contain_text("すでに接続")

    page.keyboard.press("Control+s")
    page.fill("#dirname", "ground-branch")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    folder = server[0] / "ground-branch"
    data = json.loads((folder / "diagram.json").read_bytes())
    assert len(data["blocks"]) == 3
    base, branch = data["connections"]
    assert branch["from"] == {"block": "GND1", "pin": "p"}
    assert branch["to"] == base["from"]
    assert {
        "x": -50, "y": 90} in base["points"] and {"x": -50, "y": 90} in branch["points"]
    model = run_path(str(folder / "diagram_to_sympy_physical.py")
                     )["DiagramToSympyPhysical"]()
    parts = model.blocks
    assert parts["GND1"].p.node == parts["V1"].n.node == parts["R1"].p.node
    assert parts["R1"].p.node != parts["R1"].n.node
    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="ground-branch").click()
    page.click("#submit")
    expect(junction).to_have_count(1)
    page.click('#drawing [data-id="R1"]')
    expect(page.locator("#inspector .target-link")
           ).to_have_text(["V1.n", "GND1.p"])


def test_vertical_thermal_branch_keeps_bends_and_crossings_separate(page):
    data = circuit("Rth1", "Rth2", "Mass1", "V1", "R1", wires=[
        ("Rth1.n", "Rth2.p"), ("V1.n", "R1.p"),
    ])
    open_diagram(page, data, [(-140, 160), (140, -160),
                 (230, 90), (-240, 0), (240, 0)])
    wires = page.locator("#drawing .wire")
    junction = page.locator("#drawing .junction")
    expect(junction).to_have_count(0)
    drag_to_wire(page, "Mass1", "p", -100, 0)
    expect(page.locator("#drawing .branch-target")).to_be_hidden()
    page.mouse.up()
    expect(page.locator("#toast")).to_contain_text("直接接続できません")
    expect(wires).to_have_count(2)

    page.keyboard.press("+")
    page.click('#drawing [data-id="Mass1"] [data-pin="p"]')
    page.mouse.click(*screen(page, 80, 70))
    page.mouse.click(*screen(page, 2, 70))
    expect(wires).to_have_count(3)
    expect(junction).to_have_attribute("data-domain", "thermal")
    expect(junction).to_have_attribute("cx", "0")
    expect(junction).to_have_attribute("cy", "-70")
    points = wires.last.locator(".hit").get_attribute("points").split()
    assert "80,-70" in points and "0,-70" in points and "0,-160" in points
    page.click('#drawing [data-id="Mass1"] .block-name')
    expect(page.locator("#inspector .target-link")
           ).to_have_text(["Rth1.n", "Rth2.p"])
    page.click('#drawing [data-id="V1"] .block-name')
    expect(page.locator("#inspector .target-link")).to_have_text("R1.p")


def test_branch_leaves_outward_facing_pin_and_can_be_copied(page):
    data = circuit("R1", "R2", "R3", wires=[("R1.n", "R2.p")])
    data["blocks"][-1]["rotation"] = 270
    open_diagram(page, data, [(-240, 130), (240, 130), (100, -60)])
    # R3.n points down. A connection above it should first leave the block.
    drag_to_wire(page, "R3", "n", 0, 130)
    page.mouse.up()
    wire = page.locator("#drawing .wire.selected .hit")
    first, second = wire.get_attribute("points").split()[:2]
    assert first == "100,120"
    x, y = map(float, second.split(","))
    assert x == 100 and y > 120
    page.keyboard.press("Control+a")
    page.keyboard.press("Control+c")
    page.keyboard.press("Control+v")
    expect(page.locator("#drawing .junction")).to_have_count(2)
    page.click("#drawing .block:has-text('R6') .block-name")
    expect(page.locator("#inspector .target-link")
           ).to_have_text(["R4.n", "R5.p"])


def test_moving_diode_onto_junction_row_removes_old_elbow(page, server):
    data = circuit("L1", "SW1", "Did1", wires=[("L1.n", "SW1.p")])
    data["blocks"][1]["rotation"] = 270
    open_diagram(page, data, [(-120, 80), (0, -70), (200, 170)])
    # Approach the corner from the horizontal leg and snap to (0, 80).
    drag_to_wire(page, "Did1", "p", -1, 81)
    page.mouse.up()
    branch = page.locator("#drawing .wire .hit").last
    junction = page.locator("#drawing .junction")
    expect(page.locator("#drawing .wire")).to_have_count(2)
    original = branch.get_attribute("points")

    def check_aligned():
        points = [tuple(map(float, p.split(",")))
                  for p in branch.get_attribute("points").split()]
        assert points[0] == (60, -80)
        assert {y for _, y in points} == {-80}
        assert all(a[0] >= b[0] for a, b in zip(points, points[1:]))
        expect(junction).to_have_attribute("cx", "0")
        expect(junction).to_have_attribute("cy", "-80")

    page.mouse.move(*screen(page, 200, 170))
    page.mouse.down()
    page.mouse.move(*screen(page, 120, 80), steps=5)
    check_aligned()  # Preview while dragging.
    page.mouse.up()
    check_aligned()
    page.keyboard.press("Control+z")
    expect(branch).to_have_attribute("points", original)
    page.keyboard.press("Control+y")
    check_aligned()

    page.keyboard.press("Control+s")
    page.fill("#dirname", "moved-branch")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    saved = json.loads((server[0] / "moved-branch/diagram.json").read_bytes())
    assert saved["connections"][-1]["points"] == [{"x": 0, "y": 80}]
    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="moved-branch").click()
    page.click("#submit")
    expect(page.locator("#drawing .wire")).to_have_count(2)
    check_aligned()
    page.click('#drawing [data-id="Did1"] .block-name')
    expect(page.locator("#inspector .target-link")
           ).to_have_text(["L1.n", "SW1.p"])
    # Moving below the corner shifts the visible split along the vertical run.
    for _ in range(4):
        page.keyboard.press("ArrowDown")
    expect(junction).to_have_attribute("cx", "0")
    expect(junction).to_have_attribute("cy", "-40")


def test_saved_vertical_branch_with_a_retraced_bend_has_no_stub(page):
    data = circuit("L1", "SW1", "Did1", wires=[
                   ("L1.n", "SW1.p"), ("Did1.p", "SW1.p")])
    data["blocks"][1]["rotation"] = 270
    data["blocks"][2]["rotation"] = 90
    # Earlier diagrams could store the old elbow at x=90 even after alignment.
    data["connections"][0]["points"] = [{"x": 0, "y": 80}]
    data["connections"][1]["points"] = [{"x": 90, "y": 80}, {"x": 0, "y": 80}]
    open_diagram(page, data, [(-180, 80), (0, -70), (0, 200)])
    points = page.locator(
        '#drawing [data-id="wire1"] .hit').get_attribute("points")
    assert {float(p.split(",")[0]) for p in points.split()} == {0}
    expect(page.locator("#drawing .junction")).to_have_count(1)
