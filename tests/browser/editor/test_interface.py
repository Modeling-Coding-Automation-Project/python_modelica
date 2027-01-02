"""Editor panels, library, keyboard shortcuts and display language."""

import json

import pytest

from tests.browser.editor.helpers import switch_language
from tests.browser.helpers import choose_example, expect, file_command


def test_editor_ctrl_t_opens_mechanism_and_preserves_browser_shortcuts(page, server):
    choose_example(page)
    # A synthetic event reaches the editor even when the browser reserves the key.
    for modifiers in ({"metaKey": True}, {"ctrlKey": True, "shiftKey": True}):
        assert page.evaluate("""modifiers => document.body.dispatchEvent(new KeyboardEvent(
            'keydown', {key: 't', code: 'KeyT', ...modifiers, bubbles: true, cancelable: true}
        ))""", modifiers)

    # Ctrl+T opens the mechanism viewer without asking to save the example.
    with page.expect_popup() as mechanism:
        page.keyboard.press("Control+t")
    expect(mechanism.value).to_have_url(server[3])
    expect(page.locator("#dialog")).not_to_be_visible()
    expect(page.locator("#status")).to_contain_text("未保存の変更")
    expect(page.locator("#run")).to_have_attribute(
        "aria-keyshortcuts", "Control+Enter Meta+Enter")


def test_tab_from_blank_canvas_edits_settings_and_follows_solver_layout(page):
    page.press("[data-setting=controller_time_step]", "Tab")
    expect(page.locator("[data-setting=gravity]")).to_be_focused()
    page.click("[data-type=Resistor]")
    page.get_by_role("button", name="プロパティを折りたたむ").click()
    page.click("#canvas", position={"x": 100, "y": 150})
    page.keyboard.press("Tab")
    step = page.locator("[data-setting=time_step]")
    expect(step).to_be_focused()
    page.keyboard.type("0.002")
    page.keyboard.press("Tab")
    expect(step).to_have_value("0.002")
    mode = page.locator("[data-setting=time_step_mode]")
    expect(mode).to_be_focused()
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Tab")
    expect(page.locator("[data-domain-step=electrical]")).to_be_focused()
    page.keyboard.press("Shift+Tab")
    expect(mode).to_be_focused()
    page.keyboard.press("ArrowUp")
    for name in ("end_time", "simulation_mode", "solver_type"):
        page.keyboard.press("Tab")
        expect(page.locator(f"[data-setting={name}]")).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(page.locator("[data-setting=solver_type]")).to_be_focused()
    for name in ("solver", "max_step", "rtol", "atol", "output_interval", "time_step",
                 "time_step_mode", "controller_time_step", "gravity"):
        page.keyboard.press("Tab")
        expect(page.locator(f"[data-setting={name}]")).to_be_focused()

    # In variable-step mode the base period moves below the other settings.
    page.click("#canvas", position={"x": 100, "y": 150})
    page.keyboard.press("Tab")
    expect(page.locator("[data-setting=end_time]")).to_be_focused()


def test_tab_selects_block_fields_and_commits_each_edit(page):
    page.click("[data-type=Resistor]")
    page.get_by_role("button", name="プロパティを折りたたむ").click()
    page.click("#drawing .block")
    page.keyboard.press("Tab")
    name = page.locator("#block-name")
    expect(name).to_be_focused()
    page.keyboard.type("Load")
    page.keyboard.press("Tab")
    expect(page.locator("#drawing .block-name")).to_have_text("Load")
    resistance = page.locator("[data-param=R]")
    expect(resistance).to_be_focused()
    page.keyboard.type("220")
    page.keyboard.press("Tab")
    expect(resistance).to_have_value("220")
    expect(page.locator("[data-initial=v]")).to_be_focused()
    page.keyboard.press("Shift+Tab")
    page.keyboard.type("47")
    page.keyboard.press("Shift+Tab")
    expect(resistance).to_have_value("47")
    expect(name).to_be_focused()

    page.keyboard.press("Escape")
    page.keyboard.press("/")
    page.keyboard.press("Tab")
    expect(name).not_to_be_focused()
    # Regular navigation into the panel still reaches controller checkboxes.
    page.press("[data-initial=i]", "Tab")
    expect(page.locator("input[data-read=R]")).to_be_focused()


