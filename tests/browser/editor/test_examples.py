"""Example gallery, diagram insertion and the bundled examples."""

import json
from textwrap import indent

import numpy as np
import pytest

from src.python_modelica.blocks.electrical import physical_blocks
from src.python_modelica.editor import Editor
from src.python_modelica.libraries import read_diagrams
from src.python_modelica.meshes import mesh_blocks
from src.python_modelica.projects import ProjectStore
from src.python_modelica.simulations.settings import DEFAULT_SETTINGS
from tests import ROOT
from tests.browser.editor.helpers import MODULE
from tests.browser.helpers import choose_example, example_card, expect, file_command


def test_example_dialog_shows_thumbnails_in_the_editor(page):
    roots = page.locator("#library-tree > [data-category]")
    assert roots.evaluate_all("rows => rows.map(row => row.dataset.category)") == [
        "Electrical", "ThreePhase", "Thermal", "Mechanics", "MultiBody", "IsothermalLiquid", "ThermalLiquid",
        "TwoPhaseFluid", "Gas", "Blocks"]
    page.get_by_role("button", name="Example", exact=True).click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    expect(dialog).to_have_accessible_name("例を選択")
    assert page.context.pages == [page]
    expect(page.locator("#menu")).to_be_hidden()
    expect(dialog.get_by_role("tablist").get_by_role("tab")).to_have_text(
        ["電気", "三相交流", "熱", "並進運動", "回転運動", "マルチボディ", "等温液体", "熱液体", "二相流体", "気体"])
    expect(dialog.get_by_role("tab", selected=True)
           ).to_have_accessible_name("電気")
    expect(dialog.get_by_role("tabpanel")).to_have_accessible_name("電気")
    expect(dialog.locator(".electrical-examples strong")).to_have_text(
        ["交流電源の直列RLC回路", "昇圧コンバータ", "三相電圧形インバータ", "LLC共振コンバータ", "サイリスタによるAC-DC変換",
         "ステッピングモーターの制御", "96セルバッテリーパック"])
    expect(dialog.locator(".threePhase-examples strong")).to_have_text(
        ["PMSMの回転数制御", "BLDC 速度制御", "誘導電動機の回転数制御",
         "三相マトリックスコンバータ", "IEEE 39 母線システム", "電車の走行制御"])
    expect(dialog.locator(".thermal-examples strong")
           ).to_have_text(["物体の冷却", "ヒートシンク"])
    expect(dialog.locator(".rotational-examples strong")).to_have_text(
        ["回転軸のねじり振動", "コラム式電動パワーステアリング（EPS）", "トルクコンバータ", "トルセンフルタイム四輪駆動"])
    expect(dialog.locator(".isothermalLiquid-examples strong")).to_have_text(
        ["油圧リフト", "油圧ブレーキ", "油圧ショベルによる掘削"])
    expect(dialog.locator(".thermalLiquid-examples strong")
           ).to_have_text(["温水によるタンクの加熱", "遠心力ガバナー"])
    expect(dialog.locator(".twoPhaseFluid-examples strong")
           ).to_have_text(["水の加熱と蒸発", "地中熱源ヒートポンプ", "火力発電"])
    expect(dialog.locator(".gas-examples strong")).to_have_text(["EVの熱管理"])
    expect(dialog.locator(".multibody-examples strong")).to_have_text(
        ["直方体の落下と衝突", "二重振子", "四節リンク", "マルチコプターの制御", "戦闘機の飛行制御",
         "四輪ハイブリッド車 スキッドパッド", "四輪ハイブリッド車　ニュルブルクリンク", "回転型倒立振子", "人型ロボットの歩行",
         "ピック&プレース", "鉄球クレーン", "エレベーター"])
    expect(dialog.locator(".example-nav, [data-slide]")).to_have_count(0)
    for name, title, count in [
        ("rlc", "交流電源の直列RLC回路", 5), ("boost", "昇圧コンバータ", 8),
        ("three_phase_inverter", "三相電圧形インバータ", 27),
        ("llc", "LLC共振コンバータ", 22),
        ("thyristor_ac_dc", "サイリスタによるAC-DC変換", 15),
        ("stepper_motor_control", "ステッピングモーターの制御", 7),
        ("battery_pack", "96セルバッテリーパック", 3),
        ("pmsm_speed_control", "PMSMの回転数制御", 10),
        ("bldc_speed_control", "BLDC 速度制御", 18),
        ("induction_motor_speed_control", "誘導電動機の回転数制御", 10),
        ("three_phase_matrix_converter", "三相マトリックスコンバータ", 36),
        ("ieee_39_bus", "IEEE 39 母線システム", 75),
        ("train", "電車の走行制御", None),
        ("cooling", "物体の冷却", 4), ("heatsink", "ヒートシンク", 8),
        ("mass_spring", "質量とバネの振動", 5), ("torsional_spring", "回転軸のねじり振動", 5),
        ("eps", "コラム式電動パワーステアリング（EPS）", 31),
        ("torque_converter", "トルクコンバータ", 15),
        ("torsen_4wd", "トルセンフルタイム四輪駆動", 14),
        ("box_drop", "直方体の落下と衝突", None), ("double_pendulum", "二重振子", None),
        ("four_bar", "四節リンク", None), ("multicopter", "マルチコプターの制御", None),
        ("fighter", "戦闘機の飛行制御", None), ("hybrid_car", "四輪ハイブリッド車 スキッドパッド", None),
        ("nurburgring", "四輪ハイブリッド車　ニュルブルクリンク", None),
        ("rotary_inverted_pendulum", "回転型倒立振子",
         None), ("humanoid_walking", "人型ロボットの歩行", None),
        ("pick_and_place", "ピック&プレース", None), ("flexible_beam", "鉄球クレーン", None),
        ("elevator", "エレベーター", None),
        ("hydraulic_lift", "油圧リフト", 18), ("hydraulic_brake", "油圧ブレーキ", 12),
        ("excavator", "油圧ショベルによる掘削", None),
        ("liquid_warming", "温水によるタンクの加熱",
         4), ("centrifugal_governor", "遠心力ガバナー", None),
        ("water_boiling", "水の加熱と蒸発", 4), ("ground_source_heat_pump", "地中熱源ヒートポンプ", 12),
        ("thermal_power", "火力発電", 21),
        ("ev_thermal_management", "EVの熱管理", 9),
    ]:
        card = example_card(page, name)
        expect(card).to_have_text(title, use_inner_text=True)
        if count is None:
            expect(card.locator("svg")).to_have_count(0)
            image = card.locator("img")
            expect(image).to_have_attribute(
                "src", f"/static/examples/{name}.png")
            image.evaluate("img => img.decode()")
            assert image.evaluate(
                "img => img.naturalWidth >= img.clientWidth && img.naturalHeight >= img.clientHeight")
        else:
            expect(card.locator("svg .block")).to_have_count(count)
        size = card.bounding_box()
        assert size["width"] / size["height"] == pytest.approx(4 / 3, rel=0.01)
    thyristor = page.locator("#dialog [data-example=thyristor_ac_dc]")
    expect(thyristor).to_have_attribute("title", "サイリスタによるAC-DC変換")
    dialog.locator("#examples-lang-toggle").click()
    dialog.locator("[data-lang=en]").click()
    expect(thyristor).to_have_attribute("title", "Thyristor AC-DC Converter")
    expect(page.locator("#dialog-title")).to_have_text("Choose an example")
    expect(dialog.get_by_role("tab", selected=True)
           ).to_have_accessible_name("Gas")
    expect(page.locator("#examples strong")).to_have_text([
        "AC Series RLC Circuit", "Boost Converter", "Three-Phase Voltage Source Inverter", "LLC Resonant Converter",
        "Thyristor AC-DC Converter", "Stepper Motor Control", "96-Cell Battery Pack",
        "PMSM Speed Control", "BLDC Speed Control", "Induction Motor Speed Control",
        "Three-Phase Matrix Converter", "IEEE 39-Bus System", "Train Running Control", "Cooling an Object", "Heat Sink",
        "Mass–Spring Oscillator", "Torsional Oscillator", "Column-Type Electric Power Steering (EPS)", "Torque Converter",
        "Torsen Full-Time Four-Wheel Drive",
        "Box Drop and Impact", "Double Pendulum", "Four-Bar Linkage", "Multicopter Control", "Fighter Flight Control",
        "Four-Wheel Hybrid Car on a Skidpad", "Four-Wheel Hybrid Car – Nürburgring",
        "Rotary Inverted Pendulum", "Humanoid Walking", "Pick and Place", "Wrecking ball", "Elevator",
        "Hydraulic Lift", "Hydraulic Brake", "Excavator Digging",
        "Warming a Tank with Hot Water",
        "Centrifugal governor", "Boiling Water into Steam", "Ground Source Heat Pump", "Thermal Power Generation",
        "EV Thermal Management",
    ])
    page.keyboard.press("Escape")
    expect(page.locator("#dialog")).to_be_hidden()
    expect(page.locator("#canvas .block")).to_have_count(0)
    expect(page.locator("[data-setting=end_time]")).to_have_value("1")
    expect(page.locator("[data-action=examples]")).to_be_focused()


