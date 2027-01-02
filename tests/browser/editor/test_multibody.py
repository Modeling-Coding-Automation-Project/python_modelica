"""MultiBody editing, frame connections and waveforms."""

import json

import numpy as np
import pytest

from tests import ROOT
from tests.browser.editor.helpers import switch_language
from tests.browser.helpers import expect, file_command
from tests.browser.viewer.helpers import filter_quantity


def pitch_body_90_degrees(page):
    page.click("#edit-attitude")
    page.select_option("#attitude-mode", "euler")
    page.fill("[data-rotation=pitch]", "90")
    page.click("#attitude-from-initial")
    page.click("#attitude-apply")


def select_quaternion_read(page):
    expect(page.locator(".controller-io [data-read^=q]")).to_have_count(1)
    expect(page.locator(
        ".controller-io tr:has([data-read=q]) th")).to_have_text("クオータニオン q")
    page.check("[data-read=q]")
    expect(page.locator("#drawing .controller-port.read")
           ).to_have_attribute("data-signal", "q")


def test_multibody_categories_and_shape_properties(page, server):
    expect(page.locator("#library-tree > #multibody")).to_contain_text("マルチボディ")
    root = page.locator("#multibody-blocks")
    expect(root.locator("[data-category]")).to_have_text(
        ["駆動源 Sources", "ジョイント Joints", "固定変換 Transforms", "ボディ Body", "接触力 Contact Forces", "センサ Sensors"])
    expect(root.locator(".tile")).to_have_text([
        "力源", "トルク源", "プロペラ力", "ジェット推力", "吸気抵抗", "固定翼力", "並進ジョイント", "回転ジョイント", "円筒ジョイント", "ユニバーサルジョイント",
        "平面ジョイント", "球面ジョイント", "固定並進", "固定回転", "ボディ", "柔軟梁", "固定", "接触力",
        "Magic Formulaタイヤ", "Fialaタイヤ", "Brushタイヤ", "マルチボディセンサ",
    ])
    expect(page.locator("#mechanism-link")
           ).to_have_attribute("href", server[3])
    gravity = page.locator("[data-setting=gravity]")
    expect(gravity).to_have_value("9.80665")
    gravity.fill("-1")
    gravity.press("Enter")
    expect(gravity).to_have_attribute("data-error", "editor.invalid.gravity")
    gravity.fill("1.62")
    page.click("[data-type=Body]")
    expect(gravity).to_have_count(0)
    expect(page.locator("[data-write]")).to_have_count(0)
    expect(page.locator("[data-initial=qw]")).to_have_value("1")
    expect(page.locator("[data-param=shape]")).to_have_value("0")
    expect(page.locator("[data-param=shape] option:checked")
           ).to_have_text("直方体")
    expect(page.locator("#inspector legend").first).to_contain_text("直方体の各辺の長さ")
    expect(page.locator("#inspector")).to_contain_text("接触判定にもこの形状と寸法を使います")
    page.select_option("[data-param=shape]", "1")
    for axis, length in zip("XYZ", [4, 3, 6], strict=True):
        page.fill(f"[data-param=length{axis}]", str(length))
        page.press(f"[data-param=length{axis}]", "Enter")
        expect(page.locator(
            f"[data-param=r_CM_{axis.lower()}]")).to_have_value(f"{length / 2:g}")
    page.fill("[data-param=r_CM_y]", "0.4")
    page.fill("[data-param=I_32]", "-0.01")
    page.fill("[data-initial=z]", "3")
    expect(page.locator(
        "fieldset:has([data-initial=wx]) legend small")).to_have_text("[deg/s]")
    for axis, speed in zip("xyz", ["90", "-45", "180"], strict=True):
        page.fill(f"[data-initial=w{axis}]", speed)
    pitch_body_90_degrees(page)
    select_quaternion_read(page)
    page.fill("#body-color", "#5588aa")
    expect(page.locator("[data-param=green]")).to_have_value("136")
    red = page.locator("[data-param=red]")
    red.fill("256")
    red.press("Enter")
    expect(red).to_have_attribute("data-error", "editor.invalid.rgb")
    red.fill("255")
    red.press("Enter")
    expect(page.locator("#body-color")).to_have_value("#ff88aa")
    switch_language(page, "en")
    expect(page.locator(
        ".controller-io tr:has([data-read=q]) th")).to_have_text("Quaternion q")
    expect(page.locator("[data-initial=wy]")).to_have_value("-45")
    expect(page.locator("#inspector")).to_contain_text(
        "Enter angular velocity in deg/s")
    expect(page.locator("[data-read=q]")).to_be_checked()
    expect(root.locator(".tile")).to_have_text([
        "World Force", "World Torque", "Propeller Force", "Jet Force", "Intake Drag", "Fixed Wing Force", "Prismatic Joint", "Revolute Joint", "Cylindrical Joint",
        "Universal Joint", "Planar Joint", "Spherical Joint", "Fixed Translation", "Fixed Rotation",
        "Body", "Flexible Beam", "Fixed", "Contact Force", "3D Tire (Magic Formula)", "3D Tire (Fiala)", "3D Tire (Brush)",
        "MultiBody Sensor",
    ])
    expect(page.locator("[data-param=shape] option:checked")
           ).to_have_text("Cylinder")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "cylinder")
    page.click("#submit")
    expect(page.locator("#mechanism-link")
           ).to_have_attribute("href", server[3] + "?path=cylinder")
    data = json.loads((server[0] / "cylinder/diagram.json").read_bytes())
    assert data["settings"]["gravity"] == 1.62
    body, = data["blocks"]
    assert body["controller"] == {"read": ["q"]}
    assert body["initial"]["z"] == 3
    np.testing.assert_allclose([body["initial"]["w" + k]
                               for k in "xyz"], [np.pi / 2, -np.pi / 4, np.pi])
    np.testing.assert_allclose([body["initial"]["q" + k] for k in "wxyz"],
                               [np.sqrt(.5), 0, np.sqrt(.5), 0], atol=1e-12)
    p = body["parameters"]
    assert p["shape"] == 1 and p["I_32"] == -0.01
    assert [p["r_CM_" + axis] for axis in "xyz"] == [2, 0.4, 3]
    assert [p[key] for key in ("red", "green", "blue")] == [255, 136, 170]


