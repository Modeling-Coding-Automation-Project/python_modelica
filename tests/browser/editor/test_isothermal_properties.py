"""Shared isothermal liquid, property preview and independent wall compliance."""

import json

from tests.browser.editor.helpers import switch_language
from tests.browser.helpers import expect, file_command


def setting(page, name):
    return page.locator(f"[data-setting=isothermal_liquid_{name}]")


def enter(field, number):
    field.fill(str(number))
    field.press("Enter")


def test_isothermal_presets_pressure_preview_and_custom_properties(page):
    headings = page.locator("#inspector section h3").all_text_contents()
    assert headings[headings.index("熱液体") - 1] == "等温液体"
    fluid = page.get_by_label("使用する液体")
    preview = page.locator("#isothermal-properties")
    source = page.locator(
        ".liquid-preview:has(#isothermal-properties) .initial-note")
    expect(fluid).to_have_value("Water")
    expect(source).to_have_count(0)
    expect(fluid.locator('option[value=""]')).to_have_count(0)
    expect(setting(page, "air_fraction")).to_have_value("0.005")
    density = preview.locator("[data-property=density]")
    bulk = preview.locator("[data-property=bulk_modulus]")
    expect(preview.locator(
        "[data-property=reference_density]")).to_contain_text("998.21")
    expect(density).to_contain_text("993.23")
    expect(setting(page, "temperature")).to_have_count(0)
    enter(setting(page, "air_fraction"), 0)
    expect(density).to_contain_text("998.21")
    expect(bulk).to_contain_text("2.1791e+9")
    setting(page, "bulk_model").select_option("linear")
    expect(setting(page, "bulk_gain")).to_have_value("6")
    enter(page.locator("#isothermal-pressure"), 1101325)
    expect(bulk).to_contain_text("2.1851e+9")
    fluid.select_option("HydraulicOil")
    expect(source).to_have_count(0)
    expect(preview).to_contain_text("253.15 – 373.15 K")
    enter(setting(page, "temperature"), 313.15)
    expect(preview.locator("dd")).to_have_count(6)
    fluid.select_option("Custom")
    enter(setting(page, "density"), 850)
    enter(setting(page, "bulk_modulus"), 1.4e9)
    enter(setting(page, "kinematic_viscosity"), 0.00004)
    expect(preview.locator(
        "[data-property=reference_density]")).to_contain_text("850")
    expect(preview.locator(
        "[data-property=reference_bulk_modulus]")).to_contain_text("1.4000e+9")
    expect(preview.locator(
        "[data-property=kinematic_viscosity]")).to_contain_text("4.0000e-5")
    for name in ["JetA", "Glycerol", "Seawater", "SAE5W30", "Diesel", "WaterTemperature", "PropyleneGlycol"]:
        fluid.select_option(name)
        expect(source).to_contain_text(
            "FuelLib" if name == "JetA" else "CoolProp")
        expect(preview.locator("dd")).to_have_count(6)
        expect(setting(page, "density")).to_have_count(0)
    expect(page.get_by_label("液体の種類")).to_have_value("ConstantWater")
    switch_language(page, "en")
    expect(page.get_by_label("Liquid selection")
           ).to_have_value("PropyleneGlycol")
    expect(preview).to_contain_text("Kinematic viscosity")


def test_isothermal_settings_round_trip_and_independent_thermal_liquid(page, place, server):
    page.get_by_label("液体の種類").select_option("Seawater")
    setting(page, "fluid").select_option("EthyleneGlycol")
    fraction = setting(page, "concentration")
    enter(fraction, 0.05)
    basis = setting(page, "basis")
    basis.select_option("volume")
    expect(basis).to_have_value("mass")
    expect(page.locator("#toast")).to_contain_text("0.1")
    enter(fraction, 0.3)
    basis.select_option("volume")
    enter(setting(page, "temperature"), 308.15)
    enter(setting(page, "air_fraction"), 0.01)
    page.click("#isothermal-advanced summary")
    expect(setting(page, "critical_pressure")).to_have_count(0)
    enter(setting(page, "atmospheric_pressure"), 100000)
    expect(page.locator("#isothermal-pressure")).to_have_value("100000")
    enter(setting(page, "minimum_pressure"), 2000)
    setting(page, "pressure_check").select_option("warning")
    setting(page, "dissolution").select_option("true")
    enter(setting(page, "critical_pressure"), 2500000)
    page.keyboard.press("Control+z")
    expect(setting(page, "critical_pressure")).to_have_value("3000000")
    page.keyboard.press("Control+y")
    expect(setting(page, "critical_pressure")).to_have_value("2500000")
    place("Line", 340, 210)
    page.keyboard.press("Control+s")
    page.fill("#dirname", "isothermal")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    data = json.loads((server[0] / "isothermal/diagram.json").read_bytes())
    assert data["settings"]["thermal_liquid_fluid"] == "Seawater"
    assert data["settings"]["isothermal_liquid"] == {
        "fluid": "EthyleneGlycol", "basis": "volume", "concentration": 0.3, "temperature": 308.15,
        "air_fraction": .01, "atmospheric_pressure": 100000, "minimum_pressure": 2000,
        "pressure_check": "warning", "dissolution": True, "critical_pressure": 2500000,
    }
    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="isothermal").click()
    page.click("#submit")
    expect(basis).to_have_value("volume")
    expect(fraction).to_have_value("0.3")
    expect(setting(page, "dissolution")).to_have_value("true")
    enter(page.locator("#isothermal-pressure"), 101325)
    expect(page.locator("#isothermal-properties dd")).to_have_count(6)
    expect(page.locator("#status")).to_contain_text("保存済み")


def test_default_water_edits_and_wall_compliance_are_independent(page, place, server):
    # A new diagram has no explicit fluid settings until the first edit.
    enter(setting(page, "air_fraction"), 0)
    pipe = place("Line", 340, 210).locator(".body")
    wall = page.locator("[data-param=wallCompliance]")
    expect(wall).to_have_value("0")
    expect(page.locator("#inspector")).to_contain_text("壁の体積変化率")
    expect(page.locator("#inspector")).to_contain_text("水（20 ℃）")
    for key in ("density", "viscosity", "bulkModulus"):
        expect(page.locator(
            f"[data-param={key}], [data-read={key}], [data-write={key}]")).to_have_count(0)
    enter(wall, -1)
    expect(wall).to_have_attribute("data-error", "editor.invalid.nonnegative")
    wall.press("Escape")
    enter(wall, 2e-8)
    page.check("[data-write=wallCompliance]")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "wall-compliance")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    data = json.loads(
        (server[0] / "wall-compliance/diagram.json").read_bytes())
    assert data["settings"]["isothermal_liquid"] == {
        "fluid": "Water", "air_fraction": 0}
    params = data["blocks"][0]["parameters"]
    assert params["wallCompliance"] == 2e-8
    assert not {"density", "viscosity", "bulkModulus"}.intersection(params)

    for fluid, description in [("HydraulicOil", "作動油"), ("Water", "水（20 ℃）")]:
        page.click("#canvas", position={"x": 100, "y": 150})
        setting(page, "fluid").select_option(fluid)
        pipe.click()
        expect(page.locator("#inspector")).to_contain_text(description)
        assert float(wall.input_value()) == 2e-8
        expect(page.locator("[data-write=wallCompliance]")).to_be_checked()
        expect(page.locator("[data-read=wallCompliance]")).to_be_enabled()
    switch_language(page, "en")
    expect(page.locator("#inspector")).to_contain_text(
        "Relative wall compliance")
    expect(page.locator("#inspector")).to_contain_text("Water (20 °C)")
