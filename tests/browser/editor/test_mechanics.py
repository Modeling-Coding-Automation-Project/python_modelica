"""Mechanical library, display units, domain boundaries and a driven rigid body."""

import json

import numpy as np
import pytest

from src.python_modelica.blocks.tire import brush, fiala
from tests.browser.editor.helpers import switch_language
from tests.browser.helpers import expect, file_command


def test_mechanical_library_and_localized_properties(page):
    page.fill("#search", "機械")
    root = page.locator("#mechanics-blocks")
    expect(page.locator("#mechanics .count")).to_have_text("51")
    groups = root.locator(":scope > [data-category]")
    expect(groups).to_have_count(2)
    for group, label in zip(groups.all(), ["並進運動", "回転運動"], strict=True):
        expect(group).to_contain_text(label)
        branch = page.locator("#" + group.get_attribute("aria-controls"))
        categories = ["Components", "Constraints",
                      "Sources", "Interfaces", "Sensors"]
        if label == "回転運動":
            categories.insert(1, "Driveline")
        assert branch.locator(
            "[data-category]").evaluate_all("els => els.map(e => e.dataset.category)") == categories
        expect(branch.locator(".tile")).to_have_count(
            37 if label == "回転運動" else 14)

    groups.first.click()
    expect(root.locator(".tile:visible")).to_have_count(37)
    page.fill("#search", "Multibody Interface")
    expect(root.locator(".tile")).to_have_text(
        ["並進運動インターフェース", "回転運動インターフェース"])
    switch_language(page, "en")
    expect(root.locator(".tile")).to_have_text(
        ["Translational Multibody Interface", "Rotational Multibody Interface"])
    switch_language(page, "ja")
    page.fill("#search", "回転慣性")
    expect(root.locator(".tile .alternate-name")
           ).to_have_text(["Inertia", "Rotational Inerter"])
    page.click("[data-type=RotationalInerter]")
    expect(page.locator("[data-initial=phi] + span")).to_have_text("deg")
    expect(page.locator("[data-initial=w] + span")).to_have_text("deg/s")
    expect(page.locator("[data-initial=tau] + span")).to_have_text("N·m")
    expect(page.locator(".controller-io")).to_contain_text("相対角速度")
    switch_language(page, "en")
    expect(root.locator(".tile")).to_have_text(
        ["Inertia", "Rotational Inerter"], use_inner_text=True)
    expect(page.locator(".controller-io")
           ).to_contain_text("Relative angular velocity")
    page.fill("#search", "Rotational Hard Stop")
    root.locator(".tile").click()
    lower = page.locator("[data-param=lower]")
    expect(lower.locator("+ span")).to_have_text("deg")
    expect(page.locator("[data-param=upper] + span")).to_have_text("deg")
    assert float(lower.input_value()) == pytest.approx(np.rad2deg(-1))
    # The displayed limit is rounded, so copying it back must still count as equality.
    lower.fill(page.input_value("[data-param=upper]"))
    lower.press("Enter")
    expect(lower).to_have_attribute("data-error", "editor.invalid.limits")
    lower.press("Escape")
    lower.fill("-45")
    lower.press("Enter")
    page.fill("[data-param=upper]", "90")
    page.press("[data-param=upper]", "Enter")
    expect(page.locator("#drawing .block-value").last).to_have_text("-45 … 90 deg")