def test_tab_follows_new_properties_after_shape_change_and_skips_readonly_values(page):
    page.click("[data-type=Body]")
    page.keyboard.press("Tab")
    page.keyboard.press("Tab")
    shape = page.locator("select[data-param=shape]")
    expect(shape).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(shape).to_have_value("1")
    page.keyboard.press("Tab")
    expect(page.locator("[data-param=lengthX]")).to_be_focused()
    for _ in range(page.locator("#inspector input").count()):
        if page.locator("[data-initial=z]:focus").count():
            break
        page.keyboard.press("Tab")
    expect(page.locator("[data-initial=z]")).to_be_focused()
    page.keyboard.press("Tab")
    expect(page.locator("[data-initial=vx]")).to_be_focused()


def test_tab_resumes_after_committing_library_path_rebuilds_properties(page):
    page.click("[data-type=Subsystem]")
    page.keyboard.press("Tab")
    page.keyboard.press("Tab")
    expect(page.locator("#subsystem-type")).to_be_focused()
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Tab")
    expect(page.locator("#library-name")).to_be_focused()
    page.keyboard.type("./Drive")
    page.keyboard.press("Tab")
    expect(page.locator("#library-name")).to_have_value("./Drive")
    expect(page.locator("input[data-pos=x]")).to_be_focused()
    page.keyboard.press("Shift+Tab")
    expect(page.locator("#library-name")).to_be_focused()


def test_editor_panels_expand_canvas_independently_and_preserve_edits(page):
    library, properties = page.locator("#library"), page.locator("#properties")
    canvas = page.locator("#canvas")
    page.fill("#search", "抵抗")
    page.click("[data-type=Resistor]")
    page.fill("[data-param=R]", "220")
    page.click("#zoom [data-action=in]")
    original = canvas.bounding_box()["width"]
    left, right = library.bounding_box()["width"], properties.bounding_box()[
        "width"]

    library.get_by_role("button", name="ライブラリを折りたたむ").click()
    expect(library).to_be_hidden()
    expect(properties).to_be_visible()
    assert canvas.bounding_box()["width"] == pytest.approx(original + left)
    drawing = page.locator("#drawing")
    before_pan = drawing.get_attribute("transform")
    page.keyboard.down("Space")
    expect(page.locator("#workspace")).to_have_attribute("data-tool", "hand")
    canvas.drag_to(canvas, source_position={
                   "x": 100, "y": 120}, target_position={"x": 180, "y": 150})
    page.keyboard.up("Space")
    expect(drawing).not_to_have_attribute("transform", before_pan)
    expect(page.locator("#scale")).to_have_text("120%")
    properties.get_by_role("button", name="プロパティを折りたたむ").click()
    expect(properties).to_be_hidden()
    assert canvas.bounding_box()["width"] == page.viewport_size["width"]

    page.get_by_role("button", name="ライブラリを開く").click()
    expect(page.locator("#search")).to_have_value("抵抗")
    assert canvas.bounding_box()["width"] == pytest.approx(original + right)
    page.get_by_role("button", name="プロパティを開く").click()
    assert canvas.bounding_box()["width"] == original
    expect(page.locator("#scale")).to_have_text("120%")
    expect(page.locator("[data-param=R]")).to_have_value("220")
    page.keyboard.press("Control+z")
    expect(page.locator("[data-param=R]")).to_have_value("1")


