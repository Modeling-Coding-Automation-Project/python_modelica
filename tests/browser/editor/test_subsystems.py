"""Subsystem boundaries, physical domains and navigation in the editor."""

import json
from runpy import run_path

import pytest

from src.python_modelica import Editor
from tests.browser.editor.helpers import MODULE, load_rc, switch_language
from tests.browser.helpers import choose_example, expect, file_command


def save_model(page, server, name):
    page.keyboard.press("Control+s")
    page.fill("#dirname", name)
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    return run_path(str(server[0] / name / MODULE))["DiagramToSympyPhysical"]().blocks


def test_empty_subsystem_from_library_can_be_edited_and_reopened(page, server):
    expect(page.locator(
        "#library-tree > [data-category=Blocks]")).to_contain_text("ブロック")
    category = page.locator("#routing-blocks > [data-category=Subsystems]")
    expect(category).to_contain_text("サブシステム")
    tile = page.locator(
        "#" + category.get_attribute("aria-controls") + " > [data-type=Subsystem]")
    expect(tile).to_have_text("サブシステム")
    expect(tile).to_be_enabled()
    expect(page.locator("#library [data-type=Port]")).to_be_disabled()
    switch_language(page, "en")
    expect(category).to_have_text("Subsystems")
    expect(tile).to_have_text("Subsystem")
    switch_language(page, "ja")
    page.fill("#search", "Subsystem")
    tile.click()
    page.fill("#search", "")
    expect(page.locator("#block-name")).to_have_value("Subsystem1")
    expect(page.locator("#subsystem-type")).to_have_value("normal")
    expect(page.locator("#drawing .subsystem-mark")).to_be_visible()
    expect(page.locator("#drawing [data-pin]")).to_have_count(0)
    assert not save_model(page, server, "empty-subsystem")
    path = server[0] / "empty-subsystem/diagram.json"
    block, = json.loads(path.read_bytes())["blocks"]
    assert block["diagram"] == {"version": 1, "blocks": [], "connections": []}

    page.locator("#drawing .subsystem").dblclick()
    expect(page.locator("#level-name")).to_contain_text("Subsystem1")
    expect(page.locator("#drawing .block")).to_have_count(0)
    page.click("#library [data-type=Port]")
    page.click("#library [data-type=Resistor]")
    page.click("#subsystem-up")
    expect(page.locator("#drawing .subsystem [data-pin]")).to_have_count(1)
    page.keyboard.press("Control+s")
    expect(page.locator("#status")).to_contain_text("保存済み")
    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="empty-subsystem").click()
    page.click("#submit")
    page.locator("#drawing .subsystem").dblclick()
    expect(page.locator("#drawing .block-name")).to_have_text(["Port1", "R1"])


def test_group_button_exposes_each_unused_terminal_and_its_domain(page):
    group = page.locator("#inspector [data-action=group]")
    page.click("[data-type=ResistorWithHeatTransfer]")
    expect(group).to_be_hidden()
    page.click("[data-type=ThermalMass]")
    page.keyboard.press("Control+a")
    expect(group).to_contain_text("サブシステム化")
    group.click()
    expect(page.locator("#block-name")).to_have_value("Subsystem1")
    expect(page.locator(
        "#inspector [data-param], #inspector [data-initial]")).to_have_count(0)
    expect(page.locator("#drawing .block")).to_have_count(1)
    expect(page.locator("#drawing .wire")).to_have_count(0)
    electric = page.locator("#drawing [data-pin][data-domain=electrical]")
    thermal = page.locator("#drawing [data-pin][data-domain=thermal]")
    expect(electric).to_have_count(2)
    expect(thermal).to_have_count(2)
    thermal.first.drag_to(electric.first)
    expect(page.locator("#toast")).to_contain_text("直接接続できません")
    expect(page.locator("#drawing .wire")).to_have_count(0)

    page.locator("#drawing .block").dblclick()
    expect(page.locator("#drawing .block")).to_have_count(6)
    expect(page.locator(
        "#drawing .wire[data-domain=electrical]")).to_have_count(2)
    expect(page.locator(
        "#drawing .wire[data-domain=thermal]")).to_have_count(2)
    with page.expect_download() as download:
        file_command(page, "export")
    # Exporting while inside the subsystem must include its parent diagram.
    subsystem, = json.loads(download.value.path().read_bytes())["blocks"]
    assert subsystem["type"] == "Subsystem" and subsystem["parameters"] == {}
    child = subsystem["diagram"]
    blocks = {b["id"]: b for b in child["blocks"]}
    ports = {b["id"]: b["domain"]
             for b in blocks.values() if b["type"] == "Port"}
    assert len(ports) == 4
    connected = {}
    for wire in child["connections"]:
        pin, port = wire["from"], wire["to"]
        if pin["block"] in ports:
            pin, port = port, pin
        assert port["pin"] == "p"
        connected[blocks[pin["block"]]["name"],
                  pin["pin"]] = ports.pop(port["block"])
    assert connected == {
        ("Rheat1", "p"): "electrical", ("Rheat1", "n"): "electrical",
        ("Rheat1", "heatPort"): "thermal", ("Mass1", "p"): "thermal",
    }