@pytest.mark.parametrize("width", [1280, 414])
def test_example_tabs_select_one_domain_with_keyboard(page, width):
    page.set_viewport_size({"width": width, "height": 740})
    page.click("[data-action=examples]")
    dialog = page.locator("#dialog")
    dialog.get_by_role("tab", name="電気").focus()
    for key, name, count in [
        ("ArrowRight", "三相交流", 6),
        ("End", "気体", 1),
        ("ArrowLeft", "二相流体", 3),
        ("ArrowLeft", "熱液体", 2),
        ("Home", "電気", 7),
        ("ArrowLeft", "気体", 1),
        ("ArrowRight", "電気", 7),
    ]:
        page.keyboard.press(key)
        active = dialog.get_by_role("tab", selected=True)
        expect(active).to_be_focused()
        expect(active).to_be_in_viewport(ratio=0.99)
        expect(active).to_have_accessible_name(name)
        expect(dialog.get_by_role("tabpanel")).to_have_accessible_name(name)
        expect(dialog.locator(".example-card:visible")).to_have_count(count)
    page.keyboard.press("Tab")
    expect(dialog.locator("[data-example=rlc]")).to_be_focused()


@pytest.mark.parametrize("width", [1600, 1280, 1024])
def test_example_grid_wraps_after_every_fifth_card(page, width):
    page.set_viewport_size({"width": width, "height": 800})
    # With 13 cards the third row must start in the same column as the first two.
    page.evaluate("""async () => {
        const {config} = await import('/static/build/model.js');
        for (const example of Object.values(config.examples)) {
            if (example.domain === 'threePhase') example.domain = 'electrical';
        }
    }""")
    page.click("[data-action=examples]")
    expect(page.get_by_role("tab", name="三相交流")).to_have_count(0)
    cards = page.locator("#examples .example-card:visible")
    expect(cards).to_have_count(13)
    boxes = [card.bounding_box() for card in cards.all()]
    for i, box in enumerate(boxes):
        row, column = divmod(i, 5)
        assert box["x"] == pytest.approx(boxes[column]["x"], abs=1)
        assert box["y"] == pytest.approx(boxes[5 * row]["y"], abs=1)
        if column:
            assert box["x"] >= boxes[i - 1]["x"] + boxes[i - 1]["width"]
        if row:
            assert box["y"] >= boxes[i - 5]["y"] + boxes[i - 5]["height"]


@pytest.mark.parametrize("width", [1280, 414])
def test_example_grid_scrolls_vertically_below_the_tabs(page, width):
    page.set_viewport_size({"width": width, "height": 580})
    # Give one tab enough rows to overflow both narrow and wide viewports.
    page.evaluate("""async () => {
        const {config} = await import('/static/build/model.js');
        for (const example of Object.values(config.examples)) {
            if (example.domain !== 'multibody') example.domain = 'electrical';
        }
    }""")
    page.click("[data-action=examples]")
    panels = page.locator("#example-panels")
    cards = panels.locator(".example-card:visible")
    expect(cards.first).to_be_in_viewport(ratio=0.99)
    expect(cards.last).not_to_be_in_viewport()
    cards.first.hover()
    page.mouse.wheel(0, panels.evaluate("el => el.scrollHeight"))
    expect(cards.last).to_be_in_viewport(ratio=0.99)
    expect(page.locator("#dialog-title")).to_be_in_viewport(ratio=0.99)
    expect(page.locator("#example-search")).to_be_in_viewport(ratio=0.99)
    expect(page.get_by_role("tab", name="電気")).to_be_in_viewport(ratio=0.99)
    assert panels.evaluate(
        "el => el.scrollTop > 0 && el.scrollWidth === el.clientWidth")
    page.get_by_role("tab", name="マルチボディ").click()
    expect(cards.first).to_have_attribute("data-example", "box_drop")
    expect(cards.first).to_be_in_viewport(ratio=0.99)
    expect(cards).to_have_count(12)
    page.click("#cancel-x")
    expect(page.locator("#dialog")).to_be_hidden()
    expect(page.locator("#canvas .block")).to_have_count(0)


def test_example_search_uses_only_titles_in_the_current_language(page):
    page.click("[data-action=examples]")
    dialog = page.locator("#dialog")
    search = dialog.get_by_role("searchbox")
    headings = dialog.locator("h3:visible")
    titles = dialog.locator(".example-card:visible strong")
    dialog.get_by_role("tab", name="マルチボディ").click()
    expect(search).to_have_accessible_name("例のタイトルを検索")
    search.fill("スキッドパッド")
    expect(titles).to_have_text(["四輪ハイブリッド車 スキッドパッド"])
    search.fill("ニュルブルクリンク")
    expect(titles).to_have_text(["四輪ハイブリッド車　ニュルブルクリンク"])
    search.fill("ピック&プレース")
    expect(titles).to_have_text(["ピック&プレース"])
    search.fill("鉄球クレーン")
    expect(titles).to_have_text(["鉄球クレーン"])
    search.fill("エレベーター")
    expect(titles).to_have_text(["エレベーター"])
    search.fill("振動")
    expect(dialog.get_by_role("tablist")).to_be_hidden()
    expect(headings).to_have_text(["並進運動", "回転運動"])
    expect(titles).to_have_text(["質量とバネの振動", "回転軸のねじり振動"])
    search.fill("熱")
    expect(headings).to_have_text(["熱液体", "二相流体", "気体"])
    expect(titles).to_have_text(
        ["温水によるタンクの加熱", "水の加熱と蒸発", "地中熱源ヒートポンプ", "EVの熱管理"])
    for query in ["熱液体", "Mass1", "  hEaT  "]:
        search.fill(query)
        expect(headings).to_have_count(0)
        expect(titles).to_have_count(0)
        expect(dialog.get_by_role("status")).to_have_text("該当する例がありません。")

    dialog.locator("#examples-lang-toggle").click()
    dialog.locator("[data-lang=en]").click()
    expect(search).to_have_accessible_name("Search example titles")
    expect(headings).to_have_text(["Thermal", "Two-Phase Fluid"])
    expect(titles).to_have_text(["Heat Sink", "Ground Source Heat Pump"])
    expect(dialog.get_by_role("status")).to_be_hidden()
    search.fill("wrecking")
    expect(titles).to_have_text(["Wrecking ball"])
    search.fill("elevator")
    expect(titles).to_have_text(["Elevator"])
    search.fill("mass-spring")
    expect(titles).to_have_text(["Mass–Spring Oscillator"])
    search.fill("speed control")
    expect(headings).to_have_text(["Three-Phase AC"])
    expect(titles).to_have_text(
        ["PMSM Speed Control", "BLDC Speed Control", "Induction Motor Speed Control"])
    search.fill("governor")
    expect(headings).to_have_text(["Thermal Liquid"])
    expect(titles).to_have_text(["Centrifugal governor"])
    search.fill("power generation")
    expect(headings).to_have_text(["Two-Phase Fluid"])
    expect(titles).to_have_text(["Thermal Power Generation"])
    search.fill("thermal")
    expect(headings).to_have_text(["Two-Phase Fluid", "Gas"])
    expect(titles).to_have_text(
        ["Thermal Power Generation", "EV Thermal Management"])
    search.fill("ヒートシンク")
    expect(headings).to_have_count(0)
    expect(dialog.get_by_role("status")).to_have_text("No matching examples.")
    search.clear()
    expect(dialog.get_by_role("tab", selected=True)
           ).to_have_accessible_name("MultiBody")
    expect(titles).to_have_count(12)
    expect(titles.first).to_have_text("Box Drop and Impact")
    search.fill("cool")
    expect(headings).to_have_text(["Thermal"])
    titles.click()
    expect(page.locator("#drawing .block")).to_have_count(4)
    expect(page.locator(
        "#drawing .wire[data-domain=thermal]")).to_have_count(3)
    expect(page.locator("[data-setting=end_time]")).to_have_value("60")
    page.click("[data-action=examples]")
    expect(search).to_have_value("")
    expect(dialog.get_by_role("tab", selected=True)
           ).to_have_accessible_name("Electrical")
    expect(titles).to_have_count(7)


