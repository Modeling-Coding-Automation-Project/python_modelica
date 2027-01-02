"""Drive shaft labels and rotational connections of the gear library."""

import json

from tests.browser.helpers import expect
from tests.support.gear_catalog import GEARS, LINEAR_DRIVES


def test_gear_symbols_and_shaft_labels(page, place):
    page.set_viewport_size({"width": 1600, "height": 880})
    paths = set()
    page.fill("#search", "動力伝達")
    for i, (kind, caption) in enumerate([
        ("SimpleGear", "ratio = 2"),
        ("SimpleGearWithVariableEfficiency", "ratio = 2"),
        ("WormGear", "ratio = 25"),
        ("HarmonicDrive", "N = 100 / 102"),
        ("PlanetaryGear", "R/S = 2"),
        ("CompoundPlanetaryGear", "R/P₂ = 2 · P₁/S = 1"),
        ("DoublePinionPlanetaryGear", "R/S = 2 · Po/Pi = 1"),
        ("RavigneauxGear", "R/SL = 2 · R/SS = 3"),
        ("CycloidalDrive", "N = 20 / 24"),
        ("Differential", "ratio = 4"),
        ("LimitedSlipDifferential", "ratio = 4"),
    ]):
        block = place(kind, 110 + (i % 4) * 200, 110 + (i // 4) * 160)
        path = block.locator(".symbol").get_attribute("d")
        assert path and path not in paths
        paths.add(path)
        expect(block.locator(".block-value")).to_have_text(caption)
        shafts = block.locator("[data-pin][data-domain=rotational]")
        pins = GEARS[kind][1].split()
        expect(shafts.locator(".pin-label")).to_have_text(pins)
        assert len(set(shafts.evaluate_all(
            "els => els.map(el => el.getAttribute('transform'))"))) == len(pins)


def test_ravigneaux_connects_both_suns_ring_and_carrier(page, place, server):
    gear = place("RavigneauxGear", 340, 240)
    for pin, x, y, side in [("SL", 110, 150, "n"), ("SS", 110, 330, "n"),
                            ("C", 565, 150, "p"), ("R", 565, 330, "p")]:
        inertia = place("Inertia", x, y)
        gear.locator(
            f"[data-pin={pin}]").drag_to(inertia.locator(f"[data-pin={side}]"))
    expect(page.locator(
        "#drawing .wire[data-domain=rotational]")).to_have_count(4)
    page.keyboard.press("Control+s")
    page.fill("#dirname", "four-shafts")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    data = json.loads((server[0] / "four-shafts/diagram.json").read_bytes())
    assert {w["from"]["pin"]
            for w in data["connections"]} == {"SL", "SS", "C", "R"}


def test_rotational_and_translational_gear_ports(page, place):
    page.set_viewport_size({"width": 1600, "height": 880})
    for i, (kind, (_, pins)) in enumerate(LINEAR_DRIVES.items()):
        *shaft, slider = pins.split()
        block = place(kind, 120 + (i % 3) * 250, 170 + (i // 3) * 220)
        expect(block.locator(
            "[data-pin][data-domain=rotational] .pin-label")).to_have_text(shaft)
        expect(block.locator(
            "[data-pin][data-domain=translational] .pin-label")).to_have_text(slider)
