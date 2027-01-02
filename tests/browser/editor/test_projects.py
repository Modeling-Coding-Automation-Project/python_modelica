"""Saving, importing and reopening diagrams and simulation settings."""

import json

import pytest

from src.python_modelica.simulations.settings import DEFAULT_SETTINGS
from tests.browser.editor.helpers import MODULE, generated_parameters, load_rc
from tests.browser.helpers import choose_example, expect, file_command

LONG_PROJECT_NAME = "project-with-a-long-name"


def _assert_project_buttons_separate(page):
    row = page.locator("#folders .project-row", has_text=LONG_PROJECT_NAME)
    entry = row.locator(".folder-entry").bounding_box()
    remove = row.locator(".delete-project").bounding_box()
    assert entry["x"] + entry["width"] <= remove["x"]


def test_open_refreshes_current_folder_and_clears_missing_project(page, server):
    file_command(page, "open")
    page.locator("#folders button", has_text="作業").click()
    expect(page.locator("#path")).to_contain_text("作業")

    folder = server[0] / "作業/外部追加"
    folder.mkdir()
    diagram = folder / "diagram.json"
    diagram.write_text(json.dumps(
        dict(version=1, blocks=[], connections=[], settings=DEFAULT_SETTINGS)))
    entry = page.locator("#folders button", has_text=folder.name)
    expect(entry).to_have_count(0)
    page.click("#refresh-folders")
    expect(entry).to_contain_text("diagram.json")
    entry.click()
    expect(page.locator("#submit")).to_be_enabled()

    page.get_by_role("button", name="更新", exact=True).click()
    expect(page.locator("#folders .chosen span")).to_have_text(folder.name)
    expect(page.locator("#submit")).to_be_enabled()

    diagram.unlink()
    page.click("#refresh-folders")
    expect(entry).to_have_text(folder.name)
    expect(page.locator("#path")).to_contain_text("作業")
    expect(page.locator("#folders .chosen")).to_have_count(0)
    expect(page.locator("#submit")).to_be_disabled()
    folder.rmdir()
    page.click("#refresh-folders")
    expect(page.locator("#refresh-folders")).to_be_enabled()
    expect(entry).to_have_count(0)


@pytest.mark.parametrize("action", ["new", "save", "saveAs", "run"])
def test_refresh_destination_keeps_folder_and_project_name(page, server, action):
    if action == "run":
        page.click("#run")
    else:
        file_command(page, action)
    page.locator("#folders button", has_text="作業").click()
    expect(page.locator("#path")).to_contain_text("作業")
    page.fill("#dirname", "入力途中")
    refresh = page.get_by_role("button", name="更新", exact=True)
    folder = server[0] / "作業" / f"保存先-{action}"
    entry = page.locator("#folders button", has_text=folder.name)
    folder.mkdir()
    expect(entry).to_have_count(0)
    refresh.click()
    expect(entry).to_be_visible()
    folder.rmdir()
    refresh.click()
    expect(refresh).to_be_enabled()
    expect(entry).to_have_count(0)
    expect(page.locator("#path")).to_contain_text("作業")
    expect(page.locator("#dirname")).to_have_value("入力途中")
    expect(page.locator("#submit")).to_be_enabled()


def test_open_deletes_only_confirmed_project_and_updates_selection(page, server):
    parent = server[0] / "開く画面"
    empty = json.dumps(
        dict(version=1, blocks=[], connections=[], settings=DEFAULT_SETTINGS))
    for name in (LONG_PROJECT_NAME, "選択中", "別の回路"):
        folder = parent / name
        folder.mkdir(parents=True)
        (folder / "diagram.json").write_text(empty)
    (parent / "通常フォルダ").mkdir()

    file_command(page, "open")
    page.locator("#folders .folder-entry", has_text=parent.name).click()
    expect(page.locator("#folders .delete-project")).to_have_count(3)
    _assert_project_buttons_separate(page)
    page.locator("#folders .folder-entry", has_text="選択中").click()
    other = page.get_by_role("button", name="「別の回路」を削除")
    other.click()
    expect(page.locator("#delete-message")).to_contain_text("別の回路")
    page.click("#cancel-delete")
    assert (parent / "別の回路/diagram.json").is_file()
    other.click()
    page.click("#confirm-delete")
    expect(other).to_have_count(0)
    expect(page.locator("#folders .chosen span")).to_have_text("選択中")
    assert not (parent / "別の回路").exists()
    expect(page.locator("#submit")).to_be_enabled()

    page.get_by_role("button", name="「選択中」を削除").click()
    page.click("#confirm-delete")
    expect(page.locator("#folders .delete-project")).to_have_count(1)
    expect(page.locator("#submit")).to_be_disabled()
    expect(page.locator("#path")).to_contain_text(parent.name)
    page.locator("#folders .folder-entry",
                 has_text=LONG_PROJECT_NAME).dblclick()
    expect(page.locator("#project-name")).to_have_text(LONG_PROJECT_NAME)
    file_command(page, "open")
    expect(page.locator("#folders .delete-project")).to_be_disabled()