def test_example_search_scrolls_across_domains_and_resets_on_input(page):
    page.set_viewport_size({"width": 414, "height": 740})
    page.click("[data-action=examples]")
    search = page.locator("#example-search")
    panels = page.locator("#example-panels")
    search.fill("の")
    titles = panels.locator(".example-card:visible strong")
    expect(titles.first).to_have_text("交流電源の直列RLC回路")
    expect(titles.last).not_to_be_in_viewport()
    titles.first.hover()
    page.mouse.wheel(0, panels.evaluate("el => el.scrollHeight"))
    expect(titles.last).to_be_in_viewport(ratio=0.99)
    expect(search).to_be_in_viewport(ratio=0.99)
    search.fill("制御")
    expect(titles.first).to_have_text("ステッピングモーターの制御")
    expect(titles.first).to_be_in_viewport(ratio=0.99)
    expect(panels.locator("h3:visible")).to_have_text(["電気", "三相交流", "マルチボディ"])
    search.clear()
    expect(page.locator("#examples [data-example=rlc]")
           ).to_be_in_viewport(ratio=0.99)


def test_rlc_example_loads_the_ac_source_and_series_components(page):
    page.click("[data-action=examples]")
    page.fill("#example-search", "rlc")
    page.locator(".example-card:visible").click()
    names = page.locator("#drawing .block-name")
    expect(names).to_have_count(5)
    assert set(names.all_text_contents()) == {
        "Vac1", "R1", "L1", "C1", "GND1"}
    expect(page.locator(
        "#drawing .wire[data-domain=electrical]")).to_have_count(5)
    expect(page.locator("[data-setting=solver]")).to_have_value("rk4")
    expect(page.locator("[data-setting=time_step]")).to_have_value("0.00005")
    expect(page.locator("[data-setting=end_time]")).to_have_value("0.2")
    page.locator("#drawing .block-name", has_text="Vac1").click()
    expect(page.locator("[data-param=f]")).to_have_value("50")


def save_and_check_controller_example(page, server, name):
    page.keyboard.press("Control+s")
    page.fill("#dirname", name)
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    folder = server[0] / name
    example = ROOT / "src/python_modelica/examples" / name
    source = example / "diagram.json" if example.is_dir() else example.with_suffix(".json")
    sample = json.loads(source.read_bytes())
    assert json.loads((folder / "diagram.json").read_bytes()) == sample
    assert sample["controller_code"].strip()
    assert indent(sample["controller_code"], " " * 8) in (folder /
                                                          "controller.py").read_text(encoding="utf-8")
    return folder, sample


def test_llc_example_preserves_center_tap_and_gate_drives(page, server):
    page.click("[data-action=examples]")
    page.fill("#example-search", "llc")
    page.locator(".electrical-examples .example-card:visible").click()
    expect(page.locator(
        "#drawing .wire[data-domain=electrical]")).to_have_count(34)
    page.locator("#drawing .block-name", has_text="Tr1").click()
    expect(page.locator("[data-param=n]")).to_have_value("4")
    save_and_check_controller_example(page, server, "llc")


def test_thyristor_example_preserves_bridge_and_gate_drives(page, server):
    page.click("[data-action=examples]")
    row = page.locator(".electrical-examples")
    card = row.locator("[data-example=thyristor_ac_dc]")
    expect(card).to_be_in_viewport(ratio=0.99)
    card.click()
    expect(page.locator(
        "#drawing .wire[data-domain=electrical]")).to_have_count(24)
    expect(page.locator("#drawing .controller-port.write text")
           ).to_have_text(["I"] * 4)
    for i in range(1, 5):
        page.locator("#drawing .block-name", has_text=f"Th{i}").click()
        expect(page.locator("#inspector .target-link",
               has_text=f"Gate{i}.n")).to_have_count(1)
    save_and_check_controller_example(page, server, "thyristor_ac_dc")


def test_stepper_example_has_two_independent_phase_drives(page, server):
    page.click("[data-action=examples]")
    page.fill("#example-search", "ステッピング")
    page.locator(".electrical-examples .example-card:visible").click()
    expect(page.locator(
        "#drawing .wire[data-domain=electrical]")).to_have_count(6)
    expect(page.locator(
        "#drawing .wire[data-domain=rotational]")).to_have_count(2)
    expect(page.locator("#drawing .controller-port.write text")
           ).to_have_text(["V", "V"])
    page.locator("#drawing .block-name", has_text="Stepper1").click()
    expect(page.locator("[data-param=stepAngle]")).to_have_value("1.8")
    save_and_check_controller_example(page, server, "stepper_motor_control")


def test_three_phase_inverter_example_preserves_pwm_drives_and_controller(page, server):
    page.click("[data-action=examples]")
    page.fill("#example-search", "インバータ")
    page.locator(".electrical-examples .example-card:visible").click()
    expect(page.locator("#drawing .subsystem .block-name")).to_have_text(
        [f"PWM{i}" for i in range(1, 7)])
    expect(page.locator("#drawing .subsystem .library-mark")).to_have_count(6)
    expect(page.locator("[data-setting=simulation_mode]")).to_have_value("cpp")
    expect(page.locator("[data-setting=time_step]")).to_have_value("0.00001")
    expect(page.locator("[data-setting=controller_time_step]")
           ).to_have_value("0.0001")
    expect(page.locator("[data-setting=end_time]")).to_have_value("0.05")
    example = ROOT / "src/python_modelica/examples/three_phase_inverter"
    folder, sample = save_and_check_controller_example(
        page, server, example.name)
    drives = [b for b in sample["blocks"] if b["type"] == "Subsystem"]
    assert [b["library"] for b in drives] == ["./PMW_High", "./PWM_Low"] * 3
    assert all("diagram" not in b for b in drives)
    assert {p.parent for p in folder.rglob("diagram.json")} == {
        folder, folder / "PMW_High", folder / "PWM_Low"}
    for library in ("PMW_High", "PWM_Low"):
        expected = json.loads(
            (example / library / "diagram.json").read_bytes())
        assert json.loads(
            (folder / library / "diagram.json").read_bytes()) == expected

    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text=example.name).click()
    page.click("#submit")
    for drive, library in (("PWM5", "./PMW_High"), ("PWM6", "./PWM_Low")):
        page.locator("#drawing .subsystem .block-name", has_text=drive).click()
        expect(page.locator("#library-name")).to_have_value(library)
        page.click("#inspector [data-action=enter-subsystem]")
        expect(page.locator("#drawing .block-name")
               ).to_contain_text(["DC", "Triangle", "Cmp"])
        expect(page.locator("#drawing .wire")).to_have_count(5)
        page.click("#subsystem-up")


