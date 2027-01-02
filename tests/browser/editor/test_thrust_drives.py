"""Edit the helical gear and connect its thrust port to a clutch."""

from tests.browser.editor.helpers import switch_language
from tests.browser.helpers import expect


def test_thrust_drive_properties_and_connection(page, place):
    def invalid(key, value, error):
        field = page.locator(f"[data-param={key}]")
        field.fill(value)
        field.press("Enter")
        expect(field).to_have_attribute(
            "data-error", "editor.invalid." + error)
        field.press("Escape")

    gear = place("HelicalGear", 180, 190)
    expect(page.locator("[data-param=helixAngle] + span")).to_have_text("deg")
    expect(page.locator(
        "[data-param=reverse] option:checked")).to_have_text("逆方向")
    expect(page.locator("[data-read=thrust]")).to_have_count(1)
    expect(page.locator("[data-write]")).to_have_count(0)
    invalid("pitchRadius", "0", "positive")
    for value in ("90", "-90"):
        invalid("helixAngle", value, "helixAngle")
    for value in ("0", "-30"):
        page.fill("[data-param=helixAngle]", value)
        page.press("[data-param=helixAngle]", "Enter")
        expect(gear.locator(".block-value")).to_have_text(f"β = {value}°")

    clutch = place("ForceActuatedFrictionClutch", 410, 420, rotate=True)
    expect(page.locator("[data-param=wTol] + span")).to_have_text("deg/s")
    invalid("surfaces", "1.5", "positiveInteger")
    invalid("friction", "0.18", "gearFriction")
    invalid("staticFriction", "0.15", "gearFriction")
    page.select_option("[data-param=initialLocked]", "1")
    expect(page.locator(
        "[data-param=initialLocked] option:checked")).to_have_text("締結")
    for key in ("slip", "clutchTorque", "normalForce", "M", "fP"):
        expect(page.locator(f"[data-read={key}]")).to_have_count(1)
    expect(page.locator("[data-write]")).to_have_count(0)
    expect(page.locator(".controller-io")).to_contain_text("クラッチ状態")
    switch_language(page, "en")
    expect(page.locator(".controller-io")).to_contain_text("Clamping force")
    for block in (gear, clutch):
        expect(block.locator("[data-pin=P]")
               ).to_have_attribute("data-domain", "translational")
        expect(block.locator(
            ".symbol[data-domain=translational]")).to_have_count(1)
    gear.locator("[data-pin=P]").drag_to(clutch.locator("[data-pin=P]"))
    expect(page.locator(
        "#drawing .wire[data-domain=translational]")).to_have_count(1)