def test_magic_formula_tire_ports_signals_and_slip_limits(page, place):
    page.fill("#search", "マジックフォーミュラ")
    expect(page.locator("#library-tree .tile")
           ).to_have_text(["Magic Formulaタイヤ"] * 2)
    tire = place("MagicFormulaTire", 180, 210)
    expect(tire.locator(".pin-label")).to_have_text(["A", "H"])
    expect(page.locator("[data-param=initialSpeed] + span")
           ).to_have_text("deg/s")
    force = page.locator("#tire-x + output")
    expected = 3000 * np.sin(1.9 * np.arctan(1 - .97 * (1 - np.arctan(1))))
    assert float(force.text_content().split()[
                 2]) == pytest.approx(expected, rel=2e-5)
    page.fill("[data-param=normalLoad]", "0")
    page.press("[data-param=normalLoad]", "Enter")
    expect(force).to_have_text("0.1 → 0 N")
    expect(page.locator("[data-write]")).to_have_count(5)
    for name in ["B", "C", "D", "E", "normalLoad"]:
        expect(page.locator(f"[data-write={name}]")).to_have_count(1)
    expect(page.locator(".controller-io")).to_contain_text("縦スリップ率")
    wheel = place("MagicFormulaTire3D", 410, 210)
    expect(wheel.locator(
        "[data-domain=multibody][data-pin=frame_b]")).to_have_count(1)
    expect(page.locator("[data-write], [data-initial]")).to_have_count(0)
    expect(page.locator("[data-param=trail] + span")).to_have_text("m")
    expect(page.locator("#tire-x polyline, #tire-y polyline")).to_have_count(2)
    side = page.locator("#tire-y + output")
    assert float(side.text_content().split()[2]) < 0
    page.locator("#tire-y rect").click(position={"x": 16, "y": 30})
    assert float(side.text_content().split()[2]) > 0
    for name in ["fx", "fy", "fz", "mx", "my", "mz", "slip", "alpha", "camber", "gap", "v", "w"]:
        expect(page.locator(f"[data-read={name}]")).to_have_count(1)
    for key in ["slipMin", "slipMax"]:
        field = page.locator(f"[data-param={key}]")
        field.fill("0")
        field.press("Enter")
        expect(field).to_have_attribute(
            "data-error", "editor.invalid.tireSlipRange")
        field.press("Escape")
    switch_language(page, "en")
    expect(page.locator(".controller-io")
           ).to_contain_text("Self-aligning torque")


@pytest.mark.parametrize("model, law", [("Fiala", fiala), ("Brush", brush)])
def test_tire_stiffness_and_friction_previews(page, place, model, law):
    page.fill("#search", model)
    expect(page.locator("#library-tree .tile")
           ).to_have_text([model + "タイヤ"] * 2)
    tire = place(model + "Tire", 180, 210)
    expect(tire.locator(".pin-label")).to_have_text(["A", "H"])
    expect(page.locator("[data-param=Cx] + span")).to_have_text("N")
    expect(page.locator("[data-param=relaxationX] + span")).to_have_text("m")
    expect(page.locator(
        "[data-param=Cy], [data-param=relaxationY], #tire-y")).to_have_count(0)
    expect(page.locator(".controller-io")).to_contain_text("縦スリップ率")
    for key, value in [("Cx", 30000), ("normalLoad", 3000), ("muSliding", .8), ("muStatic", 1)]:
        expect(page.locator(f"[data-write={key}]")).to_have_count(1)
        field = page.locator(f"[data-param={key}]")
        field.fill(str(value))
        field.press("Enter")
    expected, _, _ = law(.1, 0., 3000, 30000, 0., 1., .8)
    force = page.locator("#tire-x + output")
    assert float(force.text_content().split()[
                 2]) == pytest.approx(expected, rel=3e-5)
    friction = page.locator("[data-param=muSliding]")
    friction.fill("1.1")
    friction.press("Enter")
    expect(friction).to_have_attribute(
        "data-error", "editor.invalid.tireFriction")
    friction.press("Escape")
    page.fill("[data-param=normalLoad]", "0")
    page.press("[data-param=normalLoad]", "Enter")
    expect(force).to_have_text("0.1 → 0 N")

    wheel = place(model + "Tire3D", 410, 210)
    expect(wheel.locator(".pin-label")).to_have_text(["A", "B"])
    expect(page.locator("[data-param=Cy] + span")).to_have_text("N/rad")
    expect(page.locator("[data-param=relaxationY] + span")).to_have_text("m")
    expect(page.locator("#tire-x polyline, #tire-y polyline")).to_have_count(2)
    if model == "Brush":
        page.fill("[data-param=nominalLoad]", "4500")
        page.press("[data-param=nominalLoad]", "Enter")
        expect(page.locator("#tire-load")).to_have_text("4500 N")
    else:
        expect(page.locator(
            "[data-param=camberStiffness] + span")).to_have_text("N/rad")
    load = 4500 if model == "Brush" else 3000
    _, fy, _ = law(0., np.tan(np.deg2rad(5)), load, 60000, 45000, 1., .85)
    side = page.locator("#tire-y + output")
    assert float(side.text_content().split()[
                 2]) == pytest.approx(fy / load, rel=3e-5)
    expect(page.locator("[data-read=mz]")).to_have_count(1)
    switch_language(page, "en")
    expect(page.locator("#inspector")).to_contain_text("Cornering stiffness")


