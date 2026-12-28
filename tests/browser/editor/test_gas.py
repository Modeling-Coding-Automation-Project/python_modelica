"""Gas composition editor, graph preview, history and gas block ports."""

import json

from tests.browser.editor.helpers import switch_language
from tests.browser.helpers import expect, file_command


def test_gas_properties_preview_and_round_trip(page, server):
    page.click("#edit-gas")
    popup = page.locator("#gas-editor")
    expect(popup.locator('[name="name"]')).to_have_count(3)
    expect(popup.locator("[name=fraction]")).to_have_count(3)
    expect(popup.locator("[name=R]")).to_have_count(3)
    temperature = popup.locator("[name=probeT]")
    temperature.fill("300")
    cp = popup.locator("[data-property=cp]")
    expect(cp).to_contain_text("1002.098")
    expect(popup.locator("[data-property=R]")).to_contain_text("280.4718")
    expect(popup.locator("#gas-chart polyline")).to_have_count(1)
    expect(popup.locator("#gas-properties dd")).to_have_count(7)
    popup.locator("[name=probeP]").fill("202650")
    expect(popup.locator("[data-property=density]")).to_contain_text("2.408")
    popup.locator("[name=fraction]").first.fill(".5")
    expect(popup.locator("#gas-error")).to_be_visible()
    expect(page.locator("#gas-apply")).to_be_disabled()
    expect(cp).to_have_count(0)
    popup.locator("[name=fraction]").nth(1).fill(".4")
    popup.locator("[name=R]").first.fill("300")
    popup.locator('[name="name"]').first.fill("Test gas")
    temperature.fill("900")
    popup.locator("#gas-component").select_option("1")
    knots = popup.locator("tbody:visible")
    knot = knots.locator("[name=cp]").nth(8)
    knot.fill("100")
    expect(popup.locator("#gas-error")).to_contain_text("O2")
    knot.fill("1200")
    # 0.5 * 1145.530 + 0.4 * 1200 + 0.1 * 1204.254
    expect(cp).to_contain_text("1173.19")
    page.click("#gas-add")
    expect(page.locator("#gas-apply")).to_be_disabled()
    knots.locator("button").last.click()
    page.click("#gas-apply")
    summary = page.locator("#inspector .gas-summary")
    expect(summary).to_contain_text("Test gas 50%")
    page.keyboard.press("Control+z")
    expect(summary).to_contain_text("N2 75%")
    page.keyboard.press("Control+y")
    expect(summary).to_contain_text("Test gas 50%")
    page.click("#edit-gas")
    page.click("#gas-reset")
    expect(popup.locator('[name="name"]').first).to_have_value("N2")
    page.click("#gas-cancel")
    expect(summary).to_contain_text("Test gas 50%")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "mixture")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    settings = json.loads((server[0] / "mixture/diagram.json").read_bytes())["settings"]
    assert set(settings["gas"]) == {"components"}
    components = settings["gas"]["components"]
    assert components[0]["R"] == 300
    assert components[1]["cp"][8] == [900, 1200]
    assert [c["fraction"] for c in components] == [.5, .4, .1]
    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="mixture").click()
    page.click("#submit")
    expect(summary).to_contain_text("Test gas 50%")
    switch_language(page, "en")
    page.get_by_role("button", name="Gas mixture properties").click()
    expect(popup).to_contain_text("Mixture properties")
    temperature.fill("900")
    expect(cp).to_contain_text("1173.19")


def test_gas_library_and_coupling_ports(page, place):
    page.fill("#search", "気体")
    expect(page.locator("#gas-blocks [data-type]")).to_have_count(8)
    place("GasReservoir", 90, 145)
    for kind, x in [("GasCompressor", 260), ("GasTurbine", 450)]:
        machine = place(kind, x, 145)
        expect(machine.locator("[data-pin=A]")).to_have_attribute("data-domain", "gas")
        expect(machine.locator("[data-pin=p]")).to_have_attribute("data-domain", "rotational")
        expect(page.locator("[data-read=power]")).to_have_count(1)
        if kind == "GasCompressor":
            efficiency = page.locator("[data-param=efficiency]")
            efficiency.fill("0")
            efficiency.press("Enter")
            expect(efficiency).to_have_attribute("data-error", "editor.invalid.positive")
            efficiency.fill(".84")
            efficiency.press("Enter")
    place("GasMassFlowSource", 610, 145)
    place("GasOrifice", 90, 405)
    place("GasChamber", 260, 405)
    burner = place("GasCombustor", 450, 405)
    expect(burner.locator("[data-pin=fuel]")).to_have_attribute("data-domain", "thermalLiquid")
    expect(page.locator("[data-initial=P]")).to_have_value("101325")
    expect(page.locator("[data-read=fuelRate]")).to_have_count(1)
    place("GasNozzle", 610, 405)
    expect(page.locator("[data-read=thrust]")).to_have_count(1)
    expect(page.locator("#inspector")).to_contain_text("排気ノズル")