def group_rc(page):
    load_rc(page)
    page.click('#drawing [data-id="R1"]')
    page.click('#drawing [data-id="C1"]', modifiers=["Shift"])
    page.keyboard.press("g")


def test_drag_empty_subsystem_and_link_existing_library_json(page, place, server):
    group_rc(page)
    page.select_option("#subsystem-type", "library")
    path = page.locator("#library-name")
    path.fill("./parts/Filter")
    path.press("Enter")
    save_model(page, server, "place-library")
    # Remove the original instance so the editor must load the definition from disk.
    page.focus("#canvas")
    page.keyboard.press("Delete")
    expect(page.locator("#drawing .subsystem")).to_have_count(0)
    page.keyboard.press("Control+s")
    expect(page.locator("#status")).to_contain_text("保存済み")
    place("Subsystem", 420, 280)
    pins = page.locator("#drawing .subsystem [data-pin]")
    expect(page.locator("#drawing .subsystem")).to_have_count(1)
    expect(pins).to_have_count(0)
    page.select_option("#subsystem-type", "library")
    path.fill("./parts/Filter/diagram.json")
    path.press("Enter")
    expect(path).to_have_value("./parts/Filter")
    expect(pins).to_have_count(2)
    expect(page.locator("#drawing .library-mark")).to_be_visible()
    path.fill("./parts/Missing/diagram.json")
    path.press("Enter")
    expect(page.locator("#toast")).to_contain_text(
        "Missing/diagram.json が見つかりません")
    expect(path).to_have_value("./parts/Filter")
    expect(pins).to_have_count(2)
    page.keyboard.press("Control+s")
    expect(page.locator("#status")).to_contain_text("保存済み")
    root = server[0] / "place-library"
    assert not (root / "parts/Missing").exists()
    saved = json.loads((root / "diagram.json").read_bytes())
    reference, = [b for b in saved["blocks"] if b["type"] == "Subsystem"]
    assert reference["library"] == "./parts/Filter" and "diagram" not in reference
    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="place-library").click()
    page.click("#submit")
    expect(pins).to_have_count(2)
    page.locator("#drawing .subsystem").dblclick()
    expect(page.locator("#drawing .wire")).to_have_count(3)
    expect(page.locator("#drawing .block-name")
           ).to_have_text(["R1", "C1", "Port1", "Port2"])


