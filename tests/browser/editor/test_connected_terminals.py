"""The inspector lists the other terminals sharing each physical node."""

import json

from tests.browser.helpers import choose_example, expect
from tests.support.circuits import circuit


def test_boost_diode_lists_both_nodes_and_jumps_to_indirect_neighbor(page):
    choose_example(page, "boost")
    page.click('#canvas [data-id="d"]')
    positive = page.locator(
        "#inspector .connection:has(.pin-mark.p) .target-link")
    negative = page.locator(
        "#inspector .connection:has(.pin-mark.n) .target-link")
    expect(positive).to_have_text(["Q1.D", "L1.n"])
    expect(negative).to_have_text(["C1.p", "R1.p"])

    negative.filter(has_text="R1.p").click()
    expect(page.locator("#block-name")).to_have_value("R1")
    expect(positive).to_have_text(["C1.p", "D1.n"])
    expect(negative).to_have_text(
        ["C1.n", "Q1.S", "V1.n", "GND1.p", "Pulse1.n"])


def test_thermal_node_does_not_cross_a_resistance(page):
    choose_example(page, "heatsink")
    page.click('#canvas [data-id="sink"]')
    links = page.locator(
        "#inspector .connection[data-domain=thermal] .target-link")
    expect(links).to_have_text(["Rth1.n", "Rth2.p"])


def test_cycle_lists_each_other_terminal_once(page):
    data = circuit("R1", "R2", "R3", wires=[
        ("R1.p", "R2.p"), ("R2.p", "R3.p"), ("R3.p", "R1.p"),
    ])
    for block, x in zip(data["blocks"], [-200, 0, 200]):
        block["x"] = x
    page.set_input_files("#import-input", {
        "name": "cycle.json", "mimeType": "application/json", "buffer": json.dumps(data).encode(),
    })
    page.click('#canvas [data-id="R1"] .block-name')
    expect(page.locator("#inspector .target-link")
           ).to_have_text(["R2.p", "R3.p"])
    expect(page.locator("#inspector .connection:has(.pin-mark.n) .muted")
           ).to_be_visible()