def test_tapping_space_fits_diagram_and_text_fields_keep_shortcuts(page):
    choose_example(page)
    drawing = page.locator("#drawing")
    # Inserting an example must return focus to the canvas, so Space does
    # not activate the Example button again.
    page.keyboard.press("=")
    zoomed = drawing.get_attribute("transform")
    page.keyboard.press("Space")
    expect(page.locator("#dialog")).to_be_hidden()
    fitted = drawing.get_attribute("transform")
    assert fitted != zoomed
    page.click("#zoom [data-action=fit]")
    expect(drawing).to_have_attribute("transform", fitted)
    page.click("#zoom [data-action=in]")
    expect(drawing).to_have_attribute("transform", zoomed)

    page.keyboard.press("/")
    page.keyboard.press("f")
    page.keyboard.press("Space")
    expect(page.locator("#search")).to_have_value("f ")
    expect(page.locator("#block-search")).to_be_hidden()
    expect(drawing).to_have_attribute("transform", zoomed)

    page.locator("#canvas").focus()
    page.keyboard.press("Space")
    expect(drawing).to_have_attribute("transform", fitted)
    expect(page.locator("#workspace")).to_have_attribute("data-tool", "select")


def test_save_reveals_invalid_field_in_collapsed_properties(page):
    step = page.locator("[data-setting=time_step]")
    step.fill("0")
    page.get_by_role("button", name="プロパティを折りたたむ").click()
    expect(step).to_be_hidden()
    page.keyboard.press("Control+s")
    expect(step).to_be_focused()
    expect(step).to_have_value("0")
    expect(page.locator("#dialog")).to_be_hidden()


def test_narrow_editor_panels_follow_shortcuts_and_view_menu(page):
    page.set_viewport_size({"width": 390, "height": 720})
    library, properties = page.locator("#library"), page.locator("#properties")
    expect(library).to_be_hidden()
    expect(properties).to_be_hidden()
    switch_language(page, "en")
    page.get_by_role("button", name="Show properties").click()
    expect(properties).to_be_visible()
    page.keyboard.press("/")
    expect(page.locator("#search")).to_be_focused()
    expect(properties).to_be_hidden()
    page.get_by_role("button", name="Collapse library").press("Space")
    expect(library).to_be_hidden()
    expect(page.get_by_role("button", name="Show library")).to_be_focused()
    page.click("[data-menu=View]")
    page.click("#menu [data-action=library]")
    expect(library).to_be_visible()
    page.get_by_role("button", name="Show properties").click()
    expect(library).to_be_hidden()
    expect(properties).to_be_visible()


def test_library_tree_bulk_controls_keep_search_state_separate(page):
    tree = page.locator("#library-tree")
    tiles = tree.locator(".tile:visible")
    total = tree.locator(".tile").count()
    collapse = page.get_by_role("button", name="すべて折りたたむ")
    expand = page.get_by_role("button", name="すべて展開")
    collapse.click()
    expect(tree.locator(
        "[data-category][aria-expanded=true]")).to_have_count(0)
    tree.locator("#electric").click()
    expect(tree.locator("[data-category=Analog]")).to_be_visible()
    expect(tiles).to_have_count(0)

    page.fill("#search", "AC Current Source")
    expect(tiles).to_have_text(["交流電流源"])
    collapse.click()
    expect(tiles).to_have_count(0)
    expand.press("Space")
    expect(tiles).to_have_text(["交流電流源"])
    page.fill("#search", "no-such-component")
    expect(expand).to_be_disabled()
    expect(collapse).to_be_disabled()

    page.fill("#search", "")
    switch_language(page, "en")
    expect(tree.locator(
        "[data-category][aria-expanded=true]")).to_have_id("electric")
    expect(tiles).to_have_count(0)
    page.get_by_role("button", name="Expand all").click()
    expect(tree.locator(
        "[data-category][aria-expanded=false]")).to_have_count(0)
    expect(tiles).to_have_count(total)