def test_flexible_beam_properties_and_waveforms(page, place, server):
    page.fill("[data-setting=end_time]", "0.005")
    fixed = place("Fixed", 160, 240)
    page.fill("#search", "ケーブル")
    expect(page.locator("#multibody-blocks .tile")).to_have_text(["柔軟梁"])
    beam = place("FlexibleBeam", 385, 240)
    expect(beam.locator(
        '[data-domain="multibody"][data-pin]')).to_have_count(2)
    expect(page.locator("[data-initial], [data-write]")).to_have_count(0)
    expect(page.locator("[data-param=EI1] + span")).to_have_text("N·m²")
    expect(page.locator("[data-param=massPerLength] + span")
           ).to_have_text("kg/m")
    elements = page.locator("[data-param=elements]")
    elements.fill("2.5")
    elements.press("Enter")
    expect(elements).to_have_attribute(
        "data-error", "editor.invalid.beamElements")
    elements.fill("2")
    curvature = page.locator("[data-param=kappa1]")
    curvature.fill("7")
    curvature.press("Enter")
    expect(curvature).to_have_attribute(
        "data-error", "editor.invalid.beamCurvature")
    curvature.fill("1.5")
    straight_a = page.locator("[data-param=initialStraightA]")
    straight_b = page.locator("[data-param=initialStraightB]")
    expect(straight_a).to_have_value("0")
    straight_a.fill("0.5")
    straight_a.press("Enter")
    expect(straight_a).to_have_attribute(
        "data-error", "editor.invalid.nonnegativeInteger")
    straight_a.fill("1")
    straight_b.fill("1")
    straight_b.press("Enter")
    expect(straight_b).to_have_attribute(
        "data-error", "editor.invalid.beamStraightCount")
    straight_b.fill("0")
    page.select_option("[data-param=tensionOnly]", "1")
    page.fill("[data-param=displayWidth]", "0.08")
    page.fill("[data-param=displayThickness]", "0.01")
    page.fill("#body-color", "#337755")
    expect(page.locator("[data-param=green]")).to_have_value("119")
    page.check("[data-read=arcLength]")
    page.check("[data-read=energy]")
    switch_language(page, "en")
    expect(page.locator(
        "[data-param=tensionOnly] option:checked")).to_have_text("Tension only")
    expect(page.locator(".controller-io")).to_contain_text("Elastic energy")
    switch_language(page, "ja")
    fixed.locator(
        "[data-pin=frame_b]").drag_to(beam.locator("[data-pin=frame_a]"))
    page.click("#run")
    page.fill("#dirname", "flexible-beam")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    expect(page.locator("#mechanism-link")).to_have_attribute("href",
                                                              server[3] + "?path=flexible-beam")
    diagram = json.loads(
        (server[0] / "flexible-beam/diagram.json").read_bytes())
    assert len(diagram["connections"]) == 1
    block = diagram["blocks"][1]
    assert block["controller"] == {"read": ["arcLength", "energy"]}
    params = block["parameters"]
    assert [params[k] for k in ("elements", "kappa1", "tensionOnly", "green")] == [
        2, 1.5, 1, 119]
    assert params["initialStraightA"] == 1 and params["initialStraightB"] == 0
    assert [params["displayWidth"], params["displayThickness"]] == [.08, .01]
    with page.context.expect_page() as opened:
        page.click("#viewer-link")
    viewer = opened.value
    group = viewer.locator('#list [data-block="FlexibleBeam1"]')
    expect(group.locator(".signal")).to_have_count(8)
    expect(viewer.locator(
        '#list [data-block^="FlexibleBeam1.node"]')).to_have_count(3)
    expect(viewer.locator(
        'input[value="FlexibleBeam1.node1_z"]')).to_have_count(1)
    for key, label in [("arcLength", "中心線の長さ [m]"), ("energy", "弾性エネルギー [J]"),
                       ("fz", "端子 A に作用する力 Z [N]"), ("tx", "端子 A に作用するトルク X [N·m]")]:
        row = group.locator(f'.signal:has(input[value="FlexibleBeam1_{key}"])')
        expect(row.locator("small")).to_have_text(label)
    viewer.close()