def test_subsystem_library_saves_separately_reopens_and_detaches(page, server):
    group_rc(page)
    kind = page.locator("#subsystem-type")
    library = page.locator("#library-name")
    expect(kind.locator("option")).to_have_text(["ノーマル", "ライブラリ"])
    expect(kind).to_have_value("normal")
    expect(library).to_be_hidden()
    expect(page.locator("#drawing .subsystem .subsystem-mark")).to_be_visible()
    page.fill("#block-name", "Sub_T")
    page.press("#block-name", "Enter")
    kind.select_option("library")
    expect(library).to_have_value("Sub_T")
    expect(library).to_have_attribute("type", "text")
    expect(page.locator("#drawing .subsystem .library-mark")).to_be_visible()
    expect(page.locator("#inspector .component .library-mark")).to_be_visible()
    switch_language(page, "en")
    expect(kind.locator("option")).to_have_text(["Normal", "Library"])
    expect(page.get_by_label("Library name")).to_have_value("Sub_T")
    switch_language(page, "ja")

    parts = save_model(page, server, "library-rc")
    assert parts["V1"].p.node == parts["Sub_T.R1"].p.node
    assert parts["V1"].n.node == parts["Sub_T.C1"].n.node
    root = server[0] / "library-rc"
    diagram = json.loads((root / "diagram.json").read_bytes())
    reference = next(b for b in diagram["blocks"] if b["name"] == "Sub_T")
    assert reference["library"] == "Sub_T" and "diagram" not in reference
    child = json.loads((root / "Sub_T/diagram.json").read_bytes())
    assert set(child) == {"version", "blocks", "connections"}
    assert len(child["blocks"]) == 4 and len(child["connections"]) == 3

    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="library-rc").click()
    page.click("#submit")
    page.locator("#drawing .block-name", has_text="Sub_T").click()
    expect(kind).to_have_value("library")
    expect(library).to_have_value("Sub_T")
    expect(library).to_have_attribute("title", "Sub_T/diagram.json")
    page.click("#inspector [data-action=enter-subsystem]")
    expect(page.locator("#drawing .wire")).to_have_count(3)
    page.click("#subsystem-up")
    kind.select_option("normal")
    expect(library).to_be_hidden()
    expect(page.locator("#drawing .subsystem .subsystem-mark")).to_be_visible()
    page.keyboard.press("Control+s")
    expect(page.locator("#status")).to_contain_text("保存済み")
    diagram = json.loads((root / "diagram.json").read_bytes())
    inline = next(b for b in diagram["blocks"] if b["name"] == "Sub_T")
    assert "library" not in inline and len(inline["diagram"]["blocks"]) == 4
    # A detached file is still selectable even after the instance changes name.
    page.fill("#block-name", "Other")
    page.press("#block-name", "Enter")
    kind.select_option("library")
    expect(library).to_have_value("Other")
    library.fill("Sub_T")
    library.press("Enter")
    expect(library).to_have_value("Sub_T")
    expect(library).to_have_attribute("title", "Sub_T/diagram.json")
    page.keyboard.press("Control+s")
    expect(page.locator("#status")).to_contain_text("保存済み")
    diagram = json.loads((root / "diagram.json").read_bytes())
    assert next(b for b in diagram["blocks"] if b["name"] == "Other")[
        "library"] == "Sub_T"


def test_shared_library_preserves_wiring_and_propagates_edits(page, server):
    group_rc(page)
    page.keyboard.press("Control+a")
    page.keyboard.press("Control+c")
    page.keyboard.press("Control+v")
    editor = Editor(server[1])
    for name in ("Subsystem1", "Subsystem2"):
        editor.select(name)
        expect(page.locator("#block-name")).to_have_value(name)
        page.select_option("#subsystem-type", "library")
        expect(page.locator("#library-name")).to_have_value(name)
    page.fill("#library-name", "./Subsystem1")
    page.press("#library-name", "Enter")
    editor.select("Subsystem2.R1")
    expect(page.locator("#level-name")).to_contain_text("Subsystem2")
    page.fill("[data-param=R]", "220")
    page.press("[data-param=R]", "Enter")
    editor.select("Subsystem1.R1")
    expect(page.locator("#level-name")).to_contain_text("Subsystem1")
    expect(page.locator("[data-param=R]")).to_have_value("220")
    parts = save_model(page, server, "shared-rc")
    for i in (1, 2):
        assert parts[f"V{i}"].p.node == parts[f"Subsystem{i}.R1"].p.node
        assert parts[f"V{i}"].n.node == parts[f"Subsystem{i}.C1"].n.node
    assert parts["V1"].p.node != parts["V2"].p.node
    root = server[0] / "shared-rc"
    assert (root / "Subsystem1/diagram.json").is_file() and not (root /
                                                                 "Subsystem2").exists()


def test_replacing_a_project_with_an_example_preserves_all_library_wires(page):
    choose_example(page, "multicopter")
    wires = page.locator("#drawing .wire")
    original = wires.evaluate_all(
        "links => links.map(link => link.dataset.id)")
    # Saving extra blocks changes the IDs allocated to repeated library
    # instances when the project is opened again.
    for _ in range(4):
        page.click("[data-type=Resistor]")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "edited-aircraft")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="edited-aircraft").click()
    page.click("#submit")
    resistor = page.locator("#drawing .block-name", has_text="R1")
    expect(resistor).to_have_count(1)
    choose_example(page, "multicopter")
    page.click("#replace-diagram")
    expect(resistor).to_have_count(0)
    assert wires.evaluate_all(
        "links => links.map(link => link.dataset.id)") == original
    page.keyboard.press("Control+z")
    expect(resistor).to_have_count(1)
    page.keyboard.press("Control+y")
    expect(resistor).to_have_count(0)
    expect(wires).to_have_count(len(original))


