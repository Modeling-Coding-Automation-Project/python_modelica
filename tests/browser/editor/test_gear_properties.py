"""Driveline properties, lookup dialogs and controller bindings."""

import json

import numpy as np
import pytest
from scipy.interpolate import PchipInterpolator

from tests.browser.editor.helpers import switch_language
from tests.browser.helpers import expect, file_command
from tests.browser.viewer.helpers import filter_quantity


def save(page, server, name):
    page.keyboard.press("Control+s")
    page.fill("#dirname", name)
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    return json.loads((server[0] / name / "diagram.json").read_bytes())["blocks"][0]


def reopen(page, name):
    wires = page.locator("#drawing .wire .hit")
    points = wires.evaluate_all(
        "els => els.map(e => e.getAttribute('points'))")
    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text=name).click()
    page.click("#submit")
    expect(wires).to_have_count(len(points))
    for wire, expected in zip(wires.all(), points, strict=True):
        expect(wire).to_have_attribute("points", expected)
    page.locator("#drawing .block-name").first.click()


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
    expect(page.locator(
        "[data-param=efficiency], [data-param=smallEfficiency], [data-param=powerThreshold]")).to_have_count(0)
    page.select_option("[data-param=losses]", "1")
    invalid(page, "smallEfficiency", "0", "positive")
    invalid(page, "efficiency", "1.1", "fraction")
    expect(page.locator(
        "[data-param=powerThreshold] + span")).to_have_text("W")
    expect(page.locator("[data-write], [data-initial]")).to_have_count(0)
    for pin in ["C", "R", "SL", "SS"]:
        for field in ("phi", "w", "tau", "mu", "J"):
            expect(page.locator(f"[data-read={field}{pin}]")).to_have_count(1)
        expect(page.locator(
            f"[data-param=J{pin}] + span")).to_have_text("kg·m²")
    expect(page.locator("[data-read=lossPower]")).to_have_count(1)
    switch_language(page, "en")
    expect(page.locator(".controller-io")
           ).to_contain_text("Torque at small sun SS")
    expect(page.locator("[data-param=losses] option:checked")
           ).to_have_text("Constant efficiency")


def test_variable_efficiency_is_writable_but_geometry_is_not(page, place, server):
    place("SimpleGearWithVariableEfficiency", 320, 240)
    expect(page.locator(
        "[data-param=reverse] option:checked")).to_have_text("逆方向")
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
    fields = {"gap": "m", "baseRadius": "m",
              "stiffness": "N/m", "damping": "N·s/m"}
    for name in fields:
        expect(page.locator(
            f"[data-param={name}], [data-read={name}]")).to_have_count(0)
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
    expect(page.locator(
        "[data-param=reverse] option:checked")).to_have_text("右ねじ")
    expect(page.locator("[data-param=frictionModel]")).to_have_count(0)
    page.select_option("[data-param=losses]", "1")
    expect(page.locator("[data-param=pressureAngle]")).to_have_value("17.5")
    expect(page.locator("[data-param=leadAngle] + span")).to_have_text("deg")
    invalid(page, "leadAngle", "90", "wormAngle")
    expect(page.locator("[data-param=efficiency]")).to_have_count(0)
    page.select_option("[data-param=frictionModel]", "1")
    expect(page.locator(
        "[data-param=leadAngle], [data-param=pressureAngle], [data-param=friction]")).to_have_count(0)
    expect(page.locator(
        "[data-param=efficiency], [data-param=backEfficiency]")).to_have_count(2)


@pytest.mark.parametrize("kind", ["HarmonicDrive", "SimpleGear"])
def test_load_efficiency_lookup(page, place, server, kind):
    place(kind, 350, 250)
    page.select_option("[data-param=losses]", "2")
    expect(page.locator(
        "[data-param=powerThreshold], [data-read=efficiency], [data-read=torqueTable]")).to_have_count(0)
    expect(page.locator(
        "[data-param=velocityThreshold] + span")).to_have_text("deg/s")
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
    x, _, _, y = page.locator(
        "#gearEfficiency-preview output").inner_text().split()
    assert float(y) == pytest.approx(
        float(PchipInterpolator([1, 2, 4], [.4, .7, .8])(float(x))), rel=2e-5)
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
    expect(page.locator(
        "[data-param=reverse] option:checked")).to_have_text("中心線の右側")
    expect(page.locator(
        "[data-read=slip], [data-read=clutchTorque]")).to_have_count(2)
    page.select_option("[data-param=frictionModel]", "1")
    page.select_option("[data-param=initialLocked]", "1")
    expect(page.locator(
        "[data-param=initialLocked] option:checked")).to_have_text("締結")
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