def test_library_tree_groups_components_and_restores_collapsed_branches(page):
    def category(name, domain="Electrical"):
        tree = page.locator("#blocks" if domain ==
                            "Electrical" else "#thermal-blocks")
        return tree.locator(f'button[data-category="{name}"]')

    def children(name, domain="Electrical"):
        return page.locator("#" + category(name, domain).get_attribute("aria-controls"))

    for domain, group, packages in [
        ("Electrical", "Analog", {
            "Basic": ["Ground", "Resistor", "Capacitor", "Inductor", "NonlinearInductor", "TransmissionLine",
                      "Transformer", "NonlinearTransformer", "ResistorWithHeatTransfer",
                      "IdealDiode", "IdealClosingSwitch", "IdealOpAmp"],
            "Sources": ["ConstantVoltage", "SineVoltage", "PulseGenerator", "TriangleGenerator",
                        "ConstantCurrent", "SineCurrent", "BatteryCell"],
            "Circuits": ["Comparator"],
        }),
        ("Thermal", "HeatTransfer", {
            "Sources": ["TemperatureSource", "HeatFlowRateSource"],
            "Components": ["ConductiveHeatTransfer", "ConvectiveHeatTransfer", "RadiativeHeatTransfer",
                           "PerfectInsulator", "ThermalMass", "ThermalResistance", "ThermalReference"],
        }),
    ]:
        expect(page.locator(
            f"#library-tree > [data-category={domain}]")).to_be_visible()
        branches = children(group, domain).locator("[data-category]")
        assert [b.get_attribute("data-category")
                for b in branches.all()] == list(packages)
        for package, kinds in packages.items():
            tiles = children(package, domain).locator(".tile").all()
            assert [tile.get_attribute("data-type") for tile in tiles] == kinds
            for tile, kind in zip(tiles, kinds, strict=True):
                assert f"Modelica.{domain}.{group}.{package}.{kind}" in tile.get_attribute(
                    "title")

    expect(children("Analog").locator(":scope > .tile")).to_have_count(0)
    expect(category("Circuits")).to_contain_text("回路")
    for group, label, kind, name in [
        ("SemiconductorsAndConverters", "半導体とコンバータ", "DCDCConverter", "DC-DCコンバータ"),
        ("SemiconductorsAndConverters", "半導体とコンバータ", "Diode", "ダイオード"),
        ("SemiconductorsAndConverters", "半導体とコンバータ", "DiodeWithHeat", "熱出力ダイオード"),
        ("SemiconductorsAndConverters", "半導体とコンバータ", "ZenerDiode", "ツェナーダイオード"),
        ("SemiconductorsAndConverters", "半導体とコンバータ",
         "ZenerDiodeWithHeat", "熱出力ツェナーダイオード"),
        ("SemiconductorsAndConverters", "半導体とコンバータ", "MOSFET", "MOSFET"),
        ("SemiconductorsAndConverters", "半導体とコンバータ", "MOSFETWithHeat", "熱出力MOSFET"),
        ("SemiconductorsAndConverters", "半導体とコンバータ",
         "PChannelMOSFET", "PチャネルMOSFET"),
        ("SemiconductorsAndConverters", "半導体とコンバータ", "NChannelJFET", "NチャネルJFET"),
        ("SemiconductorsAndConverters", "半導体とコンバータ", "PChannelJFET", "PチャネルJFET"),
        ("SemiconductorsAndConverters", "半導体とコンバータ", "IGBT", "IGBT"),
        ("SemiconductorsAndConverters", "半導体とコンバータ", "IGBTWithHeat", "熱出力IGBT"),
        ("SemiconductorsAndConverters", "半導体とコンバータ", "Thyristor", "サイリスタ"),
        ("SemiconductorsAndConverters", "半導体とコンバータ",
         "ThyristorWithHeat", "熱出力サイリスタ"),
        ("Servomechanisms", "サーボ機構", "DCMotor", "DCモータ"),
        ("Servomechanisms", "サーボ機構", "StepperMotor", "ステッピング モーター"),
    ]:
        expect(category(group)).to_contain_text(label)
        tile = children(group).locator(f".tile[data-type={kind}]")
        expect(tile).to_have_text(name)
        assert f"Modelica.Electrical.{group}.{kind}" in tile.get_attribute(
            "title")
    category("Sources").click()
    expect(category("Sources")).to_have_attribute("aria-expanded", "false")
    expect(page.locator("[data-type=SineCurrent]")).not_to_be_visible()
    expect(page.locator("[data-type=Diode]")).to_be_visible()
    page.fill("#search", "回路")
    expect(page.locator("#blocks .tile:visible")).to_have_text(["コンパレータ"])
    page.fill("#search", "Sources")
    expect(page.locator("#blocks .tile:visible")).to_have_count(7)
    expect(page.locator("#thermal-blocks .tile:visible")).to_have_count(2)
    page.fill("#search", "AC Current Source")
    expect(page.locator("#blocks .tile:visible")).to_have_text(["交流電流源"])
    page.fill("#search", "")
    expect(category("Sources")).to_have_attribute("aria-expanded", "false")
    category("Sources").click()
    expect(page.locator("#blocks .tile:visible")).to_have_count(37)
    category("Analog").click()
    category("Sensors").click()
    expect(page.locator("#blocks .tile:visible")).to_have_text([
        "DC-DCコンバータ", "ダイオード", "熱出力ダイオード", "ツェナーダイオード", "熱出力ツェナーダイオード", "MOSFET", "熱出力MOSFET",
        "PチャネルMOSFET", "NチャネルJFET", "PチャネルJFET", "IGBT", "熱出力IGBT", "サイリスタ", "熱出力サイリスタ", "DCモータ", "ステッピング モーター"])
    category("SemiconductorsAndConverters").click()
    expect(page.locator("#blocks .tile:visible")
           ).to_have_text(["DCモータ", "ステッピング モーター"])
    category("Servomechanisms").click()
    expect(page.locator("#blocks .tile:visible")).to_have_count(0)
    category("Servomechanisms").click()
    category("SemiconductorsAndConverters").click()
    category("Sensors").click()
    category("Analog").click()
    expect(page.locator("#blocks .tile:visible")).to_have_count(37)
    page.fill("#search", "withHeat")
    expect(page.locator("#blocks .tile:visible")).to_have_text(
        ["熱出力抵抗", "熱出力ダイオード", "熱出力ツェナーダイオード", "熱出力MOSFET", "熱出力IGBT", "熱出力サイリスタ"])


