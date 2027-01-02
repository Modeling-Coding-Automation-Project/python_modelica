"""Connect unused physical terminals in the current diagram as one edit."""

import pytest

from tests.browser.editor.helpers import open_diagram
from tests.browser.helpers import expect
from tests.support.circuits import circuit


def pairs(page):
    # Wire direction and insertion order have no significance for a physical node.
    edges = page.evaluate("""async () => {
        const {model} = await import('/static/build/model.js');
        return model.diagram.connections.map(w => [w.from, w.to].map(t => t.block + '.' + t.pin));
    }""")
    return {frozenset(edge) for edge in edges}


def test_nearest_uses_plain_l_and_leaves_browser_shortcuts_alone(page):
    open_diagram(page, circuit("R1", "R2"), [(-180, 0), (180, 0)])
    button = page.locator("#toolbar [data-action=connect-nearest]")
    expect(button).to_have_attribute("aria-keyshortcuts", "L")
    expect(button).to_have_attribute("title", "近くのポートを接続 (L)")
    page.click("[data-menu=Edit]")
    expect(page.locator(
        "#menu [data-action=connect-nearest] kbd")).to_have_text("L")
    page.keyboard.press("Escape")
    page.focus("#canvas")
    for modifier in ("ctrlKey", "metaKey", "altKey", "shiftKey"):
        assert page.evaluate("""modifier => document.activeElement.dispatchEvent(new KeyboardEvent(
            'keydown', {key: 'l', code: 'KeyL', [modifier]: true, bubbles: true, cancelable: true}
        ))""", modifier)
    assert not pairs(page)
    page.keyboard.press("l")
    expect(page.locator("#drawing .wire")).to_have_count(2)


def test_shortcut_limits_scope_and_toolbar_minimizes_the_total_distance(page):
    # Only the inner terminals are free. R1 is closer to R2 than to R4, but
    # that choice would force R3 to reach all the way up to R4.
    data = circuit("R1", "R2", "R3", "R4", wires=[
                   ("R1.p", "R3.p"), ("R2.n", "R4.n")])
    open_diagram(page, data, [(-200, 0), (200, -80), (-200, -200), (200, 100)])
    wires = page.locator("#drawing .wire")
    original = pairs(page)
    page.click("#drawing [data-id=R1] .block-name")
    page.press("#block-name", "l")
    expect(wires).to_have_count(2)
    page.click("#drawing [data-id=R2] .block-name", modifiers=["Shift"])
    page.keyboard.press("l")
    expect(wires).to_have_count(3)
    assert pairs(page) == original | {frozenset(("R1.n", "R2.p"))}
    page.keyboard.press("Control+z")
    expect(wires).to_have_count(2)

    # With a single block selected the entire level participates.
    page.click("#drawing [data-id=R1] .block-name")
    page.click("#toolbar [data-action=connect-nearest]")
    expect(wires).to_have_count(4)
    expected = original | {
        frozenset(("R1.n", "R4.p")), frozenset(("R3.n", "R2.p"))}
    assert pairs(page) == expected
    page.keyboard.press("Control+z")
    assert pairs(page) == original
    page.keyboard.press("Control+y")
    assert pairs(page) == expected


def test_nearest_skips_commented_blocks_and_keeps_domains_separate(page):
    # The nearest pin in each row belongs to the other domain.
    data = circuit("R1", "R2", "Rth1", "Rth2", "R3",
                   wires=[("R1.p", "R2.n"), ("Rth1.p", "Rth2.n")])
    data["blocks"][-1]["commented"] = True
    open_diagram(page, data, [(-200, 90), (200, -90),
                 (-200, -90), (200, 90), (0, 90)])
    original = pairs(page)
    page.keyboard.press("l")
    expect(page.locator("#drawing .wire")).to_have_count(4)
    assert pairs(page) == original | {frozenset(
        ("R1.n", "R2.p")), frozenset(("Rth1.n", "Rth2.p"))}


def test_nearest_connects_more_than_eight_pairs_without_reusing_ports(page):
    names = [f"R{i}" for i in range(1, 21)]
    left, right = names[::2], names[1::2]
    wired = [(f"{a}.{pin}", f"{b}.{pin}") for column, pin in [(left, "p"), (right, "n")]
             for a, b in zip(column[::2], column[1::2])]
    data = circuit(*names, wires=wired)
    open_diagram(page, data, [(x, 100 * row)
                 for row in range(10) for x in (-180, 180)])
    original = pairs(page)
    page.keyboard.press("l")
    expect(page.locator("#drawing .wire")).to_have_count(20)
    assert pairs(page) == original | {frozenset(
        (f"{a}.n", f"{b}.p")) for a, b in zip(left, right)}