def test_nonlinear_mechanical_symbols_and_pin_names(page, place):
    paths = set()
    for kind, x, y in [
        ("NonlinearTranslationalSpring", 150,
         160), ("NonlinearTranslationalDamper", 350, 160),
        ("NonlinearRotationalSpring", 150,
         320), ("NonlinearRotationalDamper", 350, 320),
        ("VariableRatioTransmission", 550, 320),
    ]:
        block = place(kind, x, y)
        path = block.locator(".symbol").get_attribute("d")
        assert path and path not in paths
        paths.add(path)
        if kind.startswith("Nonlinear"):
            linear = kind.removeprefix("Nonlinear")
            assert path != page.locator(
                f"[data-type={linear}] .preview path").first.get_attribute("d")
            expect(block.locator(".pin-label")).to_have_text(["R", "C"])
        else:
            expect(block.locator(".pin-label")).to_have_text(["B", "F"])


def test_friction_clutch_direction_and_limits(page, place):
    page.fill("#search", "動力伝達")
    tiles = page.locator("#mechanics-blocks .tile")
    expect(tiles).to_have_text([
        "摩擦クラッチ", "トルクコンバーター", "可変速比変速機", "単純歯車", "可変効率単純歯車", "ウォームギヤ",
        "サイクロイド減速機", "波動歯車減速機", "遊星歯車", "複合遊星歯車", "ダブルピニオン遊星歯車",
        "ラビニヨ式遊星歯車", "差動装置", "差動制限装置（LSD）",
        "送りねじ", "ラック＆ピニオン", "シンクロナイザー", "Magic Formulaタイヤ", "Fialaタイヤ", "Brushタイヤ",
        "はすば歯車", "押付力式摩擦クラッチ", "汎用エンジン",
    ])
    clutch = place("FrictionClutch", 320, 220)
    expect(page.locator("#block-name")).to_have_value("Clutch1")
    expect(clutch.locator(".pin-label")).to_have_text(["B", "F"])
    expect(page.locator("#inspector")).to_contain_text("基準軸 B（p）")
    expect(page.locator("[data-param=wTol] + span")).to_have_text("deg/s")
    expect(page.locator(".controller-io")).to_contain_text("クラッチ状態")
    for name in ("unidirectional", "initialLocked", "S", "M", "lossPower"):
        expect(page.locator(f"[data-read={name}]")).to_have_count(1)
        expect(page.locator(f"[data-write={name}]")).to_have_count(0)
    expect(page.locator("[data-write]")).to_have_count(4)
    for name, value, error in [("tK", "16", "clutchLimits"), ("tP", "8", "clutchLimits"),
                               ("tM", "-8", "clutchLimits"), ("tM",
                                                              "1", "nonpositive"),
                               ("wTol", "0", "positive")]:
        field = page.locator(f"[data-param={name}]")
        field.fill(value)
        field.press("Enter")
        expect(field).to_have_attribute(
            "data-error", "editor.invalid." + error)
        field.press("Escape")
    direction = page.locator("[data-param=unidirectional]")
    direction.select_option("1")
    page.fill("[data-param=tM]", "0")
    page.press("[data-param=tM]", "Enter")
    direction.select_option("0")
    expect(direction).to_have_value("1")
    expect(page.locator("#toast")).to_contain_text("−tK")
    page.fill("[data-param=tK]", "0")
    page.press("[data-param=tK]", "Enter")
    direction.select_option("0")
    expect(direction).to_have_value("0")
    expect(clutch.locator(".block-value")).to_have_text("tK = 0 N·m")
    switch_language(page, "en")
    expect(tiles).to_have_text([
        "Friction Clutch", "Torque Converter", "Variable Ratio Transmission", "Simple Gear",
        "Simple Gear with Variable Efficiency", "Worm Gear", "Cycloidal Drive", "Harmonic Drive",
        "Planetary Gear", "Compound Planetary Gear", "Double-Pinion Planetary Gear", "Ravigneaux Gear",
        "Differential", "Limited-Slip Differential", "Leadscrew", "Rack & Pinion", "Synchronizer",
        "Tire (Magic Formula)", "Tire (Fiala)", "Tire (Brush)", "Helical Gear", "Force-Actuated Friction Clutch", "Generic Engine",
    ])
    expect(direction.locator("option:checked")).to_have_text("Bidirectional")
    expect(page.locator(".controller-io")).to_contain_text("Slip speed")