def test_edit_relative_library_path_independently_of_name(page, server):
    group_rc(page)
    page.select_option("#subsystem-type", "library")
    field = page.locator("#library-name")
    field.fill("./部品 1/PWM_Low")
    field.press("Enter")
    expect(page.locator("#block-name")).to_have_value("Subsystem1")
    page.fill("#block-name", "PWM5")
    page.press("#block-name", "Enter")
    expect(field).to_have_value("./部品 1/PWM_Low")
    save_model(page, server, "relative-pwm")
    root = server[0] / "relative-pwm"
    assert (root / "部品 1/PWM_Low/diagram.json").is_file()
    assert not (root / "PWM5").exists()
    for path in ("", "./NUL.txt", "./PWM*/bad", "../other", "./nested/invalid.", "C:/outside"):
        field.fill(path)
        field.press("Enter")
        expect(page.locator("#library-name:invalid")).to_have_count(1)
        expect(page.locator("#toast")).to_contain_text("相対パス")
    field.fill("./PWM_High")
    field.press("Control+s")
    expect(field).to_have_attribute("title", "./PWM_High/diagram.json")
    expect(page.locator("#status")).to_contain_text("保存済み")
    assert (root / "PWM_High/diagram.json").is_file()
    saved = json.loads((root / "diagram.json").read_bytes())
    block = next(b for b in saved["blocks"] if b["name"] == "PWM5")
    assert block["library"] == "./PWM_High" and "diagram" not in block
    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="relative-pwm").click()
    page.click("#submit")
    page.locator("#drawing .block-name", has_text="PWM5").click()
    expect(field).to_have_value("./PWM_High")
    page.click("#inspector [data-action=enter-subsystem]")
    expect(page.locator("#drawing .wire")).to_have_count(3)


def test_cut_from_subsystem_reserves_names_before_resolving_collisions(page):
    page.click("[data-type=Resistor]")
    page.click("[data-type=Subsystem]")
    page.click("#inspector [data-action=enter-subsystem]")
    page.click("[data-type=Resistor]")
    page.click("[data-type=Resistor]")
    page.keyboard.press("Control+a")
    page.keyboard.press("Control+x")
    expect(page.locator("#drawing .block")).to_have_count(0)
    page.keyboard.press("Escape")
    page.keyboard.press("Control+v")
    # R1 conflicts in the parent. Keep R2 for the second cut resistor.
    expect(page.locator("#drawing .block-name")
           ).to_have_text(["R1", "Subsystem1", "R3", "R2"])
    page.keyboard.press("Control+z")
    expect(page.locator("#drawing .block-name")
           ).to_have_text(["R1", "Subsystem1"])
    page.keyboard.press("Control+z")
    page.locator("#drawing .subsystem").dblclick()
    expect(page.locator("#drawing .block-name")).to_have_text(["R1", "R2"])


def test_paste_uses_updated_library_and_rejects_recursive_reference(page, server):
    group_rc(page)
    page.select_option("#subsystem-type", "library")
    page.focus("#canvas")
    page.keyboard.press("Control+c")
    page.click("#inspector [data-action=enter-subsystem]")
    page.keyboard.press("Control+v")
    expect(page.locator("#toast")).to_contain_text("循環参照")
    expect(page.locator("#drawing .subsystem")).to_have_count(0)
    editor = Editor(server[1])
    editor.select("Subsystem1.R1")
    page.fill("[data-param=R]", "330")
    page.press("[data-param=R]", "Enter")
    page.click("#subsystem-up")
    page.keyboard.press("Control+v")
    expect(page.locator("#block-name")).to_have_value("Subsystem2")
    expect(page.locator("#library-name")).to_have_value("Subsystem1")
    editor.select("Subsystem2.R1")
    expect(page.locator("[data-param=R]")).to_have_value("330")


def test_editor_select_needs_the_full_path_even_for_a_unique_child(page, server):
    group_rc(page)
    editor = Editor(server[1])
    assert editor.select("R1") >= 1
    # Wait for the next command on the same event stream before checking the level.
    editor.set_tool("hand")
    expect(page.locator("#workspace")).to_have_attribute("data-tool", "hand")
    expect(page.locator("#subsystem-up")).to_be_hidden()
    assert editor.select("Subsystem1.R1") >= 1
    expect(page.locator("#level-name")).to_contain_text("Subsystem1")
    expect(page.locator("#block-name")).to_have_value("R1")