@pytest.mark.parametrize("action", ["new", "saveAs"])
def test_destination_deletes_only_confirmed_project_and_keeps_name(page, server, action):
    parent = server[0] / f"整理先-{action}"
    project = parent / LONG_PROJECT_NAME
    project.mkdir(parents=True)
    (parent / "通常フォルダ").mkdir()
    diagram = project / "diagram.json"
    diagram.write_text(json.dumps(
        dict(version=1, blocks=[], connections=[], settings=DEFAULT_SETTINGS)))
    (project / "result.npz").touch()

    file_command(page, action)
    page.locator("#folders button", has_text=parent.name).click()
    expect(page.locator("#path")).to_contain_text(parent.name)
    page.fill("#dirname", "新しい回路")
    remove = page.locator("#folders .delete-project")
    expect(remove).to_have_count(1)
    _assert_project_buttons_separate(page)
    remove.click()
    page.click("#cancel-delete")
    assert diagram.is_file()
    remove.click()
    with page.expect_response("**/api/projects") as response:
        page.click("#confirm-delete")
    assert response.value.ok
    expect(remove).to_have_count(0)
    expect(page.locator("#folders")).to_contain_text("通常フォルダ")
    assert not project.exists()
    expect(page.locator("#dirname")).to_have_value("新しい回路")
    page.click("#submit")
    expect(page.locator("#project-name")).to_have_text("新しい回路")
    assert (parent / "新しい回路/diagram.json").is_file()
    file_command(page, action)
    expect(page.locator("#folders .delete-project")).to_be_disabled()


def test_project_round_trip(page, server):
    file_command(page, "new")
    page.locator("#folders button", has_text="作業").click()
    expect(page.locator("#path")).to_contain_text("作業")
    page.fill("#dirname", "回路 1")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    expect(page.locator("#empty")).to_be_visible()
    file = server[0] / "作業/回路 1/diagram.json"
    assert file.with_name("run.py").is_file()
    created = json.loads(file.read_text())
    assert created["blocks"] == [] and created["settings"] == DEFAULT_SETTINGS

    canvas = page.locator("#canvas")
    for kind, x in [("ConstantVoltage", 250), ("Resistor", 530)]:
        page.locator(f'[data-type="{kind}"]').drag_to(canvas,
                                                      target_position={"x": x, "y": 300})
    blocks = canvas.locator(".block")
    expect(blocks).to_have_count(2)
    page.fill("#block-name", "load_R")
    page.fill("[data-param=R]", "220")
    page.press("[data-param=R]", "Enter")
    blocks.first.locator("[data-pin=n]").click()
    canvas.click(position={"x": 385, "y": 410})
    blocks.last.locator("[data-pin=p]").click()
    expect(canvas.locator(".wire")).to_have_count(1)
    blocks.last.click()
    page.keyboard.press("r")
    page.keyboard.press("Control+s")
    expect(page.locator("#status")).to_contain_text("保存済み")
    data = json.loads(file.read_text())
    source, load = data["blocks"]
    assert load["name"] == "load_R" and load["parameters"] == {"R": 220}
    assert load["rotation"] == 270
    wire, = data["connections"]
    assert wire["from"] == {"block": source["id"], "pin": "n"}
    assert wire["to"] == {"block": load["id"], "pin": "p"}
    assert len(wire["points"]) == 1

    file_command(page, "close")
    expect(page.locator("#closed")).to_be_visible()
    page.keyboard.press("Control+o")
    page.locator("#folders button", has_text="作業").click()
    page.locator("#folders button", has_text="回路 1").click()
    page.click("#submit")
    expect(canvas.locator(".wire")).to_have_count(1)
    expect(blocks.last.locator(".block-name")).to_have_text("load_R")
    blocks.last.locator(".block-name").click()
    expect(page.locator("[data-param=R]")).to_have_value("220")
    page.keyboard.press("Delete")
    expect(canvas.locator(".wire")).to_have_count(0)
    page.keyboard.press("Control+z")
    expect(canvas.locator(".wire")).to_have_count(1)
    expect(page.locator("#status")).to_contain_text("保存済み")