def test_propeller_force_ports_properties_and_waveforms(page, place, server):
    page.fill("[data-setting=end_time]", "0.01")
    source = place("AngularVelocitySource", 125, 150, rotate=True)
    page.fill("[data-param=w0]", "360")
    reference = place("RotationalReference", 125, 400)
    body = place("Body", 620, 150)
    page.select_option("[data-param=shape]", "1")
    fixed = place("Fixed", 340, 460)
    mount = place("FixedTranslation", 550, 460)
    page.fill("[data-param=offset_z]", "0.2")
    fixed.locator(
        "[data-pin=frame_b]").drag_to(mount.locator("[data-pin=frame_a]"))
    prop = place("PropellerForce", 330, 250)
    expect(prop.locator(
        "[data-pin][data-domain=rotational] .pin-label")).to_have_text(["p", "n"])
    expect(prop.locator(
        "[data-pin][data-domain=multibody] .pin-label")).to_have_text(["B", "A"])
    expect(page.locator("[data-write]")).to_have_count(0)
    expect(page.locator("[data-param^=offset_]")).to_have_count(0)
    expect(page.locator("#inspector")).to_contain_text("固定並進")
    expect(page.locator("[data-param=rho] + span")).to_have_text("kg/m³")
    for key, value in [("CT", "0.2"), ("CQ", "0.02"), ("rho", "1.2"),
                       ("timeConstant", "0.001"), ("delaySteps", "1")]:
        page.fill(f"[data-param={key}]", value)
    for key in ("phi", "w", "tau", "D", "T", "Q"):
        page.check(f"[data-read={key}]")
    for key, other, other_key in [
        ("p", source, "p"), ("n", reference, "p"), ("frame_a",
                                                    mount, "frame_b"), ("frame_b", body, "frame_a"),
    ]:
        prop.locator(
            f"[data-pin={key}]").drag_to(other.locator(f"[data-pin={other_key}]"))
    source.locator("[data-pin=n]").drag_to(reference.locator("[data-pin=p]"))
    page.click("#run")
    page.fill("#dirname", "propeller")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    with np.load(server[0] / "propeller/result.npz", allow_pickle=False) as result:
        np.testing.assert_allclose(result["Body1_z"], .2)
        np.testing.assert_allclose(result["PropellerForce1_D"], 1)
    with page.context.expect_page() as opened:
        page.click("#viewer-link")
    viewer = opened.value
    block = viewer.locator('#list [data-block="PropellerForce1"]')
    diameter = block.locator('.signal:has(input[value="PropellerForce1_D"])')
    expect(diameter.locator("small")).to_have_text("プロペラ直径 [m]")
    expect(diameter).to_have_attribute("title", "PropellerForce1_D  内部物理変数")
    for key, label in [("T", "推力 [N]"), ("Q", "反トルク [N·m]")]:
        row = block.locator(
            f'.signal:has(input[value="PropellerForce1_{key}"])')
        expect(row.locator("small")).to_have_text(label)
        expect(row).to_have_attribute(
            "title", f"PropellerForce1_{key}  マルチボディの運動に関する物理量")
    filter_quantity(viewer, "f")
    expect(block.locator(".signal:visible small")).to_have_text("推力 [N]")
    viewer.close()