def test_leadscrew_and_rack_geometry(page, place):
    screw = place("Leadscrew", 220, 200)
    expect(screw.locator(".block-value")).to_have_text("L = 15 mm/rev")
    expect(page.locator(
        "[data-param=reverse] option:checked")).to_have_text("右ねじ")
    expect(page.locator(
        "[data-param=frictionModel], [data-param=temperature]")).to_have_count(0)
    page.select_option("[data-param=losses]", "1")
    expect(page.locator("[data-param=leadAngle] + span")).to_have_text("deg")
    invalid(page, "halfAngle", "90", "threadHalfAngle")
    invalid(page, "leadAngle", "89", "screwFriction")
    page.select_option("[data-param=frictionModel]", "1")
    expect(page.locator(
        "[data-param=leadAngle], [data-param=halfAngle], [data-param=friction]")).to_have_count(0)
    invalid(page, "backEfficiency", "0", "positive")
    rack = place("RackAndPinion", 470, 200)
    expect(rack.locator(".block-value")).to_have_text("r = 0.1 m")
    expect(page.locator("[data-param=pitch]")).to_have_count(0)
    page.select_option("[data-param=parameterization]", "1")
    expect(page.locator(
        "[data-param=radius], [data-read=radius]")).to_have_count(0)
    invalid(page, "teeth", "6.2", "positiveInteger")
    expect(page.locator("[data-param=pitch] + span")).to_have_text("m")
    expect(rack.locator(".block-value")).to_have_text("r = 0.015915 m")
    switch_language(page, "en")
    expect(page.locator(".controller-io")).to_contain_text("Force at rack R")


@pytest.mark.parametrize("kind,pins", [("Leadscrew", "SN"), ("RackAndPinion", "PR")])
def test_temperature_efficiency_and_controller(page, place, server, kind, pins):
    drive = place(kind, 340, 230)
    expect(page.locator("[data-write]")).to_have_count(0)
    page.select_option("[data-param=losses]", "2")
    expect(page.locator(
        "[data-param=efficiency], [data-param=frictionModel]")).to_have_count(0)
    expect(page.locator(
        "[data-param=powerThreshold] + span")).to_have_text("W")
    expect(page.locator("[data-write]")).to_have_count(1)
    page.check("[data-write=temperature]")
    page.click("#edit-gearTemperature-table")
    expect(page.locator("#gearTemperature-chart")).to_contain_text("[K]")
    apply = page.locator("#gearTemperature-apply")
    for axis in ("[0,300,320]", "[300,300,320]", "[280,320]"):
        page.fill("[data-param=temperatureTable]", axis)
        expect(apply).to_be_disabled()
    page.fill("[data-param=temperatureTable]", "[280,300,340]")
    page.fill("[data-param=efficiencyTable]", "[.8,.7,1.01]")
    expect(apply).to_be_disabled()
    page.fill("[data-param=efficiencyTable]", "[.8,.7,.6]")
    if kind == "Leadscrew":
        page.fill("[data-param=backEfficiencyTable]", "[.4,.3,0]")
        expect(apply).to_be_disabled()
        page.fill("[data-param=backEfficiencyTable]", "[.4,.3,.2]")
        expect(page.locator("#gearTemperature-curve")).to_have_value("2")
        expect(page.locator("#gearTemperature-preview output")
               ).to_contain_text("0.3")
        page.select_option("#gearTemperature-curve", "1")
        expect(page.locator("#gearTemperature-preview output")
               ).to_contain_text("0.7")
    else:
        expect(page.locator(
            "#gearTemperature-curve, [data-param=backEfficiencyTable]")).to_have_count(0)
    page.select_option("#gearTemperature-interpolation", "1")
    page.select_option("#gearTemperature-extrapolation", "2")
    apply.click()
    inertia = place("Inertia", 110, 230)
    mass = place("Mass", 570, 230)
    drive.locator(
        f"[data-pin={pins[0]}]").drag_to(inertia.locator("[data-pin=n]"))
    drive.locator(
        f"[data-pin={pins[1]}]").drag_to(mass.locator("[data-pin=p]"))
    expect(page.locator(
        "#drawing .wire[data-domain=rotational]")).to_have_count(1)
    expect(page.locator(
        "#drawing .wire[data-domain=translational]")).to_have_count(1)
    project = f"temperature-{kind}"
    saved = save(page, server, project)
    assert saved["controller"]["write"] == ["temperature"]
    p = saved["parameters"]
    assert p["interpolation"] == 1 and p["extrapolation"] == 2
    assert p["temperatureTable"] == [280, 300, 340]
    assert p["efficiencyTable"] == [.8, .7, .6]
    if kind == "Leadscrew":
        assert p["backEfficiencyTable"] == [.4, .3, .2]
    reopen(page, project)
    expect(page.locator("[data-write=temperature]")).to_be_checked()
    page.click("#edit-gearTemperature-table")
    expect(page.locator("#gearTemperature-extrapolation")).to_have_value("2")
    expect(page.locator("#gearTemperature-interpolation")).to_have_value("1")
    for key in ("temperatureTable", "efficiencyTable", "backEfficiencyTable"):
        if key in p:
            assert json.loads(page.input_value(
                f"[data-param={key}]")) == p[key]