def test_clutch_initial_lock_state_and_controller_read(page, place, server):
    place("FrictionClutch", 320, 220)
    initial = page.locator("[data-param=initialLocked]")
    expect(initial).to_have_value("0")
    expect(initial.locator("option:checked")).to_have_text("解放")
    initial.select_option("1")
    expect(initial.locator("option:checked")).to_have_text("締結")
    expect(page.locator("#inspector")).to_contain_text("角運動量を保って")
    page.check("[data-read=initialLocked]")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "clutch-initial-lock")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    diagram = json.loads(
        (server[0] / "clutch-initial-lock/diagram.json").read_bytes())
    assert diagram["blocks"][0]["parameters"]["initialLocked"] == 1
    assert diagram["blocks"][0]["controller"]["read"] == ["initialLocked"]
    switch_language(page, "en")
    expect(initial.locator("option:checked")).to_have_text("Locked")
    initial.select_option("0")
    expect(initial.locator("option:checked")).to_have_text("Unlocked")
    expect(page.locator("#inspector")).not_to_contain_text("angular momentum")


def test_torque_converter_curves_and_saved_parameters(page, place, server):
    converter = place("TorqueConverter", 320, 220)
    expect(page.locator("#block-name")).to_have_value("Converter1")
    expect(converter.locator(".pin-label")).to_have_text(["I", "T"])
    expect(page.locator("#inspector")).to_contain_text("タービン T（n）")
    for key in ("wI", "wT", "tauT", "speedRatio", "torqueRatio", "lossPower"):
        expect(page.locator(f"[data-read={key}]")).to_have_count(1)
    expect(page.locator("[data-read$=Table]")).to_have_count(0)
    expect(page.locator("[data-write]")
           ).to_have_attribute("data-write", "capacityScale")
    page.fill("[data-param=capacityScale]", "0.75")
    page.press("[data-param=capacityScale]", "Enter")
    expect(converter.locator(".block-value")).to_have_text("× 0.75")
    page.click("#edit-converter-table")
    expect(page.locator("#converter-chart circle title")).to_have_count(11)
    values = {"speedRatioTable": [0, .5, 1], "torqueRatioTable": [2, 1.4, 1],
              "driveCapacityTable": [8e-5, 6e-5, 0], "coastCapacityTable": [6e-5, 4e-5, 0]}
    for name, knots in values.items():
        page.fill(f"[data-param={name}]", str(knots))
    expect(page.locator("#converter-preview output")
           ).to_have_text("0.5 → 0.00004 N·m/rpm²")
    for name, invalid in [("speedRatioTable", "[0, 0, 1]"), ("speedRatioTable", "[.1, .5, 1]"),
                          ("torqueRatioTable",
                           "[2, .5, 1]"), ("torqueRatioTable", "[2, 1.2, 1.1]"),
                          ("driveCapacityTable",
                           "[1, 0]"), ("driveCapacityTable", "[2, 1, .1]"),
                          ("coastCapacityTable", "[2, -1, 0]"), ("coastCapacityTable", "[1e400, 1, 0]")]:
        page.fill(f"[data-param={name}]", invalid)
        expect(page.locator("#converter-error")).to_be_visible()
        expect(page.locator("#converter-apply")).to_be_disabled()
        page.fill(f"[data-param={name}]", str(values[name]))
        expect(page.locator("#converter-apply")).to_be_enabled()
    page.select_option("#converter-curve", "1")
    expect(page.locator("#converter-preview output")).to_have_text("0.5 → 1.4")
    page.click("#converter-apply")
    page.click("#edit-converter-table")
    page.click("#converter-reset")
    expect(page.locator("#converter-chart circle title")).to_have_count(11)
    page.click("#converter-cancel")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "torque-converter")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    diagram = json.loads(
        (server[0] / "torque-converter/diagram.json").read_bytes())
    assert diagram["blocks"][0]["parameters"] == {
        **values, "capacityScale": .75}