def test_nearest_uses_displayed_leads_and_bottom_row_for_return_wires(page):
    # The top outlet prefers the farther right inlet over a short backwards
    # connection. The bottom outlet is free to return left. Model Y points up.
    data = circuit("R1", "R2", "R3", "R4", wires=[
                   ("R1.p", "R2.n"), ("R3.n", "R4.n")])
    data["blocks"][1]["flipped"] = True
    open_diagram(page, data, [(0, 100), (0, -100), (-120, 30), (580, -30)])
    original = pairs(page)
    page.keyboard.press("l")
    assert pairs(page) == original | {frozenset(
        ("R1.n", "R4.p")), frozenset(("R2.p", "R3.p"))}
    page.keyboard.press("l")
    expect(page.locator("#toast")).to_contain_text("組み合わせがありません")
    page.keyboard.press("Control+z")
    assert pairs(page) == original


def test_nearest_binds_a_subsystem_port_at_the_current_level_and_undo_restores_it(page):
    nested = circuit("R1")
    del nested["settings"]
    nested["blocks"].append(dict(id="port", name="Port1", type="Port", x=220, y=0,
                                 rotation=0, parameters={}))
    data = circuit("C1")
    data["blocks"].append(dict(id="sub", name="Subsystem1", type="Subsystem",
                               rotation=0, parameters={}, diagram=nested))
    open_diagram(page, data, [(-250, 0), (100, 0)])
    page.locator("#drawing .subsystem").dblclick()
    page.keyboard.press("l")
    assert pairs(page) == {frozenset(("R1.n", "port.p"))}
    page.keyboard.press("Escape")
    assert not pairs(page)
    external = page.locator("#drawing [data-pin=port]")
    expect(external).to_have_attribute("data-domain", "electrical")
    page.keyboard.press("Control+z")
    expect(external).to_have_attribute("data-domain", "")


def test_nearest_never_shorts_a_block_or_partially_applies_oversized_requests(page):
    data = circuit("R1", "Rth1")
    open_diagram(page, data, [(0, 0), (250, 0)])
    page.keyboard.press("l")
    assert not pairs(page)
    expect(page.locator("#toolbar [data-action=undo]")).to_be_disabled()

    # Even the small thermal group must be left untouched if the other
    # domain would exceed the work budget.
    names = ["Rth1", "Rth2", *(f"R{i}" for i in range(400))]
    open_diagram(page, circuit(*names),
                 [(i % 20 * 180, i // 20 * 140) for i in range(len(names))])
    page.keyboard.press("l")
    expect(page.locator("#toast")).to_contain_text("未接続ポートの数が多すぎる")
    assert not pairs(page)
    expect(page.locator("#toolbar [data-action=undo]")).to_be_disabled()


def test_nearest_uses_the_top_run_and_bottom_return_of_a_physical_circuit(page):
    data = circuit("V1", "R1", "C1")
    for i in (0, 2):
        data["blocks"][i]["rotation"] = 270
    open_diagram(page, data, [(-200, 0), (0, 120), (200, 0)])
    page.keyboard.press("l")
    assert pairs(page) == {
        frozenset(("V1.p", "R1.p")), frozenset(
            ("R1.n", "C1.p")), frozenset(("C1.n", "V1.n"))
    }


@pytest.mark.parametrize(("offset", "expected"), [(20, "R3.p"), (400, "R2.p")])
def test_nearest_weighs_horizontal_and_vertical_distances_equally(page, offset, expected):
    data = circuit("R1", "R2", "R3", wires=[("R2.n", "R3.n")])
    open_diagram(page, data, [(-250, 0), (240, 0), (0, offset)])
    original = pairs(page)
    page.click("[data-menu=Edit]")
    page.click("#menu [data-action=connect-nearest]")
    assert pairs(page) == original | {frozenset(("R1.n", expected))}


def test_nearest_rejects_conflicting_bindings_across_a_subsystem_without_partial_edits(page):
    ports = [dict(id=name, name=name, type="Port", x=0, y=y, rotation=0, parameters={})
             for name, y in [("A", 100), ("B", -100)]]
    link = {"id": "inner", "from": {"block": "A", "pin": "p"},
            "to": {"block": "B", "pin": "p"}}
    data = circuit("R1", "Rth1")
    data["blocks"].append(dict(id="sub", name="Subsystem1", type="Subsystem", rotation=0,
                               parameters={}, diagram=dict(version=1, blocks=ports, connections=[link])))
    open_diagram(page, data, [(180, 100), (180, -100), (-180, 0)])
    page.keyboard.press("l")
    expect(page.locator("#toast")).to_contain_text("直接接続できません")
    assert not pairs(page)
    expect(page.locator(
        '#drawing .subsystem [data-pin][data-domain=""]')).to_have_count(2)
    expect(page.locator("#toolbar [data-action=undo]")).to_be_disabled()