def test_synchronizer_geometry_friction_and_dog_mode(page, place, server):
    sync = place("Synchronizer", 320, 350)
    expect(page.locator("[data-write]")).to_have_count(0)
    for name in ("X1", "X2", "slip", "dogTorque", "coneTorque", "fS"):
        expect(page.locator(f"[data-read={name}]")).to_have_count(1)
    invalid(page, "innerDiameter", ".15", "coneDiameters")
    invalid(page, "coneGap", ".005", "syncGaps")
    invalid(page, "overlap", ".01", "toothOverlap")
    invalid(page, "staticFriction", ".3", "gearFriction")
    page.select_option("[data-param=frictionModel]", "1")
    page.click("#edit-gearFriction-table")
    page.select_option("#gearFriction-extrapolation", "2")
    page.fill("[data-param=frictionTable]", "[.35,.21,.17]")
    expect(page.locator("#gearFriction-apply")).to_be_disabled()
    page.fill("[data-param=frictionTable]", "[.33,.21,.17]")
    page.click("#gearFriction-apply")
    invalid(page, "staticFriction", ".32", "gearFriction")
    expect(page.locator(
        "[data-param=teeth], [data-param=backlash], [data-param=engagementSpeed]")).to_have_count(0)
    page.select_option("[data-param=dogModel]", "1")
    expect(page.locator("[data-param=maxTorque]")).to_have_count(0)
    expect(page.locator(
        "[data-param=engagementSpeed] + span")).to_have_text("deg/s")
    expect(page.locator("[data-param=backlash] + span")).to_have_text("deg")
    invalid(page, "backlash", "60", "syncBacklash")
    invalid(page, "teeth", "36", "syncBacklash")
    page.check("[data-read=X1]")
    mass = place("Mass", 320, 160, rotate=True)
    sync.locator("[data-pin=S]").drag_to(mass.locator("[data-pin=n]"))
    for pin, x, side in [("R", 110, "n"), ("H", 530, "p")]:
        inertia = place("Inertia", x, 350)
        sync.locator(
            f"[data-pin={pin}]").drag_to(inertia.locator(f"[data-pin={side}]"))
    expect(page.locator(
        "#drawing .wire[data-domain=translational]")).to_have_count(1)
    expect(page.locator(
        "#drawing .wire[data-domain=rotational]")).to_have_count(2)
    saved = save(page, server, "synchronizer")
    assert saved["parameters"]["dogModel"] == 1
    assert saved["parameters"]["frictionTable"] == [.33, .21, .17]
    assert saved["controller"]["read"] == ["X1"]
    reopen(page, "synchronizer")
    expect(page.locator("[data-read=X1]")).to_be_checked()
    expect(page.locator("[data-param=dogModel]")).to_have_value("1")
    page.click("#edit-gearFriction-table")
    expect(page.locator("#gearFriction-extrapolation")).to_have_value("2")
    assert json.loads(page.input_value(
        "[data-param=frictionTable]")) == [.33, .21, .17]