def test_battery_pack_example_saves_shared_modules_and_cells(page, server):
    choose_example(page, "battery_pack")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "battery_pack")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    source = ROOT / "src/python_modelica/examples/battery_pack"
    folder = server[0] / "battery_pack"
    files = {path.relative_to(folder) for path in folder.rglob("diagram.json")}
    assert {str(path.parent) for path in files} == {
        ".", "BatteryModule", "BatteryCell"}
    for path in files:
        assert json.loads((folder / path).read_bytes()
                          ) == json.loads((source / path).read_bytes())

    for name, count in [("Pack", 16), ("Module1", 6), ("Cell1", 0)]:
        page.locator(
            f'#drawing .subsystem .block-name:text-is("{name}")').dblclick()
        expect(page.locator("#drawing .subsystem .library-mark")
               ).to_have_count(count)
    page.locator('#drawing .block-name:text-is("Battery")').click()
    expect(page.locator("[data-param=capacity]")).to_have_value("31")
    expect(page.locator("[data-initial=soc]")).to_have_value("0.78")
    expect(page.locator("[data-initial=T]")).to_have_value("288.15")
    expect(page.locator("#drawing [data-pin=heatPort]")
           ).to_have_attribute("data-domain", "thermal")

    page.click("#edit-battery-tables")
    resistance = page.locator("#battery-tables [data-param=R0Table]")
    table = json.loads(resistance.input_value())
    table[0][0] = 0.02
    resistance.fill(json.dumps(table))
    page.click("#battery-apply")
    page.keyboard.press("Control+s")
    expect(page.locator("#status")).to_contain_text("保存済み")
    cells = [b for b in physical_blocks(
        read_diagrams(folder)[0]) if b["type"] == "BatteryCell"]
    assert len(cells) == 96
    assert all(cell["parameters"]["R0Table"] == table for cell in cells)


def test_matrix_converter_example_saves_one_shared_switch_library(page, server):
    page.click("[data-action=examples]")
    page.fill("#example-search", "マトリックス")
    page.locator(".threePhase-examples .example-card:visible").click()
    expect(page.locator("#drawing .subsystem .library-mark")).to_have_count(9)
    expect(page.locator("[data-setting=simulation_mode]")).to_have_value("cpp")
    expect(page.locator("#drawing .wire")).to_have_count(56)
    expect(page.locator(
        "#drawing .wire[data-domain=threePhase]")).to_have_count(6)
    expect(page.locator("[data-setting=controller_time_step]")
           ).to_have_value("0.0001")
    for name, average, terminals in [
        ("InputSensor", "0.02", ["SourcePhases.abc",
         "SwitchInput.abc", "InputRef.abc"]),
        ("OutputSensor", "0.04", ["SwitchOutput.abc",
         "LoadPhases.abc", "LoadNeutral.abc"]),
    ]:
        sensor = page.locator(
            f'#drawing .block:has(.block-name:text-is("{name}"))')
        expect(sensor.locator(
            "[data-pin][data-domain=threePhase]")).to_have_count(3)
        sensor.click()
        expect(page.locator("#inspector .component")
               ).to_contain_text("三相交流センサ")
        expect(page.locator(
            "#inspector [data-param=movingAverageTime]")).to_have_value(average)
        expect(page.locator("#inspector .connection .target-link")
               ).to_have_text(terminals)
        for key in ("activePower", "reactivePower", "apparentPower"):
            expect(page.locator(
                f"#inspector [data-read={key}]")).to_be_enabled()
    example = ROOT / "src/python_modelica/examples/three_phase_matrix_converter"
    folder, sample = save_and_check_controller_example(
        page, server, example.name)
    switches = [b for b in sample["blocks"] if b["type"] == "Subsystem"]
    assert [b["library"] for b in switches] == ["./Bidirectional"] * 9
    library = "Bidirectional/diagram.json"
    assert json.loads((folder / library).read_bytes()
                      ) == json.loads((example / library).read_bytes())
    page.locator("#drawing .subsystem", has_text="Sru").dblclick()
    expect(page.locator(
        "#drawing .wire[data-domain=thermal]")).to_have_count(2)
    expect(page.locator("#drawing .block-name")
           ).to_contain_text(["Q1", "Q2", "Gate", "Chip"])


def test_pmsm_speed_control_example_preserves_wiring_and_controller(page, server):
    page.click("[data-action=examples]")
    page.fill("#example-search", "PMSM")
    page.locator(".threePhase-examples .example-card:visible").click()
    motor = page.locator('#drawing .block:has(.block-name:text-is("PMSM1"))')
    expect(motor.locator(".controller-port.read text")
           ).to_have_text(["phi", "w"])
    expect(page.locator(
        "#drawing .wire[data-domain=threePhase]")).to_have_count(2)
    expect(page.locator(
        "#drawing .wire[data-domain=rotational]")).to_have_count(3)
    expect(page.locator("[data-setting=time_step]")).to_have_value("0.0001")
    expect(page.locator("[data-setting=controller_time_step]")
           ).to_have_value("0.0002")
    expect(page.locator("[data-setting=end_time]")).to_have_value("0.1")
    save_and_check_controller_example(page, server, "pmsm_speed_control")


def test_bldc_example_saves_bridge_and_speed_controller(page, server):
    page.click("[data-action=examples]")
    page.fill("#example-search", "bldc")
    page.locator(".threePhase-examples .example-card:visible").click()
    expect(page.locator("#drawing .controller-port.read text")
           ).to_have_text(["phi", "w"])
    expect(page.locator("#drawing .controller-port.write text")
           ).to_have_text(["V", *(["control"] * 6)])
    expect(page.locator(
        "#drawing .wire[data-domain=threePhase]")).to_have_count(1)
    expect(page.locator(
        "#drawing .wire[data-domain=rotational]")).to_have_count(3)
    expect(page.locator("[data-setting=controller_time_step]")
           ).to_have_value("0.0001")
    save_and_check_controller_example(page, server, "bldc_speed_control")


def test_induction_motor_speed_control_example_uses_three_ideal_sources(page, server):
    page.click("[data-action=examples]")
    page.fill("#example-search", "誘導電動機")
    page.locator(".threePhase-examples .example-card:visible").click()
    motor = page.locator('#drawing .block:has(.block-name:text-is("IM1"))')
    expect(motor.locator(".controller-port.read text")
           ).to_have_text(["w", "iAlpha", "iBeta"])
    for phase in ("Vac1", "Vac2", "Vac3"):
        source = page.locator(
            f'#drawing .block:has(.block-name:text-is("{phase}"))')
        expect(source.locator(".controller-port.write text")
               ).to_have_text(["V", "f", "phase"])
    expect(page.locator(
        "#drawing .wire[data-domain=threePhase]")).to_have_count(2)
    expect(page.locator(
        "#drawing .wire[data-domain=rotational]")).to_have_count(3)
    save_and_check_controller_example(
        page, server, "induction_motor_speed_control")


def test_hydraulic_lift_connects_the_pump_and_cylinder_and_preserves_valve_control(page, server):
    page.click("[data-action=examples]")
    page.fill("#example-search", "油圧リフト")
    expect(page.locator("#examples h3:visible")).to_have_text("等温液体")
    page.locator(".isothermalLiquid-examples .example-card:visible").click()
    expect(page.locator(
        "#drawing .wire[data-domain=rotational]")).to_have_count(3)
    expect(page.locator(
        "#drawing .wire[data-domain=isothermalLiquid]")).to_have_count(17)
    expect(page.locator(
        "#drawing .wire[data-domain=translational]")).to_have_count(6)
    expect(page.locator("#drawing .controller-port.write text")
           ).to_have_text(["control", "opening"])
    save_and_check_controller_example(page, server, "hydraulic_lift")


def test_hydraulic_brake_preserves_pedal_valves_and_rotor(page, server):
    choose_example(page, "hydraulic_brake")
    expect(page.locator(
        "#drawing .wire[data-domain=translational]")).to_have_count(6)
    expect(page.locator(
        "#drawing .wire[data-domain=isothermalLiquid]")).to_have_count(4)
    expect(page.locator(
        "#drawing .wire[data-domain=rotational]")).to_have_count(4)
    expect(page.locator("#drawing .controller-port.write text")
           ).to_have_text(["F", "opening", "opening", "tau0"])
    save_and_check_controller_example(page, server, "hydraulic_brake")