def test_three_phase_library_groups_and_search(page):
    expect(page.locator("#electric .count")).to_have_text("37")
    expect(page.locator("#three-phase")).to_contain_text("三相交流")
    expect(page.locator("#three-phase .count")).to_have_text("12")
    tree = page.locator("#three-phase-blocks")
    expect(tree.locator(":scope > .tile")).to_have_count(0)
    for group, label, kinds in [
        ("Basic", "基本素子", ["GroundedNeutral", "PhasePermute", "PhaseSplitter", "DeltaConnectedLoad",
                           "WyeConnectedLoad", "ThreePhaseRLC", "ThreePhaseTransmissionLine"]),
        ("Sources", "電源", ["ThreePhaseVoltageSource"]),
        ("Electromechanical", "電気機械", ["PMSM", "BLDC", "InductionMotor"]),
        ("Sensors", "センサ", ["ThreePhaseSensor"]),
    ]:
        category = tree.locator(f":scope > [data-category={group}]")
        expect(category).to_contain_text(label)
        tiles = tree.locator(
            "#" + category.get_attribute("aria-controls") + " > .tile").all()
        assert [tile.get_attribute("data-type") for tile in tiles] == kinds
        for tile, kind in zip(tiles, kinds, strict=True):
            assert f"Modelica.ThreePhase.{group}.{kind}" in tile.get_attribute(
                "title")
            expect(tile.locator(".preview")).to_have_attribute(
                "data-domain", "threePhase")

    tree.locator("[data-category=Sensors]").click()
    tree.locator("[data-category=Basic]").click()
    expect(page.locator("#blocks [data-category=Basic]")
           ).to_have_attribute("aria-expanded", "true")
    expect(tree.locator(".tile:visible")).to_have_text(
        ["三相交流電圧源", "PMSM", "BLDC", "誘導電動機"])
    tree.locator("[data-category=Electromechanical]").click()
    expect(tree.locator(".tile:visible")).to_have_text(["三相交流電圧源"])
    tree.locator("[data-category=Sources]").click()
    expect(tree.locator(".tile:visible")).to_have_count(0)
    page.fill("#search", "電気機械")
    expect(tree.locator(".tile:visible")).to_have_text(
        ["PMSM", "BLDC", "誘導電動機"])
    page.fill("#search", "ThreePhase.Basic")
    expect(tree.locator(".tile:visible")).to_have_text(
        ["三相接地", "相順変換", "相分離", "Δ結線負荷", "Y結線負荷", "RLC回路", "送電路"])
    page.fill("#search", "")
    expect(tree.locator(".tile:visible")).to_have_count(0)