@pytest.mark.parametrize("motion,drive,axis,fields", [
    ("Translational", "ForceSource", "x", ("s", "v", "f")),
    ("Rotational", "TorqueSource", "z", ("phi", "w", "tau")),
])
def test_multibody_interface_terminals(page, place, server, motion, drive, axis, fields):
    source = place(drive, 135, 155, rotate=True)
    reference = place(motion + "Reference", 135, 395)
    body = place("Body", 620, 160)
    anchor = place("Fixed", 620, 370)
    interface = place(motion + "MultibodyInterface", 360, 250)
    expect(page.locator("#block-name")).to_have_value(motion[0] + "Interface1")
    expect(page.locator("#inspector .preview .pin")).to_have_count(4)
    expect(page.locator("[data-write]")).to_have_count(0)
    for dim in "xyz":
        expect(page.locator(f"[data-param=n{dim}]")
               ).to_have_value("1" if dim == axis else "0")
    for field in fields:
        expect(page.locator(f"[data-initial={field}]")).to_have_value("0")
        page.check(f"[data-read={field}]")

    def pin(key):
        return interface.locator(f"[data-pin={key}]")

    for key, domain, location in [
        ("p", motion.lower(), "-30 -70"), ("n", motion.lower(), "-30 70"),
        ("frame_b", "multibody", "30 -70"), ("frame_a", "multibody", "30 70"),
    ]:
        expect(pin(key)).to_have_attribute("data-domain", domain)
        expect(pin(key)).to_have_attribute(
            "transform", f"translate({location})")
    pin("p").drag_to(body.locator("[data-pin=frame_a]"))
    expect(page.locator("#toast")).to_contain_text("直接接続できません")
    expect(page.locator("#drawing .wire")).to_have_count(0)
    for key, other, other_key in [
        ("p", source, "p"), ("n", reference, "p"),
        ("frame_b", body, "frame_a"), ("frame_a", anchor, "frame_b"),
    ]:
        pin(key).drag_to(other.locator(f"[data-pin={other_key}]"))
        # In SVG coordinates an outgoing wire goes up from the upper row and down from the lower row.
        start, bend = page.locator("#drawing .wire .hit").last.evaluate(
            "line => Array.from(line.points).slice(0, 2).map(p => [p.x, p.y])")
        assert bend[0] == start[0]
        assert bend[1] < start[1] if key in (
            "p", "frame_b") else bend[1] > start[1]
    source.locator("[data-pin=n]").drag_to(reference.locator("[data-pin=p]"))
    expect(page.locator(
        "#drawing .wire[data-domain=multibody]")).to_have_count(2)
    expect(page.locator(
        f"#drawing .wire[data-domain={motion.lower()}]")).to_have_count(3)
    page.keyboard.press("Control+s")
    project = motion + "-interface"
    page.fill("#dirname", project)
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    data = json.loads((server[0] / project / "diagram.json").read_bytes())
    assert data["blocks"][-1]["controller"] == {"read": list(fields)}


def test_rotational_spring_displays_degrees_and_saves_radians(page, server):
    page.click("[data-type=RotationalSpring]")
    expect(page.locator("[data-param=k] + span")).to_have_text("N·m/rad")
    expect(page.locator("[data-param=phi0] + span")).to_have_text("deg")
    page.fill("[data-param=phi0]", "-22.5")
    page.fill("[data-initial=phi]", "450")
    page.press("[data-initial=phi]", "Enter")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "spring-angles")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    spring, = json.loads(
        (server[0] / "spring-angles/diagram.json").read_bytes())["blocks"]
    assert spring["parameters"]["phi0"] == pytest.approx(-np.pi / 8)
    assert spring["initial"]["phi"] == pytest.approx(5 * np.pi / 2)

    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="spring-angles").click()
    page.click("#submit")
    page.locator("#drawing .block-name").click()
    expect(page.locator("[data-param=phi0]")).to_have_value("-22.5")
    expect(page.locator("[data-initial=phi]")).to_have_value("450")
    page.keyboard.press("f")
    page.fill("#block-query", "-22.5")
    expect(page.locator("#block-results .find-params")
           ).to_contain_text("phi0 = -22.5 deg")


def test_angular_speed_parameters_use_degrees_per_second(page, server):
    page.click("[data-type=AngularVelocitySource]")
    expect(page.locator("[data-param=w0] + span")).to_have_text("deg/s")
    assert float(page.input_value("[data-param=w0]")
                 ) == pytest.approx(np.rad2deg(1))
    page.fill("[data-param=w0]", "-120")
    page.press("[data-param=w0]", "Enter")
    expect(page.locator("#drawing .block-value")).to_have_text("-120 deg/s")
    page.click("[data-type=RotationalFriction]")
    expect(page.locator("[data-param=wSmall] + span")).to_have_text("deg/s")
    page.fill("[data-param=wSmall]", "0.5")
    page.press("[data-param=wSmall]", "Enter")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "angular-speed")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    source, friction = json.loads(
        (server[0] / "angular-speed/diagram.json").read_bytes())["blocks"]
    assert source["parameters"]["w0"] == pytest.approx(np.deg2rad(-120))
    assert friction["parameters"]["wSmall"] == pytest.approx(np.deg2rad(0.5))
    page.keyboard.press("f")
    page.fill("#block-query", "-120")
    expect(page.locator("#block-results .find-params")
           ).to_contain_text("w0 = -120 deg/s")
    page.click("#block-results [data-block-id]")
    expect(page.locator("[data-param=w0]")).to_have_value("-120")
    expect(page.locator("#inspector")).to_contain_text(
        "Controller と計算結果では rad/s")