def test_import_previews_controller_code_as_text_before_loading(page, server):
    choose_example(page)
    with page.expect_download() as download:
        file_command(page, "export")
    data = json.loads(download.value.path().read_bytes())
    data["controller_code"] += "\n# <em>Example</em>"
    page.keyboard.press("Control+z")
    file = {"name": "PI.json", "mimeType": "application/json",
            "buffer": json.dumps(data).encode()}
    page.set_input_files("#import-input", file)
    expect(page.locator("#controller-code")
           ).to_contain_text("# <em>Example</em>")
    expect(page.locator("#cancel")).to_be_focused()
    page.click("#cancel")
    expect(page.locator("#canvas .block")).to_have_count(0)
    page.set_input_files("#import-input", file)
    page.click("#import-code")
    expect(page.locator("#canvas .block")).to_have_count(8)
    page.keyboard.press("Control+s")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    assert json.loads((server[0] / "PI/diagram.json").read_bytes()) == data
    assert "# <em>Example</em>" in (server[0] /
                                    "PI/controller.py").read_text(encoding="utf-8")


def test_simulation_settings_and_initial_values(page, server):
    step = page.locator("[data-setting=time_step]")
    end = page.locator("[data-setting=end_time]")
    solver = page.locator("[data-setting=solver]")
    expect(step).to_have_value("0.001")
    expect(end).to_have_value("1")
    expect(page.locator(
        "[data-setting=controller_time_step]")).to_have_value("0.001")
    expect(solver).to_have_value("rk4")
    for field, value, message in [(step, "0", "0 より大きく"), (end, "-1", "0 以上")]:
        field.fill(value)
        page.keyboard.press("Control+s")
        expect(page.locator("#toast")).to_contain_text(message)
        expect(page.locator("#dialog")).not_to_be_visible()
        field.press("Escape")

    choose_example(page)
    expect(step).to_have_value("0.00005")
    expect(end).to_have_value("0.1")
    solver.select_option("euler")
    expect(page.locator("#status")).to_contain_text("未保存の変更")
    page.keyboard.press("Control+z")
    expect(solver).to_have_value("rk4")
    page.keyboard.press("Control+y")
    step.fill("0.002")
    end.fill("2")
    expect(solver).to_have_value("euler")
    page.locator('#canvas [data-id="c"]').click()
    voltage = page.locator("[data-initial=v]")
    current = page.locator("[data-initial=i]")
    expect(voltage).to_have_value("12")
    expect(current).to_have_value("0")
    voltage.fill("-1.5")
    current.fill("0.2")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "計算条件")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    data = json.loads((server[0] / "計算条件/diagram.json").read_bytes())
    assert data["settings"] == {
        "time_step": 0.002, "end_time": 2, "solver": "euler"}
    capacitor = next(b for b in data["blocks"] if b["name"] == "C1")
    assert capacitor["initial"] == {"v": -1.5, "i": 0.2}

    file_command(page, "close")
    expect(solver).to_have_count(0)
    file_command(page, "open")
    page.locator("#folders button", has_text="計算条件").click()
    page.click("#submit")
    expect(step).to_have_value("0.002")
    expect(end).to_have_value("2")
    expect(solver).to_have_value("euler")
    page.locator('#canvas [data-id="c"]').click()
    expect(voltage).to_have_value("-1.5")
    expect(current).to_have_value("0.2")
    with page.expect_download() as download:
        file_command(page, "export")
    assert json.loads(download.value.path().read_text()) == data


def test_edit_blur_and_failed_save(page, server):
    modules = set(server[0].rglob(MODULE))
    load_rc(page)
    resistor = page.locator('#canvas [data-id="R1"]')
    capacitor = page.locator('#canvas [data-id="C1"]')
    resistor.click()
    page.fill("[data-param=R]", "333")
    capacitor.click()
    resistor.click()
    expect(page.locator("[data-param=R]")).to_have_value("333")
    assert set(server[0].rglob(MODULE)) == modules
    page.keyboard.press("Control+s")
    page.fill("#dirname", "動作確認")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    file = server[0] / "動作確認/diagram.json"
    raw = file.read_bytes()
    assert json.loads(raw)["blocks"][1]["parameters"]["R"] == 333
    module = file.with_name(MODULE)
    first = module.read_bytes()
    assert {"333", "1/10000"} <= generated_parameters(module)
    capacitor.click()
    page.fill("[data-param=C]", "-4")
    page.keyboard.press("Control+s")
    expect(page.locator("#toast")).to_contain_text("0 以上")
    expect(page.locator("[data-param=C]")).to_have_value("-4")
    assert file.read_bytes() == raw
    page.fill("[data-param=C]", "0.001")
    page.press("[data-param=C]", "Enter")
    expect(page.locator("#status")).to_contain_text("未保存の変更")
    assert module.read_bytes() == first
    page.keyboard.press("Control+s")
    expect(page.locator("#toast")).to_contain_text("保存しました")
    assert json.loads(file.read_bytes())[
        "blocks"][2]["parameters"]["C"] == 0.001
    assert {"333", "1/1000"} <= generated_parameters(module)