def test_block_names_repeat_across_scopes_but_not_within_a_subsystem(page, server):
    group_rc(page)
    page.keyboard.press("Control+d")
    name = page.locator("#block-name")
    expect(name).to_have_value("Subsystem2")
    page.click("[data-type=Resistor]")
    expect(name).to_have_value("R1")

    page.keyboard.press("f")
    query = page.locator("#block-query")
    rows = page.locator("#block-results [data-block-id]")
    query.fill("R1")
    expect(rows).to_have_count(3)
    expect(rows.locator("small")).to_have_text(
        ["Subsystem1.R1", "Subsystem2.R1"])
    query.fill("subsystem2.r1")
    rows.click()
    page.keyboard.press("Escape")  # Close search.
    expect(page.locator("#level-name")).to_contain_text("Subsystem2")
    name.fill("C1")
    name.press("Enter")
    expect(name).to_have_attribute("data-error", "editor.invalid.duplicate")
    name.fill("V1")  # This name belongs to a block at the root.
    name.press("Enter")
    expect(page.locator("#drawing .block:has(.body.selected) .block-name")
           ).to_have_text("V1")

    editor = Editor(server[1])
    assert editor.select("Subsystem1.R1") >= 1
    expect(page.locator("#level-name")).to_contain_text("Subsystem1")
    expect(name).to_have_value("R1")
    assert editor.select("V1") >= 1
    expect(page.locator("#subsystem-up")).to_be_hidden()
    expect(name).to_have_value("V1")


def test_escape_goes_up_one_subsystem_per_press(page):
    group_rc(page)
    enter = page.locator("#inspector [data-action=enter-subsystem]")
    selected = page.locator("#drawing .subsystem:has(.body.selected)")
    outer = selected.get_attribute("data-id")
    enter.click()
    page.keyboard.press("Control+a")
    page.keyboard.press("g")
    inner = selected.get_attribute("data-id")
    enter.click()
    page.click('#drawing [data-id="R1"]')

    # Key repeat must not skip a level. Each return selects the subsystem just left.
    page.keyboard.down("Escape")
    page.keyboard.down("Escape")
    page.keyboard.up("Escape")
    expect(page.locator("#subsystem-up")).to_be_visible()
    expect(selected).to_have_attribute("data-id", inner)
    page.keyboard.press("Escape")
    expect(page.locator("#subsystem-up")).to_be_hidden()
    expect(selected).to_have_attribute("data-id", outer)
    page.keyboard.press("Escape")
    expect(page.locator("#drawing .body.selected")).to_have_count(0)


def test_escape_cancels_edits_before_leaving_subsystem(page):
    group_rc(page)
    page.click("#inspector [data-action=enter-subsystem]")
    page.click('#drawing [data-id="R1"]')
    name = page.locator("#block-name")
    name.fill("Draft")
    name.press("Escape")
    expect(name).to_have_value("R1")
    page.keyboard.press("f")
    page.press("#block-query", "Escape")
    expect(page.locator("#block-search")).to_be_hidden()
    page.click('#drawing [data-id="R1"] [data-pin=p]')
    expect(page.locator("#drawing .draft")).to_have_count(1)
    page.keyboard.press("Escape")
    expect(page.locator("#drawing .draft")).to_have_count(0)
    expect(page.locator("#subsystem-up")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("#subsystem-up")).to_be_hidden()


def test_group_undo_find_edit_and_reopen_across_levels(page, server):
    group_rc(page)
    blocks = page.locator("#drawing .block")
    wires = page.locator("#drawing .wire")
    expect(blocks).to_have_count(3)
    expect(wires).to_have_count(3)
    expect(page.locator("#drawing .body.selected")).to_have_count(1)
    page.keyboard.press("Control+z")
    expect(blocks).to_have_count(4)
    expect(wires).to_have_count(4)
    page.keyboard.press("Control+y")
    expect(blocks).to_have_count(3)
    page.locator("#drawing .block-name", has_text="Subsystem1").click()
    page.fill("#block-name", "Filter")
    page.press("#block-name", "Enter")

    page.keyboard.press("f")
    query = page.locator("#block-query")
    rows = page.locator("#block-results [data-block-id]")
    query.fill("filter")
    expect(rows).to_contain_text("Filter")
    query.fill("100")
    expect(rows).to_have_attribute("data-block-id", "R1")
    rows.click()
    expect(page.locator("#subsystem-up")).to_be_visible()
    expect(page.locator("#block-name")).to_have_value("R1")
    page.fill("[data-param=R]", "220")

    # Both crossing wires and the internal R1-C1 connection survive grouping.
    parts = save_model(page, server, "rc-subsystem")
    assert set(parts) == {"V1", "Filter.R1", "Filter.C1", "GND1"}
    assert parts["V1"].p.node == parts["Filter.R1"].p.node
    assert parts["Filter.R1"].n.node == parts["Filter.C1"].p.node
    assert parts["Filter.C1"].n.node == parts["V1"].n.node == parts["GND1"].p.node
    assert len({parts["Filter.R1"].p.node,
               parts["Filter.C1"].p.node, parts["GND1"].p.node}) == 3

    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="rc-subsystem").click()
    page.click("#submit")
    expect(blocks).to_have_count(3)
    page.locator("#drawing .block-name", has_text="Filter").click()
    page.click("#inspector [data-action=enter-subsystem]")
    expect(blocks).to_have_count(4)
    expect(wires).to_have_count(3)
    page.click('#drawing [data-id="R1"]')
    expect(page.locator("[data-param=R]")).to_have_value("220")
    page.click("#subsystem-up")
    expect(blocks).to_have_count(3)