def test_fixed_wing_controls_and_air_load_signals(page, place, server):
    page.fill("[data-setting=end_time]", "0.01")
    body = place("Body", 560, 240)
    page.fill("[data-initial=vx]", "10")
    wing = place("FixedWingForce", 290, 240)
    expect(wing.locator("[data-pin=frame_b]")
           ).to_have_attribute("data-domain", "multibody")
    expect(page.locator("[data-param=incidence] + span")).to_have_text("deg")
    expect(page.locator("[data-write]")).to_have_count(1)
    expect(page.locator("[data-write=incidence]")).to_be_visible()
    expect(page.locator("#inspector")).to_contain_text("風速（ワールド座標系）")
    page.fill("[data-param=windX]", "2")
    page.fill("[data-param=incidence]", "5")
    for key in ("speed", "alpha", "lift", "drag", "fx", "fy", "fz"):
        page.check(f"[data-read={key}]")
    wing.locator(
        "[data-pin=frame_b]").drag_to(body.locator("[data-pin=frame_a]"))
    page.click("#run")
    page.fill("#dirname", "wing")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    with np.load(server[0] / "wing/result.npz", allow_pickle=False) as result:
        np.testing.assert_allclose(result["FixedWingForce1_speed"][0], 8)
        np.testing.assert_allclose(
            result["FixedWingForce1_alpha"][0], np.deg2rad(5))
        force = ", ".join(
            f"{result['FixedWingForce1_f' + axis][0]:.4f}" for axis in "xyz")
    with page.context.expect_page() as opened:
        page.click("#viewer-link")
    viewer = opened.value
    group = viewer.locator('#list [data-block="FixedWingForce1"]')
    for key, label in [("alpha", "迎角 [rad]"), ("lift", "揚力 [N]"), ("drag", "抗力 [N]"), ("fz", "空気力 Z [N]")]:
        row = group.locator(
            f'.signal:has(input[value="FixedWingForce1_{key}"])')
        expect(row.locator("small")).to_have_text(label)
    viewer.close()
    page.goto(server[3] + "?path=wing")
    expect(page.locator("#play")).to_be_enabled()
    page.check('#source-list input[value="FixedWingForce1"]')
    expect(page.locator("#pose .vector")).to_have_text(force + " N")


@pytest.mark.parametrize("model", ["MagicFormulaTire3D", "FialaTire3D", "BrushTire3D"])
def test_tire_contact_wrench_in_waveform_viewer(page, place, server, model):
    # Resolve the initial build-up of tire force before the two free bodies separate.
    page.fill("[data-setting=time_step]", "0.00001")
    page.fill("[data-setting=end_time]", "0.001")
    body = place("Body", 530, 230)
    page.fill("[data-initial=z]", "0.48")
    page.fill("[data-initial=vx]", "8")
    page.fill("[data-initial=vy]", "0.4")
    road = place("Body", 130, 390)
    page.fill("[data-param=lengthZ]", "0.2")
    page.press("[data-param=lengthZ]", "Enter")
    tire = place(model, 270, 230)
    if model != "MagicFormulaTire3D":
        for key in ("relaxationX", "relaxationY"):
            page.fill(f"[data-param={key}]", "0.1")
            page.press(f"[data-param={key}]", "Enter")
    tire.locator(
        "[data-pin=frame_a]").drag_to(road.locator("[data-pin=frame_a]"))
    tire.locator(
        "[data-pin=frame_b]").drag_to(body.locator("[data-pin=frame_a]"))
    page.click("#run")
    project = "tire-contact-" + model
    page.fill("#dirname", project)
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    with np.load(server[0] / project / "result.npz", allow_pickle=False) as result:
        np.testing.assert_allclose(result[model + "1_fz"][0], 4000.)
        if model != "MagicFormulaTire3D":
            for axis in "xy":
                force = result[model + "1_f" + axis]
                assert force[0] == 0. and force[1] < 0.
    with page.context.expect_page() as opened:
        page.click("#viewer-link")
    viewer = opened.value
    group = viewer.locator(f'#list [data-block="{model}1"]')
    for key, label in [
        ("fx", "前後力 [N]"), ("fy", "横力 [N]"), ("fz", "垂直力 [N]"),
        ("mx", "転倒モーメント [N·m]"), ("my", "車軸まわりのモーメント [N·m]"),
        ("mz", "セルフアライニングトルク [N·m]"), ("slip",
                                       "縦スリップ率"), ("alpha", "スリップ角 [rad]"),
    ]:
        expect(group.locator(
            f'.signal:has(input[value="{model}1_{key}"]) small')).to_have_text(label)
    viewer.close()