def test_thermal_liquid_example_loads_a_flow_path_through_the_tank(page):
    choose_example(page, "liquid_warming")
    expect(page.locator(
        "#drawing .wire[data-domain=thermalLiquid]")).to_have_count(3)
    expect(page.locator(
        "#drawing .wire[data-domain=thermal]")).to_have_count(0)
    page.locator('#drawing .block-name:text-is("Tank1")').click()
    expect(page.locator("[data-initial=T]")).to_have_value("293.15")
    page.locator(
        '#drawing .block-name:text-is("Restriction1")').click(modifiers=["Shift"])
    page.keyboard.press("g")
    group = page.locator("#drawing .subsystem")
    expect(group.locator(
        "[data-pin][data-domain=thermalLiquid]")).to_have_count(2)
    expect(group.locator("[data-pin][data-domain=thermal]")).to_have_count(1)


def test_centrifugal_governor_connects_liquid_and_mechanism_without_controller(page, server):
    page.click("[data-action=examples]")
    page.fill("#example-search", "ガバナー")
    expect(page.locator("#examples h3:visible")).to_have_text("熱液体")
    page.locator(".thermalLiquid-examples .example-card:visible").click()
    for domain in ("thermalLiquid", "multibody"):
        expect(page.locator(
            f"#drawing .wire[data-domain={domain}]").first).to_be_attached()
    expect(page.locator("#drawing .controller-port")).to_have_count(0)
    page.keyboard.press("Control+s")
    page.fill("#dirname", "governor")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    folder = server[0] / "governor"
    assert not json.loads(
        (folder / "diagram.json").read_bytes()).get("controller_code")
    assert not (folder / "controller.py").exists()


def test_ground_source_heat_pump_preserves_refrigerant_and_controller(page, server):
    page.click("[data-action=examples]")
    page.fill("#example-search", "地中熱")
    expect(page.locator("#examples h3:visible")).to_have_text("二相流体")
    page.locator(".twoPhaseFluid-examples .example-card:visible").click()
    expect(page.get_by_label("作動流体")).to_have_value("R410A")
    expect(page.locator("#drawing .subsystem .block-name")
           ).to_have_text(["Compressor", "GroundLoop", "House"])
    save_and_check_controller_example(page, server, "ground_source_heat_pump")


def test_thermal_power_example_connects_the_steam_cycle_to_the_grid(page, server):
    choose_example(page, "thermal_power")
    expect(page.get_by_label("作動流体")).to_have_value("Water")
    for domain, count in [("thermal", 5), ("twoPhaseFluid", 7), ("rotational", 6), ("threePhase", 4), ("electrical", 2)]:
        expect(page.locator(
            f"#drawing .wire[data-domain={domain}]")).to_have_count(count)
    page.locator('#drawing .block-name:text-is("Turbine")').click()
    expect(page.locator("#inspector")).to_contain_text("蒸気タービン")
    expect(page.locator("[data-read=tau]")).to_be_attached()
    expect(page.locator("#inspector .target-link")).to_have_text([
        "TPFS1.n", "Condenser.A", "TPFS1.ref", "Rotor.p", "Housing.p", "Generator.C"])
    for name, targets in [
        ("TPFS1", ["Boiler.B", "Turbine.A", "Condenser.A", "Turbine.B"]),
        ("RS1", ["Rotor.n", "Generator.R", "Housing1.p"]),
        ("TPS1", ["Generator.abc", "Line.abc", "GroundedNeutral1.abc"]),
    ]:
        page.locator(f'#drawing .block-name:text-is("{name}")').click()
        expect(page.locator("#inspector .target-link")).to_have_text(targets)
        if name == "TPS1":
            expect(page.locator(
                "#inspector [data-read=activePower]")).to_be_checked()
    expect(page.locator("#drawing .controller-port")).to_have_count(2)
    page.locator('#drawing .block-name:text-is("Line")').click()
    for signal in ("va", "vb", "vc", "ia", "ib", "ic"):
        expect(page.locator(f"[data-read={signal}]")).not_to_be_checked()
    page.locator('#drawing .block-name:text-is("Furnace")').click()
    expect(page.locator("[data-write=Q0]")).to_be_checked()
    save_and_check_controller_example(page, server, "thermal_power")


def test_ev_thermal_management_loads_from_gas_and_preserves_controller(page, server):
    page.click("[data-action=examples]")
    page.get_by_role("tab", name="気体", exact=True).click()
    page.get_by_role("tabpanel", name="気体").get_by_role(
        "button", name="EVの熱管理").click()
    expect(page.locator("[data-setting=thermal_liquid_fluid]")
           ).to_have_value("EthyleneGlycol")
    expect(page.get_by_label("作動流体")).to_have_value("R134a")
    _, sample = save_and_check_controller_example(
        page, server, "ev_thermal_management")
    expect(page.locator("[data-setting=simulation_mode]")
           ).to_have_value(sample["settings"]["simulation_mode"])
    kinds = [block["type"] for block in physical_blocks(sample)]
    assert kinds.count("BatteryCell") == 1
    assert kinds.count("DCMotor") == 1
    assert kinds.count("DCDCConverter") == 2
    assert "Transformer" not in kinds and "NonlinearTransformer" not in kinds
    assert "ResistorWithHeatTransfer" in kinds
    assert {"GasChamber", "TLChamber", "TPChamber"} <= set(kinds)


@pytest.mark.parametrize("example, domain", [
    ("mass_spring", "translational"), ("torsional_spring", "rotational"),
])
def test_mechanical_example_loads_a_single_damped_oscillator(page, example, domain):
    choose_example(page, example)
    expect(page.locator("#drawing .block")).to_have_count(5)
    expect(page.locator(
        f"#drawing .wire[data-domain={domain}]")).to_have_count(6)
    expect(page.locator("#drawing .junction")).to_have_count(2)
    expect(page.locator("[data-setting=time_step]")).to_have_value("0.001")
    expect(page.locator("[data-setting=end_time]")).to_have_value("6")


def test_eps_opens_from_rotational_with_assist_waveforms(page, server):
    page.click("[data-action=examples]")
    page.get_by_role("tab", name="回転運動", exact=True).click()
    page.get_by_role("tabpanel", name="回転運動").get_by_role(
        "button", name="コラム式電動パワーステアリング（EPS）").click()
    expect(page.locator("#drawing .block")).to_have_count(31)
    _, sample = save_and_check_controller_example(page, server, "eps")
    first = sample["waveforms"]["sheets"][0]
    assert [item["key"] for item in first["selected"]] == [
        "Driver_tau0", "Wheel_phi", "Rack_s"]
    assert {"DCMotor", "WormGear", "RackAndPinion"} <= {
        block["type"] for block in sample["blocks"]}


def test_torque_converter_example_connects_three_rotors(page, server):
    choose_example(page, "torque_converter")
    expect(page.locator(
        "#drawing .wire[data-domain=isothermalLiquid]")).to_have_count(5)
    _, sample = save_and_check_controller_example(
        page, server, "torque_converter")
    assert {b["name"] for b in sample["blocks"] if b["type"] == "HydrodynamicRotor"} == {
        "Pump", "Turbine", "Stator"}
    assert all(b["type"] != "TorqueConverter" for b in sample["blocks"])


def test_torsen_example_connects_four_tires_to_the_vehicle(page, server):
    choose_example(page, "torsen_4wd")
    expect(page.locator(
        "#drawing .wire[data-domain=rotational]")).to_have_count(11)
    expect(page.locator(
        "#drawing .wire[data-domain=translational]")).to_have_count(7)
    _, sample = save_and_check_controller_example(page, server, "torsen_4wd")
    kinds = [b["type"] for b in sample["blocks"]]
    assert kinds.count("PlanetaryGear") == 1
    assert kinds.count("HelicalGear") == 1
    assert kinds.count("ForceActuatedFrictionClutch") == 1
    assert {b["name"] for b in sample["blocks"] if "controller" in b} == {
        "Drive", "Vehicle", "FrontLeft", "FrontRight", "RearLeft", "RearRight"}
    assert kinds.count("Differential") == 2
    assert kinds.count("MagicFormulaTire") == 4
    assert sample["waveforms"]["sheets"][0]["x"] == "Vehicle_s"


