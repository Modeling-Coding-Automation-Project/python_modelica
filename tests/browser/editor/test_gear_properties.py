"""Gear properties, lookup dialogs and controller bindings."""

import json

import numpy as np
import pytest
from scipy.interpolate import PchipInterpolator

from tests.browser.editor.helpers import switch_language
from tests.browser.helpers import expect
from tests.browser.viewer.helpers import filter_quantity


def save(page, server, name):
    page.keyboard.press("Control+s")
    page.fill("#dirname", name)
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    return json.loads((server[0] / name / "diagram.json").read_bytes())["blocks"][0]


def invalid(page, key, value, error):
    field = page.locator(f"[data-param={key}]")
    field.fill(value)
    field.press("Enter")
    expect(field).to_have_attribute("data-error", "editor.invalid." + error)
    field.press("Escape")


def test_sun_ratios_shaft_measurements_and_losses(page, place):
    place("RavigneauxGear", 320, 240)
    invalid(page, "largeRatio", "1", "sunRatios")
    invalid(page, "smallRatio", "2", "sunRatios")
    expect(page.locator("[data-param=efficiency], [data-param=smallEfficiency], [data-param=powerThreshold]")).to_have_count(0)
    page.select_option("[data-param=losses]", "1")
    invalid(page, "smallEfficiency", "0", "positive")
    invalid(page, "efficiency", "1.1", "fraction")
    expect(page.locator("[data-param=powerThreshold] + span")).to_have_text("W")
    expect(page.locator("[data-write], [data-initial]")).to_have_count(0)
    for pin in ["C", "R", "SL", "SS"]:
        for field in ("phi", "w", "tau", "mu", "J"):
            expect(page.locator(f"[data-read={field}{pin}]")).to_have_count(1)
        expect(page.locator(f"[data-param=J{pin}] + span")).to_have_text("kg·m²")
    expect(page.locator("[data-read=lossPower]")).to_have_count(1)
    switch_language(page, "en")
    expect(page.locator(".controller-io")).to_contain_text("Torque at small sun SS")
    expect(page.locator("[data-param=losses] option:checked")).to_have_text("Constant efficiency")


def test_variable_efficiency_is_writable_but_geometry_is_not(page, place, server):
    place("SimpleGearWithVariableEfficiency", 320, 240)
    expect(page.locator("[data-param=reverse] option:checked")).to_have_text("逆方向")
    expect(page.locator("[data-param=losses]")).to_have_count(0)
    expect(page.locator("[data-write]")).to_have_count(1)
    invalid(page, "minEfficiency", "0", "positive")
    page.check("[data-write=efficiency]")
    page.check("[data-read=wF]")
    saved = save(page, server, "variable-efficiency-ui")
    assert saved["controller"] == {"write": ["efficiency"], "read": ["wF"]}


def test_simple_gear_backlash_controls(page, place, server):
    place("SimpleGear", 330, 240)
    selector = page.locator("[data-param=backlash]")
    expect(selector.locator("option:checked")).to_have_text("なし")
    expect(page.locator("[data-read=backlashPosition]")).to_have_count(1)
    fields = {"gap": "m", "baseRadius": "m", "stiffness": "N/m", "damping": "N·s/m"}
    for name in fields:
        expect(page.locator(f"[data-param={name}], [data-read={name}]")).to_have_count(0)
    selector.select_option("1")
    expect(selector.locator("option:checked")).to_have_text("あり")
    for name, unit in fields.items():
        expect(page.locator(f"[data-param={name}] + span")).to_have_text(unit)
        expect(page.locator(f"[data-read={name}]")).to_have_count(1)
    invalid(page, "baseRadius", "0", "positive")
    page.fill("[data-param=gap]", "0.0005")
    page.press("[data-param=gap]", "Enter")
    selector.select_option("0")
    expect(page.locator("[data-param=gap]")).to_have_count(0)
    selector.select_option("1")
    expect(page.locator("[data-param=gap]")).to_have_value("0.0005")
    page.check("[data-read=backlashPosition]")
    saved = save(page, server, "gear-backlash")
    assert saved["parameters"]["backlash"] == 1
    assert saved["parameters"]["gap"] == .0005
    assert saved["controller"]["read"] == ["backlashPosition"]


def test_worm_loss_parameterization_and_teeth_limits(page, place):
    place("CycloidalDrive", 160, 200)
    invalid(page, "teeth", "1.5", "positiveInteger")
    invalid(page, "teeth", "24", "gearTeeth")
    place("WormGear", 420, 200)
    invalid(page, "ratio", "1", "gearRatio")
    expect(page.locator("[data-param=reverse] option:checked")).to_have_text("右ねじ")
    expect(page.locator("[data-param=frictionModel]")).to_have_count(0)
    page.select_option("[data-param=losses]", "1")
    expect(page.locator("[data-param=pressureAngle]")).to_have_value("17.5")
    expect(page.locator("[data-param=leadAngle] + span")).to_have_text("deg")
    invalid(page, "leadAngle", "90", "wormAngle")
    expect(page.locator("[data-param=efficiency]")).to_have_count(0)
    page.select_option("[data-param=frictionModel]", "1")
    expect(page.locator("[data-param=leadAngle], [data-param=pressureAngle], [data-param=friction]")).to_have_count(0)
    expect(page.locator("[data-param=efficiency], [data-param=backEfficiency]")).to_have_count(2)