def test_joint_transform_and_contact_fields(page, server):
    # Every new symbol exposes its own pair of frame ports and editable inputs.
    for kind, initial in [
        ("Cylindrical", "s v phi w"), ("Universal", "phi1 w1 phi2 w2"),
        ("Planar", "s1 v1 s2 v2 phi w"), ("Spherical", "qw qx qy qz wx wy wz"),
        ("FixedTranslation", ""), ("FixedRotation", ""), ("ContactForce", ""),
    ]:
        page.click(f"[data-type={kind}]")
        expect(page.locator("#inspector .preview .pin")).to_have_count(2)
        expect(page.locator("#inspector [data-write]")).to_have_count(0)
        expect(page.locator("#inspector [data-initial]")
               ).to_have_count(len(initial.split()))
        for field in initial.split():
            expect(page.locator(
                f"[data-initial={field}]")).to_have_value("1" if field == "qw" else "0")
            if not field.startswith("q"):
                expect(page.locator(f"[data-read={field}]")).to_have_count(1)
            if field.startswith("phi"):
                expect(page.locator(
                    f"[data-initial={field}] + span")).to_have_text("deg")
                page.fill(f"[data-initial={field}]",
                          "-30" if field == "phi2" else "45")
            if field.startswith("w") and kind != "Spherical":
                expect(page.locator(
                    f"[data-initial={field}] + span")).to_have_text("deg/s")
                page.fill(f"[data-initial={field}]",
                          "-90" if field == "w2" else "60")
        if kind == "Universal":
            page.fill("[data-param=n2z]", "0.3")
        if kind == "Spherical":
            expect(page.locator(
                "fieldset:has([data-initial=wz]) legend small")).to_have_text("[deg/s]")
            page.fill("[data-initial=wz]", "-180")
            expect(page.locator("#edit-attitude")).to_have_count(0)
            expect(page.locator("[data-initial=qy]")).to_be_editable()
            select_quaternion_read(page)
        if kind == "FixedRotation":
            expect(page.locator("[data-param=angle] + span")
                   ).to_have_text("deg")
            page.fill("[data-param=angle]", "90")
            page.press("[data-param=angle]", "Enter")
            expect(page.locator("#drawing .block-value").last).to_have_text("90 deg")
    # Either terminal accepts any body geometry. Only the contact law is editable here.
    contact = page.locator("#drawing .block").last
    expect(contact.locator(".pin-label")).to_have_text(["A", "B"])
    for pin in ("frame_a", "frame_b"):
        expect(contact.locator(
            f"[data-pin={pin}] title")).to_contain_text(f"ContactForce1.{pin}")
    for field in ("gap", "fn", "ft", "fx", "fy", "fz"):
        expect(page.locator(f"[data-read={field}]")).to_have_count(1)
    expect(page.locator("#inspector")).to_contain_text("各ボディの形状と寸法")
    expect(page.locator("#inspector")).to_contain_text("XY 平面")
    expect(page.locator("#inspector")).to_contain_text("法線力だけが働きます")
    expect(page.locator("#inspector")).to_contain_text(
        "A と B の接続を入れ替えると符号が反転します")
    expect(page.locator("#inspector [data-param]")).to_have_count(8)
    expect(page.locator("[data-param=mu]")).to_have_value("0.4")
    expect(page.locator("[data-param=v_static] + span")).to_have_text("m/s")
    expect(page.locator("[data-param=viscous] + span")).to_have_text("N·s/m")
    expect(page.locator("#inspector")).to_contain_text("最大静止摩擦係数")
    expect(page.locator("#inspector")).to_contain_text("ストライベック摩擦の増分係数")
    switch_language(page, "en")
    expect(page.locator("#inspector")).to_contain_text(
        "Static friction speed threshold")
    expect(page.locator("#inspector")).to_contain_text(
        "Stribeck friction increment")
    expect(page.locator("#inspector")).to_contain_text(
        "Viscous friction coefficient")
    switch_language(page, "ja")
    for key in ("v_static", "mu_static", "mu_stribeck", "viscous"):
        field = page.locator(f"[data-param={key}]")
        field.fill("-0.001")
        field.press("Enter")
        expect(field).to_have_attribute(
            "data-error", "editor.invalid.nonnegative")
        field.fill("0")
    stiffness = page.locator("[data-param=k]")
    stiffness.fill("-1")
    stiffness.press("Enter")
    expect(stiffness).to_have_attribute(
        "data-error", "editor.invalid.positive")
    parameters = {"k": 2500, "c": 15, "mu": 0.2, "v_small": 0.05,
                  "v_static": 0.002, "mu_static": 0.35, "mu_stribeck": .1, "viscous": 2}
    for key, value in parameters.items():
        page.fill(f"[data-param={key}]", str(value))
    read = ["fn", "fx", "fy", "fz"]
    for field in read:
        page.check(f"[data-read={field}]")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "joint_fields")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    diagram = json.loads(
        (server[0] / "joint_fields/diagram.json").read_bytes())
    by_type = {b["type"]: b for b in diagram["blocks"]}
    for kind in ("Cylindrical", "Planar"):
        np.testing.assert_allclose(by_type[kind]["initial"]["phi"], np.pi / 4)
        np.testing.assert_allclose(by_type[kind]["initial"]["w"], np.pi / 3)
    angles = by_type["Universal"]["initial"]
    np.testing.assert_allclose([angles["phi1"], angles["phi2"]], [
                               np.pi / 4, -np.pi / 6])
    np.testing.assert_allclose([angles["w1"], angles["w2"]], [
                               np.pi / 3, -np.pi / 2])
    assert by_type["Universal"]["parameters"]["n2z"] == 0.3
    assert by_type["Spherical"]["controller"] == {"read": ["q"]}
    np.testing.assert_allclose(by_type["Spherical"]["initial"]["wz"], -np.pi)
    np.testing.assert_allclose(
        by_type["FixedRotation"]["parameters"]["angle"], np.pi / 2)
    assert by_type["ContactForce"]["controller"]["read"] == read
    assert by_type["ContactForce"]["parameters"] == parameters