def test_box_drop_example_inserts_the_fixed_floor_and_contact(page, server):
    choose_example(page, "box_drop")
    expect(page.locator(
        "#drawing .wire[data-domain=multibody]")).to_have_count(3)
    expect(page.locator("[data-setting=simulation_mode]")
           ).to_have_value("numba")
    expect(page.locator("[data-setting=solver]")).to_have_value("rk45")
    expect(page.locator("[data-setting=max_step]")).to_have_value("0.005")
    expect(page.locator("[data-setting=end_time]")).to_have_value("6")
    page.locator("#drawing .block-name", has_text="Body2").click()
    expect(page.locator("[data-initial=z]")).to_have_value("3")
    page.locator("#drawing .block-name", has_text="ContactForce1").click()
    expect(page.locator("[data-param=mu]")).to_have_value("0.4")
    expect(page.locator("[data-param=c]")).to_have_value("60")
    # A contact saved before static friction was introduced can opt in with just the threshold.
    expect(page.locator("[data-param=v_static]")).to_have_value("0")
    expect(page.locator("[data-param=mu_static]")).to_have_value("0.5")
    expect(page.locator("[data-param=mu_stribeck]")).to_have_value("0")
    expect(page.locator("[data-param=viscous]")).to_have_value("0")
    page.fill("[data-param=v_static]", "0.001")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "box-static-friction")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    saved = ProjectStore(server[0]).load("box-static-friction")["diagram"]
    contact = next(
        block for block in saved["blocks"] if block["type"] == "ContactForce")
    assert contact["parameters"]["v_static"] == .001


def test_wrecking_ball_example_preserves_rope_and_slew_drive(page, server):
    choose_example(page, "flexible_beam")
    expect(page.locator("[data-setting=simulation_mode]")).to_have_value("cpp")
    expect(page.locator("[data-setting=end_time]")).to_have_value("6")
    page.locator("#drawing .block-name", has_text="Rope").click()
    expect(page.locator("[data-param=tensionOnly]")).to_have_value("1")
    _, sample = save_and_check_controller_example(
        page, server, "flexible_beam")
    assert {b["name"] for b in sample["blocks"] if b["type"] == "ContactForce"} == {
        "BallWall", "BallFloor", "WallFloor"}


def test_elevator_example_preserves_hoist_and_rope(page, server):
    choose_example(page, "elevator")
    expect(page.locator("#drawing .block-name",
           has_text="Deflector")).to_have_count(1)
    page.locator("#drawing .block-name", has_text="Cable").click()
    expect(page.locator("[data-param=tensionOnly]")).to_have_value("1")
    expect(page.locator("[data-param=radius]")).to_have_value("0.02")
    expect(page.locator("[data-param=elements]")).to_have_value("30")
    expect(page.locator("[data-param=massPerLength]")).to_have_value("1")
    page.click("#edit-beam-shape")
    bends = page.locator("#beam-grid input[data-axis=Y]")
    expect(bends).to_have_count(30)
    angles = bends.evaluate_all(
        "inputs => inputs.map(input => input.valueAsNumber)")
    assert sum(angles) == pytest.approx(180.)
    assert 120 < sum(angles[:20]) < 130
    page.click("#beam-strains")
    axial = page.locator("#beam-grid input[data-axis=Z]")
    expect(axial).to_have_count(30)
    assert all(0 < value < .01 for value in axial.evaluate_all(
        "cells => cells.map(c => c.valueAsNumber)"))
    page.click("#beam-shape-apply")
    save_and_check_controller_example(page, server, "elevator")
    page.goto(server[3] + "?path=elevator")
    expect(page.locator("#body-list .part-name", has_text="柔軟梁")).to_have_count(1)
    expect(page.locator(
        '#body-list .part-name[title="Cable"]')).to_contain_text("柔軟梁")
    for name in ("Pulley", "Deflector"):
        expect(page.locator(
            f'#body-list .part-name[title="{name}"]')).to_contain_text("円筒")


def test_double_pendulum_example_loads_two_damped_joints(page):
    choose_example(page, "double_pendulum")
    expect(page.locator(
        "#drawing .wire[data-domain=multibody]")).to_have_count(6)
    for name, degrees in [("Revolute1", "-60"), ("Revolute2", "90")]:
        page.locator("#drawing .block-name", has_text=name).click()
        expect(page.locator("[data-initial=phi]")).to_have_value(degrees)
        expect(page.locator("[data-initial=phi] + span")).to_have_text("deg")
        expect(page.locator("[data-initial=w] + span")).to_have_text("deg/s")
        expect(page.locator("[data-param=d] + span")).to_have_text("N·m·s/rad")
        assert float(page.input_value("[data-param=d]")) > 0
        expect(page.locator("[data-param=k]")).to_have_value("0")


def test_four_bar_example_loads_closed_linkage(page):
    choose_example(page, "four_bar")
    expect(page.locator(
        "#drawing .wire[data-domain=multibody]")).to_have_count(10)
    expect(page.locator("#drawing .junction")).to_have_count(3)
    expect(page.locator("[data-setting=solver]")).to_have_value("rk45")
    expect(page.locator("[data-setting=max_step]")).to_have_value("0.005")
    expect(page.locator("[data-setting=time_step]")).to_have_value("0.01")
    expect(page.locator("[data-setting=end_time]")).to_have_value("2")
    page.locator("#drawing .block-name", has_text="Revolute4").click()
    expect(page.locator("[data-initial=phi]")).to_have_value("-120")
    expect(page.locator("#inspector .target-link",
           has_text="FixedTranslation2.frame_b")).to_have_count(1)


@pytest.mark.parametrize("name, directory, filename, count", [
    ("train", "Train_3D_model/Exports", "Tracks.fbx", 6),
    ("multicopter", "Quadcopter_3D_model/Exports", "Prop_FR_CCW.fbx", 5),
    ("fighter", "Fighter_3D_model/Exports", "01_Fuselage.fbx", 40),
    ("hybrid_car", "Car_3D_model/Exports", "01_Body.fbx", 90),
    ("nurburgring", "Nurburgring_3D_model/Exports", "Nordschleife.mtl", 6),
    ("humanoid_walking", "HumanoidRobot_3D_model/Exports", "pelvis.fbx", 33),
    ("pick_and_place", "RobotArm_3D_model/Exports", "leftfinger.fbx", 12),
    ("excavator", "Excavator_3D_model/FBX", "12_Bucket.fbx", 20),
])
def test_example_keeps_local_meshes_and_loads_the_bundled_set(page, server, name, directory, filename, count):
    project = "existing-" + filename.rsplit(".", 1)[0]
    page.click("[data-type=Resistor]")
    page.keyboard.press("Control+s")
    page.fill("#dirname", project)
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    folder = server[0] / project
    local = folder / directory / filename
    local.parent.mkdir(parents=True)
    local.write_bytes(b"original project file")
    choose_example(page, name)
    with page.expect_response(f"**/api/projects/example-meshes?path={project}&example={name}") as preload:
        page.click("#replace-diagram")
    paths = preload.value.json()
    assert len(paths) == count
    expect(page.locator("#status")).to_contain_text("未保存")
    page.keyboard.press("Control+s")
    expect(page.locator("#status")).to_contain_text("保存済み")
    saved = ProjectStore(server[0]).load(project)["diagram"]
    active = set(paths.values())
    if name == "pick_and_place":
        # The original rigid fingers are still shipped with the hand.
        for part in ("leftfinger.fbx", "rightfinger.fbx"):
            active.remove(paths[f"./{directory}/{part}"])
    assert {b["mesh"] for b in mesh_blocks(saved)} == active
    assert local.read_bytes() == b"original project file"
    exports = ROOT / "src/python_modelica/examples" / directory
    if name == "nurburgring":
        # A material collision must move the OBJ and its MTL together.
        assets = [*exports.glob("*.glb"), exports /
                  "Nordschleife.obj", exports / "Nordschleife.mtl"]
    elif name == "train":
        files = ("A_Car.glb", "B_Car.glb", "A_Bogie_1.fbx",
                 "A_Wheelset_1.fbx", "Tracks.fbx", "Rails.obj")
        assets = [exports / file for file in files]
    else:
        assets = list(exports.glob("*.fbx"))
    assert set(paths.values()) == {
        f"./{directory}_2/{f.name}" for f in assets if f.suffix != ".mtl"}
    for source in assets:
        assert (folder / f"{directory}_2" /
                source.name).read_bytes() == source.read_bytes()