def test_synchronizer_friction_and_torque_by_temperature(page, place, server):
    place("Synchronizer", 320, 250)
    mode = page.locator("[data-param=frictionModel]")
    expect(page.locator("[data-param=maxTorque]")).to_have_count(1)
    mode.select_option("1")
    page.click("#edit-gearFriction-table")
    page.fill("[data-param=speedTable]", "[0, 100]")
    page.fill("[data-param=frictionTable]", "[.3, .21]")
    page.click("#gearFriction-apply")
    mode.select_option("2")
    expect(page.locator(
        "[data-param=friction], [data-param=staticFriction], [data-param=maxTorque]")).to_have_count(0)
    expect(page.locator("[data-param=temperature] + span")).to_have_text("K")
    invalid(page, "temperature", "0", "positive")
    page.check("[data-write=temperature]")
    page.click("#edit-syncTemperature-table")
    expect(page.locator("#syncTemperature-curve option")).to_have_count(3)
    expect(page.locator("#syncTemperature-chart")).to_contain_text("[K]")
    apply = page.locator("#syncTemperature-apply")
    for key, bad, good in [
        ("temperatureTable", "[0,300,320]", "[290,300,320]"),
        ("frictionTemperatureTable", "[.3,0,.25]", "[.31,.26,.21]"),
        ("staticFrictionTable", "[.32,.33,.21]", "[.32,.33,.34]"),
        ("maxTorqueTable", "[1000,0,800]", "[1100,950,800]"),
    ]:
        page.fill(f"[data-param={key}]", bad)
        expect(apply).to_be_disabled()
        page.fill(f"[data-param={key}]", good)
        expect(apply).to_be_enabled()
    expect(page.locator("#syncTemperature-preview output")
           ).to_have_text("300 K → 950 N·m")
    page.select_option("#syncTemperature-interpolation", "1")
    page.select_option("#syncTemperature-extrapolation", "2")
    apply.click()
    # The temperature curve supports PCHIP. The two-point speed curve does not.
    mode.select_option("1")
    expect(mode).to_have_value("2")
    expect(page.locator("#toast")).to_contain_text("3 点以上")
    saved = save(page, server, "thermal-sync")
    assert saved["parameters"]["frictionTable"] == [.3, .21]
    reopen(page, "thermal-sync")
    expect(mode).to_have_value("2")
    expect(page.locator("[data-write=temperature]")).to_be_checked()
    page.click("#edit-syncTemperature-table")
    expect(page.locator("#syncTemperature-interpolation")).to_have_value("1")
    expect(page.locator("#syncTemperature-extrapolation")).to_have_value("2")
    assert json.loads(page.input_value(
        "[data-param=maxTorqueTable]")) == [1100, 950, 800]


def run_and_view(page, server, project, expected):
    page.click("#run")
    page.fill("#dirname", project)
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    with np.load(server[0] / project / "result.npz") as result:
        for key, value in expected.items():
            np.testing.assert_allclose(result[key], value)
    with page.context.expect_page() as opened:
        page.click("#viewer-link")
    return opened.value


def test_gear_signals_in_waveform_viewer(page, place, server):
    page.fill("[data-setting=end_time]", "0.01")
    gear = place("SimpleGear", 340, 240)
    base = place("Inertia", 110, 240)
    page.fill("[data-initial=w]", "180")
    page.press("[data-initial=w]", "Enter")
    follower = place("Inertia", 570, 240)
    gear.locator("[data-pin=B]").drag_to(base.locator("[data-pin=n]"))
    gear.locator("[data-pin=F]").drag_to(follower.locator("[data-pin=p]"))
    viewer = run_and_view(page, server, "gear-waveforms",
                          {"Gear1_wB": np.pi, "Gear1_wF": -np.pi / 2})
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