def test_port_library_placement_and_domain_inference(page):
    load_rc(page)
    port = page.locator("#library [data-type=Port]")
    expect(port).to_have_text("ポート")
    assert "Modelica.Blocks.Routing.Port" in port.get_attribute("title")
    expect(port).to_be_disabled()
    switch_language(page, "en")
    expect(port).to_have_text("Port")
    page.keyboard.press("Control+a")
    page.keyboard.press("g")
    # A closed circuit needs no automatic ports.
    expect(page.locator("#drawing [data-pin]")).to_have_count(0)
    page.click("#inspector [data-action=enter-subsystem]")
    expect(port).to_be_enabled()
    port.click()
    manual = page.locator("#drawing .block:has(.body.selected)")
    pin = manual.get_attribute("data-id")
    manual.locator(
        "[data-pin=p]").drag_to(page.locator('#drawing [data-id="R1"] [data-pin=p]'))
    expect(page.locator("#drawing .wire")).to_have_count(5)
    page.locator(f'#drawing [data-id="{pin}"] .block-name').click()
    expect(page.locator("select[data-port-domain]")
           ).to_have_value("electrical")
    page.keyboard.press("Control+c")
    page.click("#subsystem-up")
    expect(port).to_be_disabled()
    expect(page.locator(
        f'#drawing [data-pin="{pin}"]')).to_have_attribute("data-domain", "electrical")
    page.keyboard.press("Control+v")
    expect(page.locator("#drawing .block")).to_have_count(1)


def test_crossing_fanout_uses_one_thermal_port(page):
    choose_example(page, "heatsink")
    page.click('#drawing [data-id="r"]')
    page.click('#drawing [data-id="contact"]', modifiers=["Shift"])
    page.keyboard.press("g")
    # Rheat1.heatPort and Rth1.p are internal. Both wires from Rth1.n
    # must share a single external pin on the new subsystem.
    group = page.locator("#drawing .block:has(.body.selected)")
    expect(group.locator(
        "[data-pin][data-domain=electrical]")).to_have_count(2)
    expect(group.locator("[data-pin][data-domain=thermal]")).to_have_count(1)
    links = page.locator(
        "#inspector .connection[data-domain=thermal] .target-link")
    expect(links).to_have_count(2)
    assert set(links.all_text_contents()) == {"Mass1.p", "Rth2.p"}


def test_deleting_connected_port_and_undo_update_both_levels(page):
    group_rc(page)
    port_id = page.locator(
        "#drawing .subsystem [data-pin]").first.get_attribute("data-pin")
    wires = page.locator("#drawing .wire")
    page.click("#inspector [data-action=enter-subsystem]")
    page.click(f'#drawing [data-id="{port_id}"] .block-name')
    expect(page.locator("[data-port-domain]")).to_be_disabled()
    page.keyboard.press("Delete")
    expect(wires).to_have_count(2)
    page.click("#subsystem-up")
    parent_pin = page.locator(f'#drawing [data-pin="{port_id}"]')
    expect(parent_pin).to_have_count(0)
    expect(wires).to_have_count(2)
    page.keyboard.press("Control+z")
    expect(parent_pin).to_have_count(1)
    expect(wires).to_have_count(3)


def check_port1(page, side):
    # V1.p → R1.p now terminates at the parent pin for Port1.
    wire = page.locator('#drawing [data-id="wire0"] .hit')
    target = page.locator(
        "#drawing .subsystem [data-pin]", has_text=".Port1").bounding_box()
    box = page.locator("#drawing .subsystem-box").bounding_box()
    (ax, ay), (x, y) = wire.evaluate("""line => Array.from(line.points).slice(-2).map(point => {
        const p = point.matrixTransform(line.getScreenCTM());
        return [p.x, p.y];
    })""")
    assert (x, y) == pytest.approx(
        (target["x"] + target["width"] / 2, target["y"] + target["height"] / 2))
    # Check both the pin placement and the direction of its incoming segment.
    sides = {
        "top": ax == x and ay < y < box["y"],
        "bottom": ax == x and ay > y > box["y"] + box["height"],
        "left": ay == y and ax < x < box["x"],
        "right": ay == y and ax > x > box["x"] + box["width"],
    }
    assert sides[side], (side, sides)