def test_editor_language_preserves_edits_and_localizes_messages(page):
    expect(page.locator("html")).to_have_attribute("lang", "ja")
    expect(page.locator(".language + [data-action=help]")).to_be_visible()
    expect(page.locator("#lang-toggle")).to_have_text("Lang")
    expect(page.locator("#lang-menu button")
           ).to_have_text(["English", "Japanese"])
    expect(page.locator("#lang-menu [data-lang=ja]")
           ).to_have_attribute("aria-checked", "true")
    expect(page.locator("#blocks .tile")).to_have_text(
        ["グラウンド", "抵抗", "キャパシタ", "インダクタ", "非線形インダクタ", "送電路", "変圧器",
         "非線形変圧器", "熱出力抵抗", "理想ダイオード", "理想スイッチ",
         "理想オペアンプ", "直流電圧源", "交流電圧源", "パルス生成器", "三角波生成器", "直流電流源", "交流電流源", "電池セル",
         "コンパレータ", "DC-DCコンバータ", "ダイオード", "熱出力ダイオード", "ツェナーダイオード", "熱出力ツェナーダイオード",
         "MOSFET", "熱出力MOSFET", "PチャネルMOSFET", "NチャネルJFET", "PチャネルJFET",
         "IGBT", "熱出力IGBT", "サイリスタ", "熱出力サイリスタ",
         "DCモータ", "ステッピング モーター", "電気センサ"])
    expect(page.locator("#three-phase-blocks .tile")).to_have_text(
        ["三相接地", "相順変換", "相分離", "Δ結線負荷", "Y結線負荷", "RLC回路", "送電路", "三相交流電圧源", "PMSM", "BLDC", "誘導電動機", "三相交流センサ"])
    expect(page.locator("#thermal-blocks .tile")).to_have_text(
        ["温度源", "熱流量源", "熱伝導", "熱対流", "熱放射", "熱絶縁", "熱質量", "熱抵抗", "熱基準点", "熱センサ"])
    page.click("[data-type=ConstantVoltage]")
    page.fill("[data-param=V]", "12")
    page.press("[data-param=V]", "Enter")
    switch_language(page, "en")
    expect(page.locator("#blocks .tile")).to_have_text(
        ["Ground", "Resistor", "Capacitor", "Inductor", "Nonlinear Inductor", "Transmission Line", "Transformer",
         "Nonlinear Transformer", "ResistorwithHeat", "Ideal Diode", "Ideal Switch",
         "Ideal Op Amp", "DC Voltage Source", "AC Voltage Source", "Pulse Generator", "Triangle Generator", "DC Current Source",
         "AC Current Source", "Battery Cell", "Comparator", "DC-DC Converter", "Diode", "DiodewithHeat", "Zener Diode", "Zener DiodewithHeat",
         "MOSFET", "MOSFETwithHeat", "P-Channel MOSFET", "N-Channel JFET", "P-Channel JFET",
         "IGBT", "IGBTwithHeat", "Thyristor", "ThyristorwithHeat",
         "DC Motor", "Stepper Motor", "Electrical Sensor"])
    expect(page.locator("#three-phase-blocks > [data-category]")).to_have_text(
        ["Basic", "Sources", "Electromechanical", "Sensors"])
    expect(page.locator("[data-category=ThreePhase]")
           ).to_contain_text("Three-Phase AC")
    expect(page.locator("#three-phase-blocks .tile")).to_have_text(
        ["Grounded Neutral (Three-Phase)", "Phase Permute", "Phase Splitter", "Delta-Connected Load", "Wye-Connected Load",
         "RLC circuit", "Transmission Line", "Three-PhaseVoltageSource", "PMSM", "BLDC", "Induction Motor", "Three-Phase AC Sensor"])
    expect(page.locator("[data-category=Circuits]")).to_have_text("Circuits")
    expect(page.locator("[data-category=SemiconductorsAndConverters]")
           ).to_contain_text("Semiconductors and Converters")
    expect(page.locator("[data-category=Servomechanisms]")
           ).to_contain_text("Servomechanisms")
    expect(page.locator("#thermal-blocks .tile")).to_have_text(
        ["Temperature Source", "Heat Flow Rate Source", "Conductive Heat Transfer", "Convective Heat Transfer",
         "Radiative Heat Transfer", "Perfect Insulator", "Thermal Mass", "Thermal Resistance", "Thermal Reference", "Thermal Sensor"])
    expect(page.locator("#status")).to_contain_text("Unsaved changes")
    expect(page.locator("#run")).to_have_text("Run")
    expect(page.locator("#inspector")).to_contain_text("DC Voltage Source")
    expect(page.locator("[data-param=V]")).to_have_value("12")
    expect(page.locator("#search")).to_have_attribute(
        "placeholder", "Search blocks")
    page.click("[data-action=help]")
    expect(page.locator("#dialog")).to_contain_text(
        "keyboard", ignore_case=True)
    page.click("#cancel-x")
    file_command(page, "save")
    page.fill("#dirname", "")
    page.click("#submit")
    assert page.locator("#dirname").evaluate(
        "el => el.validationMessage") == "Please fill in this field."
    page.fill("#dirname", "../invalid")
    page.click("#submit")
    expect(page.locator("#error")).to_contain_text("folder name")
    page.click("#cancel")
    switch_language(page, "ja")
    expect(page.locator("#run")).to_have_text("実行")
    expect(page.locator("[data-param=V]")).to_have_value("12")
    page.keyboard.press("Control+z")
    expect(page.locator("[data-param=V]")).to_have_value("1")