def test_leadscrew_mixed_motion_waveforms(page, place, server):
    page.fill("[data-setting=end_time]", "0.01")
    screw = place("Leadscrew", 340, 240)
    shaft = place("Inertia", 110, 240)
    page.fill("[data-initial=w]", "360")
    page.press("[data-initial=w]", "Enter")
    mass = place("Mass", 570, 240)
    page.fill("[data-initial=v]", "0.015")
    page.press("[data-initial=v]", "Enter")
    screw.locator("[data-pin=S]").drag_to(shaft.locator("[data-pin=n]"))
    screw.locator("[data-pin=N]").drag_to(mass.locator("[data-pin=p]"))
    viewer = run_and_view(page, server, "screw-waveforms",
                          {"Screw1_wS": 2 * np.pi, "Screw1_vN": .015})
    fields = viewer.locator(
        '#list [data-block="Screw1"] .signal:visible small')
    filter_quantity(viewer, "w")
    expect(fields).to_have_text("ねじ軸 S の角速度 [rad/s]")
    filter_quantity(viewer, "velocity")
    expect(fields).to_have_text("ナット N の速度 [m/s]")
    viewer.close()


def test_engine_performance_controls_and_binding(page, place, server):
    engine = place("GenericEngine", 330, 230)
    expect(engine.locator(".pin-label")).to_have_text(["B", "F"])
    expect(engine.locator(".block-value")).to_have_text("230 kW · 100%")
    expect(page.locator(
        "[data-param=torqueCommand], [data-param=initialSpeed]")).to_have_count(0)
    expect(page.locator("[data-param=powerSpeed] + span")).to_have_text("rpm")
    expect(page.locator("[data-write]")).to_have_count(2)
    invalid(page, "stallThreshold", "500", "engineLimits")
    invalid(page, "throttle", "1.1", "fraction")
    page.select_option("[data-param=engineType]", "2")
    invalid(page, "maxTorque", "600", "enginePeak")
    page.click("#edit-engine-table")
    expect(page.locator("#engine-editor output")
           ).to_have_text("6857.68 rpm → 320.274 N·m · 230 kW")
    expect(page.locator("#engine-editor textarea")).to_have_count(0)
    page.select_option("#engine-curve", "power")
    page.click("#engine-cancel")
    page.select_option("[data-param=inputMode]", "1")
    for key in ["inertiaEnabled", "lagEnabled", "idleEnabled", "redlineEnabled"]:
        page.select_option(f"[data-param={key}]", "1")
    expect(page.locator("[data-param=initialSpeed] + span")
           ).to_have_text("rpm")
    expect(page.locator(
        "[data-param=throttle], [data-write=throttle]")).to_have_count(0)
    invalid(page, "initialThrottle", "-0.1", "fraction")
    invalid(page, "idleSpeed", "5000", "engineControl")
    for key in ["torqueCommand", "torqueLoss", "idleSpeed", "redlineSpeed"]:
        page.check(f"[data-write={key}]")
    for key in ["FC", "trq", "w", "P", "actualThrottle", "availableTorque"]:
        page.check(f"[data-read={key}]")
    saved = save(page, server, "engine-controls")
    assert set(saved["controller"]["write"]) == {
        "torqueCommand", "torqueLoss", "idleSpeed", "redlineSpeed"}
    assert set(saved["controller"]["read"]) == {
        "FC", "trq", "w", "P", "actualThrottle", "availableTorque"}
    switch_language(page, "en")
    expect(page.locator("[data-param=engineType] option:checked")
           ).to_have_text("Specify peak torque")
    expect(page.locator(".controller-io")
           ).to_contain_text("Engine angular velocity")