def test_joint_spring_and_damper_coefficients(page, server):
    linear_rotation = dict(k_s=30, d_s=1, k_phi=2, d_phi=0.1)
    coefficients = {
        "Prismatic": dict(k=20, d=3),
        "Cylindrical": linear_rotation,
        "Universal": dict(k1=2, d1=0.1, k2=3, d2=0.2),
        "Planar": linear_rotation,
        "Spherical": dict(k=5, d=0.1),
        "Revolute": dict(k=1, d=0.05),
    }
    for kind, values in coefficients.items():
        page.click(f"[data-type={kind}]")
        expect(page.locator("#inspector")).to_contain_text("バネとダンパー")
        for key, value in values.items():
            field = page.locator(f"[data-param={key}]")
            expect(field).to_have_value("0")
            if kind == "Revolute":
                field.fill("-1")
                field.press("Enter")
                expect(field).to_have_attribute(
                    "data-error", "editor.invalid.nonnegative")
            field.fill(str(value))
            field.press("Enter")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "joint_coefficients")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    diagram = json.loads(
        (server[0] / "joint_coefficients/diagram.json").read_bytes())
    by_type = {b["type"]: b["parameters"] for b in diagram["blocks"]}
    for kind, values in coefficients.items():
        assert values.items() <= by_type[kind].items()


def test_body_sphere_diameters_and_symbol_round_trip(page):
    page.click("[data-type=Body]")
    symbol = page.locator("#drawing .block .symbol")
    box = symbol.get_attribute("d")
    shape = page.locator("[data-param=shape]")
    shape.select_option(label="球")
    expect(shape).to_have_value("2")
    expect(page.locator("#inspector legend").first).to_contain_text("直径 X・Y・Z")
    expect(page.locator("#inspector")).to_contain_text("楕円体")
    sphere = symbol.get_attribute("d")
    assert sphere != box
    diameters = {"X": 1.5, "Y": 2, "Z": 0.8}
    for axis, diameter in diameters.items():
        field = page.locator(f"[data-param=length{axis}]")
        field.fill(str(diameter))
        field.press("Enter")
        expect(page.locator(
            f"[data-param=r_CM_{axis.lower()}]")).to_have_value(f"{diameter / 2:g}")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "sphere-diameters")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    file_command(page, "close")
    page.keyboard.press("Control+o")
    page.locator("#folders button", has_text="sphere-diameters").click()
    page.click("#submit")
    expect(symbol).to_have_attribute("d", sphere)
    page.locator("#drawing .block-name").click()
    switch_language(page, "en")
    expect(shape.locator("option:checked")).to_have_text("Sphere")
    for axis, diameter in diameters.items():
        expect(page.locator(
            f"[data-param=length{axis}]")).to_have_value(str(diameter))