def test_inner_port_rotation_moves_connected_parent_pin_to_each_side(page):
    group_rc(page)
    pin = page.locator("#drawing .subsystem [data-pin]", has_text=".Port1")
    port_id = pin.get_attribute("data-pin")
    for side in ("top", "right", "bottom", "left"):
        page.click("#inspector [data-action=enter-subsystem]")
        page.click(f'#drawing [data-id="{port_id}"] .block-name')
        page.keyboard.press("r")
        page.click("#subsystem-up")
        expect(pin).to_have_attribute("data-pin", port_id)
        check_port1(page, side)


def test_flip_subsystem_and_inner_port_preserves_parent_connection(page):
    group_rc(page)
    pin = page.locator("#drawing .subsystem [data-pin]", has_text=".Port1")
    port_id = pin.get_attribute("data-pin")
    check_port1(page, "left")
    page.keyboard.press("t")
    check_port1(page, "right")
    page.click("#inspector [data-action=enter-subsystem]")
    page.click(f'#drawing [data-id="{port_id}"] .block-name')
    page.keyboard.press("t")
    page.keyboard.press("Escape")
    expect(pin).to_have_attribute("data-pin", port_id)
    check_port1(page, "left")
    page.keyboard.press("Control+z")
    check_port1(page, "right")
    page.keyboard.press("r")
    check_port1(page, "bottom")


def drag_corner(page, corner, dx, dy):
    handle = page.locator(f'#drawing [data-resize="{corner}"]').bounding_box()
    x, y = handle["x"] + handle["width"] / \
        2, handle["y"] + handle["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + dx, y + dy, steps=4)


def test_resize_subsystem_from_every_corner_and_reopen(page, server):
    group_rc(page)
    page.keyboard.press("1")
    box = page.locator("#drawing .subsystem-box")
    expect(page.locator("#drawing [data-resize]")).to_have_count(4)

    for corner in ("nw", "ne", "sw", "se"):
        if corner == "se":
            # Resize and save with the parent rotated.
            page.keyboard.press("r")
        before = box.bounding_box()
        dx, dy = (-40 if "w" in corner else 40), (-20 if "n" in corner else 20)
        drag_corner(page, corner, dx, dy)
        # Only the two dragged edges change, even during the preview.
        after = box.bounding_box()
        assert after == pytest.approx({
            "x": before["x"] + min(dx, 0), "y": before["y"] + min(dy, 0),
            "width": before["width"] + abs(dx), "height": before["height"] + abs(dy),
        })
        check_port1(page, "top" if corner == "se" else "left")
        page.mouse.up()
        assert box.bounding_box() == after

    drag_corner(page, "se", -40, -20)
    assert box.bounding_box() == before
    page.keyboard.press("Escape")
    page.mouse.up()
    assert box.bounding_box() == after
    page.keyboard.press("Control+z")
    assert box.bounding_box() == before
    page.keyboard.press("Control+y")
    assert box.bounding_box() == after

    size = {key: box.get_attribute(key) for key in ("width", "height")}
    position = page.locator("#drawing .subsystem").get_attribute("transform")
    parts = save_model(page, server, "resized-filter")
    assert parts["V1"].p.node == parts["Subsystem1.R1"].p.node
    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="resized-filter").click()
    page.click("#submit")
    for key, value in size.items():
        expect(box).to_have_attribute(key, value)
    expect(page.locator("#drawing .subsystem")
           ).to_have_attribute("transform", position)
    check_port1(page, "top")


def test_resizing_over_a_wire_bend_keeps_it_outside_the_box(page):
    choose_example(page, "boost")
    page.click('#drawing [data-id="c"]')
    page.click('#drawing [data-id="r"]', modifiers=["Shift"])
    page.keyboard.press("g")
    page.keyboard.press("1")
    wire = page.locator('#drawing [data-id="w7"] .hit')
    original = wire.get_attribute("points")

    # The old bend between the MOSFET and the load now lies inside the box.
    drag_corner(page, "sw", -120, 160)
    page.mouse.up()
    box = page.locator("#drawing .subsystem-box").bounding_box()
    line = wire.bounding_box()
    assert line["x"] + line["width"] < box["x"]

    # Manual bends should come back when the original size is restored.
    drag_corner(page, "sw", 120, -160)
    page.mouse.up()
    expect(wire).to_have_attribute("points", original)