@pytest.mark.parametrize("kind", ["HarmonicDrive", "SimpleGear"])
def test_load_efficiency_lookup(page, place, server, kind):
    place(kind, 350, 250)
    page.select_option("[data-param=losses]", "2")
    expect(page.locator("[data-param=powerThreshold], [data-read=efficiency], [data-read=torqueTable]")).to_have_count(0)
    expect(page.locator("[data-param=velocityThreshold] + span")).to_have_text("deg/s")
    page.click("#edit-gearEfficiency-table")
    expect(page.locator("#gearEfficiency-chart")).to_contain_text("[N·m]")
    expect(page.locator("#gearEfficiency-extrapolation option")).to_have_count(2)
    expect(page.locator("#gearEfficiency-extrapolation")).to_have_value("1")
    for points, values in [("[1,2]", "[1]"), ("[-1,2]", "[.3,.8]"), ("[1,1]", "[.3,.4]"),
                           ("[1,2]", "[1.1,.2]"), ("[1,2]", "[0,.7]")]:
        page.fill("[data-param=torqueTable]", points)
        page.fill("[data-param=efficiencyTable]", values)
        expect(page.locator("#gearEfficiency-apply")).to_be_disabled()
    page.fill("[data-param=efficiencyTable]", "[.4,.7]")
    page.select_option("#gearEfficiency-interpolation", "1")
    expect(page.locator("#gearEfficiency-apply")).to_be_disabled()
    page.fill("[data-param=torqueTable]", "[1,2,4]")
    page.fill("[data-param=efficiencyTable]", "[.4,.7,.8]")
    page.select_option("#gearEfficiency-extrapolation", "0")
    expect(page.locator("#gearEfficiency-chart circle title")).to_have_count(3)
    box = page.locator("#gearEfficiency-chart rect").bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + 20)
    x, _, _, y = page.locator("#gearEfficiency-preview output").inner_text().split()
    assert float(y) == pytest.approx(float(PchipInterpolator([1, 2, 4], [.4, .7, .8])(float(x))), rel=2e-5)
    page.click("#gearEfficiency-apply")
    page.select_option("[data-param=losses]", "1")
    expect(page.locator("#edit-gearEfficiency-table")).to_have_count(0)
    page.select_option("[data-param=losses]", "2")
    saved = save(page, server, f"efficiency-{kind}")["parameters"]
    assert saved["interpolation"] == 1 and saved["extrapolation"] == 0
    assert saved["torqueTable"] == [1, 2, 4]
    assert saved["efficiencyTable"] == [.4, .7, .8]


def test_limited_slip_speed_table_and_clutch_limits(page, place, server):
    place("LimitedSlipDifferential", 320, 250)
    invalid(page, "staticFriction", ".3", "gearFriction")
    invalid(page, "friction", ".35", "gearFriction")
    expect(page.locator("[data-param=reverse] option:checked")).to_have_text("中心線の右側")
    expect(page.locator("[data-read=slip], [data-read=clutchTorque]")).to_have_count(2)
    page.select_option("[data-param=frictionModel]", "1")
    page.select_option("[data-param=initialLocked]", "1")
    expect(page.locator("[data-param=initialLocked] option:checked")).to_have_text("締結")
    expect(page.locator("[data-param=friction]")).to_have_count(0)
    page.click("#edit-gearFriction-table")
    expect(page.locator("#gearFriction-chart")).to_contain_text("[rad/s]")
    page.fill("[data-param=speedTable]", "[0,100]")
    page.fill("[data-param=frictionTable]", "[.35,.2]")
    expect(page.locator("#gearFriction-apply")).to_be_disabled()
    page.fill("[data-param=frictionTable]", "[.32,.19]")
    page.click("#gearFriction-apply")
    invalid(page, "staticFriction", ".32", "gearFriction")
    page.select_option("[data-param=interpolation]", "1")
    expect(page.locator("[data-param=interpolation]")).to_have_value("0")
    expect(page.locator("#toast")).to_contain_text("3 点以上")
    saved = save(page, server, "limited-slip-ui")["parameters"]
    assert saved["speedTable"] == [0, 100]
    assert saved["frictionTable"] == [.32, .19]
    assert saved["initialLocked"] == saved["frictionModel"] == 1


def test_gear_signals_in_waveform_viewer(page, place, server):
    page.fill("[data-setting=end_time]", "0.01")
    gear = place("SimpleGear", 340, 240)
    base = place("Inertia", 110, 240)
    page.fill("[data-initial=w]", "180")
    page.press("[data-initial=w]", "Enter")
    follower = place("Inertia", 570, 240)
    gear.locator("[data-pin=B]").drag_to(base.locator("[data-pin=n]"))
    gear.locator("[data-pin=F]").drag_to(follower.locator("[data-pin=p]"))
    page.click("#run")
    page.fill("#dirname", "gear-waveforms")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    with np.load(server[0] / "gear-waveforms/result.npz") as result:
        np.testing.assert_allclose(result["Gear1_wB"], np.pi)
        np.testing.assert_allclose(result["Gear1_wF"], -np.pi / 2)
    with page.context.expect_page() as opened:
        page.click("#viewer-link")
    viewer = opened.value
    group = viewer.locator('#list [data-block="Gear1"]')
    expect(group).to_have_attribute("data-domain", "rotational")
    fields = group.locator(".signal:visible small")
    filter_quantity(viewer, "w")
    expect(fields).to_have_text(["入力軸 B の角速度 [rad/s]", "出力軸 F の角速度 [rad/s]"])
    filter_quantity(viewer, "s")
    expect(fields).to_have_text("歯面の相対変位 [m]")
    filter_quantity(viewer, "lossPower")
    expect(fields).to_have_text("損失動力 [W]")
    viewer.close()