def test_mechanical_subsystem_domains_stay_distinct(page):
    page.click("[data-type=Mass]")
    page.click("[data-type=Inertia]")
    page.keyboard.press("Control+a")
    page.keyboard.press("g")
    drawing = page.locator("#drawing")
    linear = drawing.locator("[data-pin][data-domain=translational]")
    rotary = drawing.locator("[data-pin][data-domain=rotational]")
    expect(linear).to_have_count(2)
    expect(rotary).to_have_count(2)
    linear.first.drag_to(rotary.first)
    expect(page.locator("#toast")).to_contain_text("並進端子と回転端子は直接接続できません")
    expect(drawing.locator(".wire")).to_have_count(0)

    drawing.locator(".subsystem").dblclick()
    expect(drawing.locator(
        ".wire[data-domain=translational]")).to_have_count(2)
    expect(drawing.locator(".wire[data-domain=rotational]")).to_have_count(2)
    page.click("[data-type=Port]")
    domain = page.locator("[data-port-domain]")
    domain.select_option("translational")
    manual = drawing.locator(".port:has(.body.selected)")
    expect(manual).to_have_attribute("data-domain", "translational")
    domain.select_option("rotational")
    pin = manual.get_attribute("data-id")
    expect(manual).to_have_attribute("data-domain", "rotational")
    page.click("#subsystem-up")
    expect(drawing.locator(f'[data-pin="{pin}"]')
           ).to_have_attribute("data-domain", "rotational")
    page.click("[data-type=Resistor]")
    drawing.locator(
        "[data-pin][data-domain=electrical]").first.drag_to(rotary.first)
    expect(page.locator("#toast")).to_contain_text("電気端子と回転端子は直接接続できません")
    expect(drawing.locator(".wire")).to_have_count(0)


@pytest.mark.parametrize("motion,body,inertia,source,drive,position,speed,effort", [
    ("Translational", "Mass", "m", "ForceSource", "F", "s", "v", "f"),
    ("Rotational", "Inertia", "J", "TorqueSource", "tau0", "phi", "w", "tau"),
])
def test_drive_rigid_body(page, server, place, motion, body, inertia, source, drive, position, speed, effort):
    # A 6 N force (or 6 N·m torque) on a body of mass 2 kg (or inertia 2 kg·m²).
    moving = place(body, 220, 230)
    name = page.input_value("#block-name")
    page.fill(f"[data-param={inertia}]", "2")
    if position == "phi":
        page.fill("[data-initial=phi]", "90")
    page.fill(f"[data-initial={speed}]", "1" if speed == "v" else "90")
    expect(page.locator(f"[data-initial={speed}] + span")
           ).to_have_text("m/s" if speed == "v" else "deg/s")
    page.check(f"[data-read={speed}]")
    drive_block = place(source, 430, 230)
    drive_name = page.input_value("#block-name")
    page.fill(f"[data-param={drive}]", "6")
    page.check(f"[data-write={drive}]")
    fixed = place(motion + "Reference", 490, 420)
    if motion == "Rotational":
        expect(page.locator("#inspector")).to_contain_text("0 deg")
        expect(fixed.locator(".block-value")).to_have_text("0 deg")
    free = place(motion + "FreeEnd", 220, 420)
    for a, source_pin, b in [(moving, "n", drive_block), (drive_block, "n", fixed), (moving, "p", free)]:
        a.locator(
            f"[data-pin={source_pin}]").drag_to(b.locator("[data-pin=p]"))
    expect(page.locator(
        f"#drawing .wire[data-domain={motion.lower()}]")).to_have_count(3)
    page.click("#run")
    page.fill("#dirname", motion)
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    with np.load(server[0] / motion / "result.npz", allow_pickle=False) as result:
        t = result["time"]
        initial_speed = 1 if speed == "v" else np.pi / 2
        np.testing.assert_allclose(
            result[f"{name}_{speed}"], initial_speed + 3 * t)
        start = np.pi / 2 if position == "phi" else 0
        np.testing.assert_allclose(
            result[f"{name}_{position}"], start + initial_speed * t + 1.5 * t**2)
        np.testing.assert_allclose(result[f"{name}_{effort}"], 6)
        np.testing.assert_allclose(result[f"{drive_name}_{drive}"], 6)