def test_fixed_frame_holds_body_initial_pose_in_mechanism_preview(page, place, server):
    fixed = place("Fixed", 180, 230)
    expect(fixed.locator(".block-name")).to_have_text("Fixed1")
    expect(fixed.locator("[data-pin]")).to_have_count(1)
    expect(page.locator(
        "[data-initial], [data-param], [data-read], [data-write]")).to_have_count(0)
    expect(page.locator("#inspector")).to_contain_text("ワールドの原点 (0, 0, 0)")
    body = place("Body", 500, 230)
    page.fill("[data-initial=z]", "9")
    pitch_body_90_degrees(page)
    fixed.locator(
        "[data-pin=frame_b]").drag_to(body.locator("[data-pin=frame_a]"))
    expect(page.locator(
        "#drawing .wire[data-domain=multibody]")).to_have_count(1)
    fixed.locator(".block-name").click()
    expect(page.locator("#inspector")).to_contain_text("固定するボディ")
    expect(page.locator("#inspector")).to_contain_text("Body1")
    expect(page.locator("[data-param], .controller-io")).to_have_count(0)
    page.keyboard.press("Control+z")
    expect(page.locator("#inspector")).to_contain_text("ワールドの原点 (0, 0, 0)")
    page.keyboard.press("Control+y")
    expect(page.locator("#inspector")).to_contain_text("固定するボディ")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "fixed-preview")
    page.click("#submit")
    expect(page.locator("#mechanism-link")).to_have_attribute("href",
                                                              server[3] + "?path=fixed-preview")
    data = json.loads((server[0] / "fixed-preview/diagram.json").read_bytes())
    assert next(b for b in data["blocks"] if b["type"] == "Fixed")[
        "parameters"] == {}
    with page.context.expect_page() as opened:
        page.click("#mechanism-link")
    viewer = opened.value
    expect(viewer.locator("#pose .position")).to_have_text(
        "0.0000, 0.0000, 9.0000 m")
    expect(viewer.locator("#pose .quaternion")).to_have_text(
        "0.7071, 0.0000, 0.7071, 0.0000")
    viewer.close()


def test_fixed_body_through_subsystem_port_and_search(page, place):
    fixed = place("Fixed", 150, 250)
    body = place("Body", 470, 250)
    page.fill("[data-initial=x]", "-13")
    fixed.locator(
        "[data-pin=frame_b]").drag_to(body.locator("[data-pin=frame_a]"))
    force = place("WorldForce", 470, 420)
    force.locator(".block-name").click()
    body.locator(".block-name").click(modifiers=["Shift"])
    page.keyboard.press("g")
    fixed.locator(".block-name").click()
    expect(page.locator("#inspector")).to_contain_text("Subsystem1.Body1")
    page.keyboard.press("f")
    page.fill("#block-query", "-13")
    expect(page.locator("#block-results [data-block-id]")).to_have_count(0)
    page.fill("#block-query", "Fixed1")
    expect(page.locator(
        "#block-results [data-block-id]")).to_contain_text("Fixed1")
    expect(page.locator("#block-results .find-params")).to_have_text("—")


def test_multibody_prismatic_drive_and_quaternion_plot(page, place, server):
    page.fill("[data-setting=end_time]", "0.1")
    joint = place("Prismatic", 180, 230)
    expect(page.locator("[data-param=nx]")).to_have_value("1")
    page.fill("[data-param=offset_z]", "2")
    body = place("Body", 500, 230)
    page.fill("[data-param=m]", "2")
    drive = place("WorldForce", 180, 430)
    page.fill("[data-param=fx]", "6")
    page.check("[data-write=fx]")
    end = body.locator("[data-pin=frame_a]")
    joint.locator("[data-pin=frame_b]").drag_to(end)
    drive.locator("[data-pin=frame_b]").drag_to(end)
    expect(page.locator(
        "#drawing .wire[data-domain=multibody]")).to_have_count(2)
    page.click("#run")
    page.fill("#dirname", "slide")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    with np.load(server[0] / "slide/result.npz", allow_pickle=False) as result:
        np.testing.assert_allclose(result["WorldForce1_fx"], 6)
        np.testing.assert_allclose(result["Body1_x"], 1.5 * result["time"]**2)
        np.testing.assert_allclose(result["Body1_z"], 2)
        np.testing.assert_allclose(result["Body1_qw"], 1)
    with page.context.expect_page() as opened:
        page.click("#viewer-link")
    viewer = opened.value
    filter_quantity(viewer, "quaternion")
    expect(viewer.locator("#list .signal:visible")).to_have_count(1)
    viewer.check('#list input[value="Body1_q"]')
    expect(viewer.locator(".plot-card")).to_have_count(1)
    expect(viewer.locator(".legend button span")).to_have_text(
        [f"Body1.q{k}" for k in "wxyz"])
    viewer.close()