def test_nested_group_and_paste_preserve_separate_boundary_connections(page, server):
    load_rc(page)
    # V1.n connects both to GND1 inside the group and to C1 outside it.
    page.click('#drawing [data-id="V1"]')
    page.click('#drawing [data-id="GND1"]', modifiers=["Shift"])
    page.keyboard.press("g")
    page.click("#inspector [data-action=enter-subsystem]")
    # Group again, this time including the existing boundary Ports.
    page.keyboard.press("Control+a")
    page.keyboard.press("g")
    page.click("#subsystem-up")
    expect(page.locator("#drawing .wire")).to_have_count(3)

    def block_ids(selected=False):
        selector = "#drawing .block:has(.body.selected)" if selected else "#drawing .block"
        return set(page.locator(selector).evaluate_all("blocks => blocks.map(block => block.dataset.id)"))

    original = block_ids()
    page.keyboard.press("Control+a")
    page.keyboard.press("Control+c")
    assert block_ids(selected=True) == original
    page.keyboard.press("Control+v")
    pasted = block_ids(selected=True)
    assert len(pasted) == len(original) == 3 and pasted.isdisjoint(original)
    expect(page.locator("#status")).to_contain_text("未保存の変更")
    parts = save_model(page, server, "nested-copy")

    # Every port in this example connects across its own boundary, even in
    # the copied inner subsystem. No original pin ID can be reused.
    saved = json.loads((server[0] / "nested-copy/diagram.json").read_bytes())
    seen = set()

    def check_ports(diagram):
        for block in diagram["blocks"]:
            if block["type"] != "Subsystem":
                continue
            child = block["diagram"]
            ports = {b["id"] for b in child["blocks"] if b["type"] == "Port"}
            references = {pin["pin"] for w in diagram["connections"] for pin in (w["from"], w["to"])
                          if pin["block"] == block["id"]}
            assert ports == references and len(ports) == 2
            assert seen.isdisjoint(ports)
            seen.update(ports)
            check_ports(child)

    check_ports(saved)
    assert len(seen) == 8
    for i in (1, 2):
        path = f"Subsystem{i}.Subsystem1"
        source = parts[f"{path}.V1"]
        assert source.p.node == parts[f"R{i}"].p.node
        assert source.n.node == parts[f"C{i}"].n.node == parts[f"{path}.GND1"].p.node
    assert parts["Subsystem1.Subsystem1.V1"].p.node != parts["Subsystem2.Subsystem1.V1"].p.node
    page.keyboard.press("Control+z")
    assert block_ids() == original
    expect(page.locator("#status")).to_contain_text("未保存の変更")
    page.keyboard.press("Control+y")
    assert block_ids() == original | pasted
    expect(page.locator("#status")).to_contain_text("保存済み")


def test_unassigned_port_chain_inherits_domain_from_parent_and_blocks_mismatch(page):
    choose_example(page, "heatsink")
    page.click('#drawing [data-id="r"]')
    page.click('#drawing [data-id="contact"]', modifiers=["Shift"])
    page.keyboard.press("g")
    page.click("#inspector [data-action=enter-subsystem]")
    page.click("#library [data-type=Port]")
    port_id = page.locator(
        "#drawing .port:has(.body.selected)").get_attribute("data-id")
    page.keyboard.press("Control+a")
    page.keyboard.press("g")
    page.click("#subsystem-up")

    pin = page.locator(f'#drawing .subsystem [data-pin="{port_id}"]')
    expect(pin).to_have_attribute("data-domain", "")
    pin.drag_to(page.locator('#drawing [data-id="sink"] [data-pin=p]'))
    expect(pin).to_have_attribute("data-domain", "thermal")
    wires = page.locator("#drawing .wire")
    count = wires.count()
    pin.drag_to(page.locator('#drawing [data-id="v"] [data-pin=p]'))
    expect(page.locator("#toast")).to_contain_text("直接接続できません")
    expect(wires).to_have_count(count)

    page.locator("#drawing .subsystem").dblclick()
    expect(page.locator(
        '#drawing .subsystem [data-pin][data-domain="thermal"]')).to_have_count(2)
    expect(page.locator(
        f'#drawing .port[data-id="{port_id}"]')).to_have_attribute("data-domain", "thermal")
    page.keyboard.press("Control+z")
    expect(page.locator(
        '#drawing .subsystem [data-pin][data-domain=""]')).to_have_count(1)
    expect(page.locator(
        f'#drawing .port[data-id="{port_id}"]')).to_have_attribute("data-domain", "")