def test_engine_tables_resample_shared_axes_and_reopen(page, place, server):
    place("GenericEngine", 330, 230)
    page.select_option("[data-param=model]", "1")
    page.click("#edit-engine-table")
    page.fill("[data-param=speedTable]", "[1000, 1500, 2000]")
    expect(page.locator("#engine-apply")).to_be_disabled()
    page.fill("[data-param=torqueTable]", "[110, 140, 120]")
    page.select_option("#engine-interpolation", "1")
    expect(page.locator("#engine-editor output")).to_contain_text("140 N·m")
    page.click("#engine-apply")
    page.select_option("[data-param=model]", "2")
    page.click("#edit-engine-table")
    assert json.loads(page.input_value(
        "[data-param=powerTable]")) == [30000, 50000, 70000]
    expect(page.locator("#engine-editor output")).to_contain_text("50 kW")
    page.click("#engine-cancel")
    page.select_option("[data-param=fuelModel]", "3")
    page.click("#edit-engine-fuel")
    page.fill("[data-param=fuelSpeedTable]", "[1000,1000,3000]")
    expect(page.locator("#engine-apply")).to_be_disabled()
    page.fill("[data-param=fuelSpeedTable]", "[1000,2000,3000]")
    page.fill("[data-param=fuelTorqueTable]", "[0,100,200]")
    page.fill("[data-param=bsfcTable]",
              "[[-1,300,315], [350,270,255], [320,260,265]]")
    expect(page.locator("#engine-apply")).to_be_disabled()
    bsfc = [[400, 300, 315], [350, 270, 255], [320, 260, 265]]
    page.fill("[data-param=bsfcTable]", json.dumps(bsfc))
    page.select_option("#engine-interpolation", "1")
    page.select_option("#engine-curve", "map")
    area = page.locator("#engine-chart image")
    expect(area).to_be_visible()
    area.hover(position={"x": 135, "y": 67})
    output = page.locator("#engine-editor output")
    rpm, _, _, torque, _, _, value, unit = output.inner_text().split()
    column = PchipInterpolator([0, 100, 200], bsfc, axis=1)(float(torque))
    assert unit == "g/kWh"
    assert float(value) == pytest.approx(PchipInterpolator(
        [1000, 2000, 3000], column)(float(rpm)), rel=2e-5)
    page.select_option("#engine-curve", "flow")
    area.hover(position={"x": 135, "y": 67})
    flow = output.inner_text().split()
    assert flow[-1] == "g/s"
    assert float(flow[-2]) == pytest.approx(float(value) *
                                            float(torque) * float(rpm) * np.pi / 30 / 3.6e6, rel=2e-5)
    page.select_option("#engine-curve", "2000")
    expect(output).to_have_text("100 N·m → 270 g/kWh")
    page.click("#engine-apply")
    page.select_option("[data-param=fuelModel]", "4")
    expect(page.locator("[data-param=revolutions]")).to_have_value("2")
    page.select_option("[data-param=revolutions]", "1")
    page.click("#edit-engine-fuel")
    expect(page.locator("#engine-apply")).to_be_enabled()
    page.click("#engine-reset")
    page.click("#engine-cancel")
    p = save(page, server, "engine-tables")["parameters"]
    assert p["revolutions"] == 1
    assert p["fuelInterpolation"] == p["interpolation"] == 1
    assert p["bsfcTable"] == bsfc
    assert np.shape(p["fuelTable"]) == (3, 3)
    assert np.shape(p["pressureBsfcTable"]) == (3, 8)
    reopen(page, "engine-tables")
    expect(page.locator("[data-param=revolutions]")).to_have_value("1")
    page.select_option("[data-param=fuelModel]", "3")
    page.click("#edit-engine-fuel")
    assert json.loads(page.input_value("[data-param=bsfcTable]")) == bsfc


def test_engine_signal_filters(page, place, server):
    page.fill("[data-setting=end_time]", "0.01")
    engine = place("GenericEngine", 340, 240)
    page.select_option("[data-param=inertiaEnabled]", "1")
    page.select_option("[data-param=fuelModel]", "1")
    page.select_option("[data-param=idleEnabled]", "1")
    page.check("[data-write=idleSpeed]")
    base = place("RotationalReference", 110, 320)
    follower = place("Inertia", 570, 240)
    engine.locator("[data-pin=B]").drag_to(base.locator("[data-pin=p]"))
    engine.locator("[data-pin=F]").drag_to(follower.locator("[data-pin=p]"))
    viewer = run_and_view(page, server, "engine-waveforms",
                          {"Engine1_actualThrottle": 1})
    fields = viewer.locator(
        '#list [data-block="Engine1"] .signal:visible small')
    for quantity, label in [("actualThrottle", "実スロットル開度"), ("power", "軸出力 [W]"),
                            ("massFlow", "燃料質量流量 [kg/s]"), ("write", "アイドル回転速度 [rpm]")]:
        filter_quantity(viewer, quantity)
        expect(fields).to_have_text(label)
        viewer.locator(
            '#list [data-block="Engine1"] .signal:visible input').check()
    viewer.click("#overlay")
    expect(viewer.locator(".plot-heading h3")).to_have_text([
        "燃料質量流量 [kg/s]", "実スロットル開度", "軸出力 [W]", "アイドル回転速度 [rpm]",
    ])
    viewer.close()