def test_multibody_frame_rejects_scalar_rotational_terminal(page, place):
    inertia = place("Inertia", 460, 230)
    torque = place("WorldTorque", 180, 230)
    torque.locator(
        "[data-pin=frame_b]").drag_to(inertia.locator("[data-pin=p]"))
    expect(page.locator("#toast")).to_contain_text("直接接続できません")
    expect(page.locator("#drawing .wire")).to_have_count(0)


def test_contact_force_uses_body_geometry_edited_after_wiring(page, place, server):
    page.fill("[data-setting=end_time]", "0.001")
    left = place("Body", 150, 230)
    right = place("Body", 600, 230)
    page.fill("[data-initial=x]", "1.24")
    contact = place("ContactForce", 370, 230)
    page.fill("[data-param=k]", "1000")
    for body, pin in [(left, "frame_a"), (right, "frame_b")]:
        contact.locator(
            f"[data-pin={pin}]").drag_to(body.locator("[data-pin=frame_a]"))
    expect(page.locator(
        "#drawing .wire[data-domain=multibody]")).to_have_count(2)

    left.locator(".block-name").click()
    page.select_option("[data-param=shape]", label="球")
    page.fill("[data-param=lengthX]", "1.25")
    page.click("#run")
    page.fill("#dirname", "body-contact")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    with np.load(server[0] / "body-contact/result.npz", allow_pickle=False) as result:
        # The ellipsoid reaches x = 1.25 m and overlaps the box by 0.01 m.
        np.testing.assert_allclose(result["ContactForce1_gap"][0], -0.01)
        np.testing.assert_allclose(result["ContactForce1_fn"][0], 10)
        np.testing.assert_allclose(result["ContactForce1_fx"][0], -10)


def test_drop_example_with_rk45_and_contact_plots(page, server):
    page.set_input_files("#import-input", ROOT /
                         "documents/guides/contact.json")
    expect(page.locator("#drawing .block")).to_have_count(3)
    expect(page.locator("[data-setting=solver_type]")
           ).to_have_value("variable")
    expect(page.locator("[data-setting=solver]")).to_have_value("rk45")
    page.click("#run")
    page.fill("#dirname", "drop")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=20000)
    with np.load(server[0] / "drop/result.npz", allow_pickle=False) as result:
        gap = result["Contact_gap"]
        np.testing.assert_allclose(gap, result["Ball_z"], atol=1e-10)
        hit = np.flatnonzero(gap < 0)[0]
        assert abs(result["time"][hit] - np.sqrt(.2 / 9.80665)) < .001
        np.testing.assert_allclose(gap[hit:].max(), .025459, atol=1e-5)
        np.testing.assert_allclose(
            result["Contact_fn"][-1], 9.80665, atol=1e-4)
        np.testing.assert_allclose(result["Contact_ft"], 0)
        np.testing.assert_allclose(result["Contact_fz"], result["Contact_fn"])
    with page.context.expect_page() as opened:
        page.click("#viewer-link")
    viewer = opened.value
    viewer.get_by_label("Contact.fn 法線力").check()
    expect(viewer.locator(".legend")).to_have_text("Contact.fn")
    expect(viewer.get_by_label("Contact.gap 最小隙間")).to_be_visible()
    filter_quantity(viewer, "f")
    expect(viewer.locator("#list .signal:visible small")).to_have_text([
        "法線力 [N]", "接線力の大きさ [N]", "A 側の接触力 X [N]", "A 側の接触力 Y [N]", "A 側の接触力 Z [N]",
    ])
    viewer.get_by_label("Contact.fn 法線力").uncheck()
    viewer.click("#stack")
    viewer.get_by_label("Contact.fx A 側の接触力 X").check()
    expect(viewer.locator(".plot-heading h3")).to_have_text("A 側の接触力 X [N]")
    viewer.get_by_label("Contact.fz A 側の接触力 Z").check()
    expect(viewer.locator(".plot-heading h3")).to_have_text("力 [N]")
    switch_language(viewer, "en")
    expect(viewer.get_by_label(
        "Contact.ft Tangential force magnitude")).to_be_visible()
    expect(viewer.get_by_label("Contact.fy Y force on A")).to_be_visible()
    viewer.close()