def test_fighter_opens_with_fixed_and_hinged_wings_and_a_tracking_camera(page, server):
    choose_example(page, "fighter")
    expect(page.locator(
        "#drawing .wire[data-domain=multibody]")).to_have_count(12)
    expect(page.locator("#drawing .wire[data-domain=gas]")).to_have_count(7)
    expect(page.locator(
        "#drawing .wire[data-domain=rotational]")).to_have_count(6)
    expect(page.locator(
        "#drawing .wire[data-domain=thermalLiquid]")).to_have_count(2)
    expect(page.locator(
        "#drawing .wire[data-domain=translational]")).to_have_count(0)
    for name, signal in [("Jet", "f"), ("Ram", "axialDrag")]:
        force = page.locator(f"#drawing [data-id={name}]")
        expect(force.locator("[data-pin][data-domain=gas]")).to_have_count(2)
        expect(force.locator(
            "[data-pin][data-domain=multibody]")).to_have_count(2)
        expect(force.locator(f"[data-signal={signal}]")).to_have_count(1)
    expect(page.locator("#drawing [data-signal=intakeDrag]")).to_have_count(0)
    expect(page.locator(
        "#drawing [data-id=Compressor] [data-signal=mA]")).to_have_count(0)
    expect(page.locator(
        "[data-setting=thermal_liquid_fluid]")).to_have_value("JetA")
    expect(page.locator("[data-setting=simulation_mode]")).to_have_value("cpp")
    page.locator("#drawing .block[data-id=Left] .block-name").click()
    expect(page.locator("[data-param=S]")).to_have_value("19")
    expect(page.locator("[data-write=incidence]")).not_to_be_checked()
    folder, sample = save_and_check_controller_example(page, server, "fighter")
    assert len(sample["settings"]["gas"]["components"]) == 3
    airframe = next(b for b in sample["blocks"] if b["name"] == "Airframe")
    assert airframe["initial"]["z"] == 2000
    assert sample["camera"]["followPosition"]["name"] == "Airframe"
    assert sum(
        b["type"] == "FixedWingForce" for b in physical_blocks(sample)) == 10
    assert [b["name"] for b in physical_blocks(
        sample) if b["type"] == "JetForce"] == ["Jet"]
    assert len(list((folder / "Fighter_3D_model/Exports").glob("*.fbx"))) == 40
    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="fighter").click()
    page.click("#submit")
    expect(page.locator("[data-setting=end_time]")).to_have_value("158.5")
    for name in ("NozzleYaw", "NozzlePitch"):
        expect(page.locator(
            f"#drawing [data-id={name}] [data-signal=phi]")).to_have_count(1)
        expect(page.locator(
            f"#drawing [data-id={name}Drive] [data-signal=w0]")).to_have_count(1)
    jet = page.locator("#drawing .block[data-id=Jet]")
    expect(jet.locator(".controller-port.read text")).to_have_text(["f"])
    expect(jet.locator(".controller-port.write")).to_have_count(0)
    page.locator("#drawing .subsystem[data-id=Geometry]").dblclick()
    expect(page.locator(
        "#drawing .wire[data-domain=rotational]")).to_have_count(16)
    expect(page.locator("#drawing .block[data-id$='_Hinge']")).to_have_count(8)
    expect(page.locator("#drawing .block[data-id$='_Drive']")).to_have_count(8)
    expect(page.locator("#drawing .block[data-id$='_Aero']")).to_have_count(8)


def test_multicopter_example_reopens_shared_propeller_drives(page, server):
    with page.expect_response("**/api/projects/example-meshes?path=&example=multicopter") as preload:
        choose_example(page, "multicopter")
    assert len(preload.value.json()) == 5
    expect(page.locator("[data-setting=simulation_mode]")).to_have_value("cpp")
    expect(page.locator("[data-setting=time_step_mode]")
           ).to_have_value("perDomain")
    expect(page.locator("[data-domain-step=threePhase]")
           ).to_have_value("0.0002")
    expect(page.locator("[data-domain-step=multibody]")).to_have_value("0.002")
    expect(page.locator("#drawing .subsystem .library-mark")).to_have_count(4)
    expect(page.locator(
        "#drawing .wire[data-domain=multibody]")).to_have_count(15)
    expect(page.locator("#drawing .block-name",
           has_text="Origin_")).to_have_count(0)
    page.locator("#drawing .block-name", has_text="Mount_FL").click()
    expect(page.locator("[data-param=offset_y]")).to_have_value("0.0813173")
    expect(page.locator("[data-param=offset_z]")).to_have_value("0.0705")
    folder, sample = save_and_check_controller_example(
        page, server, "multicopter")
    assert sample["settings"]["simulation_mode"] == "cpp"
    drives = {b["name"]: b["library"]
              for b in sample["blocks"] if b["type"] == "Subsystem"}
    assert drives == {"Drive_FL": "./Drive_CW", "Drive_RR": "./Drive_CW",
                      "Drive_FR": "./Drive_CCW", "Drive_RL": "./Drive_CCW"}
    assert {p.parent.name for p in folder.glob(
        "*/diagram.json")} == {"Drive_CW", "Drive_CCW"}

    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="multicopter").click()
    page.click("#submit")
    expect(page.locator(
        "#drawing .wire[data-domain=multibody]")).to_have_count(15)
    for name, library in drives.items():
        page.locator("#drawing .subsystem .block-name", has_text=name).click()
        expect(page.locator("#library-name")).to_have_value(library)
        arm = name.removeprefix("Drive_")
        blade = library.removeprefix("./Drive_")
        targets = page.locator("#inspector .target-link")
        expect(targets).to_have_count(2)
        expect(targets).to_have_text(
            [f"Mount_{arm}.frame_b", f"Prop_{arm}_{blade}.frame_a"])
        page.click("#inspector [data-action=enter-subsystem]")
        expect(page.locator(
            "#drawing .wire[data-domain=threePhase]")).to_have_count(1)
        expect(page.locator(
            "#drawing .wire[data-domain=rotational]")).to_have_count(2)
        page.locator("#drawing .block-name", has_text="Rotor").click()
        expect(page.locator("[data-param^=offset_]")).to_have_count(0)
        expect(page.locator("[data-param=nz]")
               ).to_have_value("-1" if library == "./Drive_CW" else "1")
        page.click("#subsystem-up")


def test_rotary_inverted_pendulum_preserves_subsystems_and_controller(page, server):
    page.click("[data-action=examples]")
    page.locator("#example-search").fill("倒立")
    card = page.locator(".multibody-examples .example-card:visible")
    expect(card.locator("strong")).to_have_text("回転型倒立振子")
    expect(card.locator("img")).to_be_visible()
    card.click()
    expect(page.locator("#drawing .subsystem .block-name")
           ).to_have_text(["DCMotorModel", "PendulumModel"])
    expect(page.locator(
        "#drawing .wire[data-domain=rotational]")).to_have_count(2)
    expect(page.locator("[data-setting=simulation_mode]")).to_have_value("cpp")
    expect(page.locator("[data-setting=solver]")).to_have_value("rk45")
    expect(page.locator("[data-setting=time_step]")).to_have_value("0.001")
    expect(page.locator("[data-setting=max_step]")).to_have_value("0.002")
    expect(page.locator(
        "[data-setting=controller_time_step]")).to_have_value("0.005")
    expect(page.locator("[data-setting=end_time]")).to_have_value("3")
    page.locator("#drawing .subsystem", has_text="PendulumModel").dblclick()
    expect(page.locator("#drawing .block-name",
           has_text="ContactForce1")).to_be_visible()
    page.locator("#drawing .block-name", has_text="Arm").click()
    expect(page.locator("[data-param=delaySteps]")).to_have_value("1")
    page.locator("#drawing .block-name", has_text="Pivot").click()
    expect(page.locator("[data-initial=phi]")).to_have_value("10")

    page.keyboard.press("Control+s")
    page.fill("#dirname", "inverted")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    folder = server[0] / "inverted"
    diagram = json.loads((folder / "diagram.json").read_bytes())
    assert diagram["settings"]["simulation_mode"] == "cpp"
    controller = (folder / "controller.py").read_text(encoding="utf-8")
    assert indent(diagram["controller_code"], " " * 8) in controller