def test_language_keyboard_and_invalid_input(page):
    period = page.locator("[data-setting=controller_time_step]")
    period.fill("0.000015")
    period.press("Enter")
    expect(period).to_have_attribute("data-error", "editor.invalid.period")
    page.locator("#lang-toggle").press("Enter")
    page.keyboard.press("ArrowUp")
    page.keyboard.press("Enter")
    expect(page.locator("html")).to_have_attribute("lang", "en")
    expect(period).to_have_value("0.000015")
    assert "integer multiple" in period.evaluate("el => el.validationMessage")
    page.fill("#search", "電圧源")
    expect(page.locator("#blocks .tile")).to_have_text(
        ["DC Voltage Source", "AC Voltage Source"])
    switch_language(page, "ja")
    page.fill("#search", "Voltage Source")
    expect(page.locator("#blocks .tile")).to_have_text(["直流電圧源", "交流電圧源"])


def test_language_shared_between_editor_and_plot_without_losing_selection(page, server):
    switch_language(page, "en")
    page.reload()
    expect(page.locator("#inspector")).to_contain_text("Simulation settings")
    choose_example(page)
    page.click("#run")
    page.fill("#dirname", "回路 EN")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text(
        "Run complete", timeout=15000)
    with page.context.expect_page() as opened:
        page.click("#viewer-link")
    viewer = opened.value
    expect(viewer.locator("html")).to_have_attribute("lang", "en")
    expect(viewer.locator(".language + #guide")).to_be_visible()
    expect(viewer.locator("h1")).to_have_text("Simulation results")
    expect(viewer.locator("#project")).to_have_value("回路 EN")
    viewer.click("#new-sheet")
    signal = viewer.locator('#list input[value="C1_v"]')
    signal.check()
    expect(viewer.locator(".plot-heading h3")).to_contain_text("Voltage")
    expect(viewer.locator("#graphs .js-plotly-plot")).to_be_visible()
    switch_language(viewer, "ja")
    expect(signal).to_be_checked()
    expect(viewer.locator(".plot-heading h3")).to_contain_text("電圧")
    expect(viewer.locator("#graphs .js-plotly-plot")).to_be_visible()
    page.bring_to_front()
    expect(page.locator("#status")).to_contain_text("実行完了")
    expect(page.locator("#project-name")).to_have_text("回路 EN")
    assert "language" not in json.loads(
        (server[0] / "回路 EN/diagram.json").read_bytes())