def test_example_replaces_saved_diagram_only_after_confirmation(page, server):
    modules = set(server[0].rglob(MODULE))
    names = page.locator("#canvas .block-name")
    expect(names).to_have_count(0)
    expect(page.locator("#canvas .wire")).to_have_count(0)
    page.click("[data-type=Resistor]")
    page.fill("#block-name", "original")
    file_command(page, "saveAs")
    page.fill("#dirname", "キャンセル")
    page.click("#cancel")
    assert set(server[0].rglob(MODULE)) == modules
    page.keyboard.press("Control+s")
    page.fill("#dirname", "既存回路")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    file = server[0] / "既存回路/diagram.json"
    before = file.read_bytes()
    module = file.with_name(MODULE)
    original = module.read_bytes()

    choose_example(page)
    page.get_by_role("button", name="削除しない").click()
    expect(names).to_have_text(["original"])
    expect(page.locator("#status")).to_contain_text("保存済み")

    choose_example(page)
    page.get_by_role("button", name="削除して挿入").click()
    expect(names).to_have_count(8)
    expect(page.locator("#project-name")).to_contain_text("既存回路")
    expect(page.locator("#status")).to_contain_text("未保存の変更")
    assert file.read_bytes() == before
    assert module.read_bytes() == original

    page.keyboard.press("Control+z")
    expect(names).to_have_text(["original"])
    expect(page.locator("#status")).to_contain_text("保存済み")
    expect(page.locator("[data-setting=end_time]")).to_have_value("1")
    page.keyboard.press("Control+y")
    expect(names).to_have_count(8)
    page.keyboard.press("Control+s")
    expect(page.locator("#status")).to_contain_text("保存済み")
    saved = json.loads(file.read_bytes())
    assert {b["name"] for b in saved["blocks"]} == {
        "V1", "R1", "L1", "C1", "D1", "Q1", "Pulse1", "GND1"}
    assert len(saved["connections"]) == 11
    assert saved["settings"]["time_step"] == 0.00005
    boost = json.loads(
        (ROOT / "src/python_modelica/examples/boost.json").read_bytes())
    assert saved["waveforms"] == boost["waveforms"]
    assert "reference - R1_v" in saved["controller_code"]
    assert "Pulse1_duty =" in saved["controller_code"]
    controller = file.with_name("controller.py").read_text(encoding="utf-8")
    assert indent(saved["controller_code"], " " * 8) in controller
    assert module.read_bytes() != original


def test_example_waveforms_follow_undo_until_a_view_is_saved(page, server):
    choose_example(page, "boost")
    choose_example(page, "rlc")
    page.click("#replace-diagram")
    page.keyboard.press("Control+z")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "example-views")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    file = server[0] / "example-views/diagram.json"
    saved = json.loads(file.read_bytes())["waveforms"]
    assert saved["sheets"][0]["name"] == "入出力電圧とデューティ比"

    page.keyboard.press("Control+y")
    expect(page.locator("#status")).to_contain_text("未保存の変更")
    with page.expect_download() as download:
        file_command(page, "export")
    assert json.loads(download.value.path().read_bytes())["waveforms"] == saved
    page.keyboard.press("Control+z")
    expect(page.locator("#status")).to_contain_text("保存済み")


def test_boost_and_view_api(page, server):
    choose_example(page)
    expect(page.locator("#canvas .block")).to_have_count(8)
    expect(page.locator("#block-name")).to_have_count(0)
    expect(page.locator("#status")).to_contain_text("未保存の変更")
    editor = Editor(server[1])
    assert editor.select("D1") >= 1
    expect(page.locator("#block-name")).to_have_value("D1")
    editor.set_tool("wire")
    expect(page.locator("#workspace")).to_have_attribute("data-tool", "wire")
    page.keyboard.press("Escape")
    page.click("[data-type=Capacitor]")
    expect(page.locator("#canvas .block")).to_have_count(9)
    page.keyboard.press("Control+z")
    expect(page.locator("#canvas .block")).to_have_count(8)
    with page.expect_download() as download:
        file_command(page, "export")
    exported = json.loads(download.value.path().read_text())
    assert len(exported["blocks"]) == 8
    assert len(exported["connections"]) == 11
    assert "Pulse1_duty =" in exported["controller_code"]
    # Reject missing settings before prompting to discard the current diagram.
    data = {"version": 1, "blocks": [], "connections": []}
    page.set_input_files("#import-input", {
        "name": "incomplete.json", "mimeType": "application/json", "buffer": json.dumps(data).encode(),
    })
    expect(page.locator("#toast")).to_contain_text("settings")
    expect(page.locator("#canvas .block")).to_have_count(8)
    expect(page.locator("#discard")).not_to_be_visible()

    # Import a valid standalone diagram and save it as a new project.
    data["settings"] = {**DEFAULT_SETTINGS, "time_step": 0.02}
    page.set_input_files("#import-input", {
        "name": "import.json", "mimeType": "application/json", "buffer": json.dumps(data).encode(),
    })
    page.click("#discard")
    expect(page.locator("#project-name")).to_have_text("import")
    page.keyboard.press("Control+s")
    expect(page.locator("#dirname")).to_have_value("import")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    saved = json.loads((server[0] / "import/diagram.json").read_text())
    assert saved == data


def test_boost_gate_pins_rotate_and_copy_with_pulse_source(page):
    choose_example(page)
    fet = page.locator('#drawing [data-id="q"]')
    pulse = page.locator('#drawing [data-id="pulse"]')

    def pin_offsets():
        return fet.evaluate("""block => Object.fromEntries([...block.querySelectorAll('[data-pin]')].map(pin => {
            const p = new DOMPoint().matrixTransform(pin.getScreenCTM()).matrixTransform(block.getScreenCTM().inverse())
            return [pin.dataset.pin, [Math.round(p.x), Math.round(p.y)]]
        }))""")

    fet.click()
    expect(page.locator("#inspector .target-link",
           has_text="Pulse1.p")).to_have_count(1)
    assert pin_offsets() == {"D": [0, -60], "G": [-60, 0], "S": [0, 60]}
    page.keyboard.press("r")
    assert pin_offsets() == {"D": [60, 0], "G": [0, -60], "S": [-60, 0]}
    page.keyboard.press("Control+z")
    pulse.click(modifiers=["Shift"])
    expect(page.locator("#drawing .body.selected")).to_have_count(2)
    page.keyboard.press("Control+c")
    page.keyboard.press("Control+v")
    with page.expect_download() as download:
        file_command(page, "export")
    data = json.loads(download.value.path().read_bytes())
    blocks = {b["name"]: b for b in data["blocks"]}
    for name in ("Q", "Pulse"):
        original, copy = blocks[name + "1"], blocks[name + "2"]
        assert copy["parameters"] == original["parameters"]
        assert copy["rotation"] == original["rotation"]
    assert blocks["Pulse2"]["controller"] == {"write": ["duty"]}
    gate = {"block": blocks["Q2"]["id"], "pin": "G"}
    high = {"block": blocks["Pulse2"]["id"], "pin": "p"}
    assert any((wire["from"], wire["to"]) in [(high, gate), (gate, high)]
               for wire in data["connections"])


def test_heatsink_example_runs_with_its_own_settings(page, server):
    choose_example(page, "heatsink")
    expect(page.locator("[data-setting=time_step]")).to_have_value("0.01")
    expect(page.locator("[data-setting=end_time]")).to_have_value("100")
    page.click("#run")
    page.fill("#dirname", "heatsink")
    page.click("#submit")
    expect(page.locator("footer #status")).to_contain_text(
        "実行完了", timeout=20000)
    with np.load(server[0] / "heatsink/result.npz", allow_pickle=False) as result:
        np.testing.assert_allclose(result["time"], np.linspace(0, 100, 10001))
        assert result["Mass1_T"][0] == pytest.approx(298.15)
        assert result["Mass1_T"][-1] == pytest.approx(318.15)
        assert result["Rheat1_T"][-1] == pytest.approx(328.15)
