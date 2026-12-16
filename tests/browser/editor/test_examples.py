"""Example gallery, diagram insertion and the bundled examples."""

import json

import numpy as np
import pytest

from src.python_modelica.editor import Editor
from src.python_modelica.simulations.settings import DEFAULT_SETTINGS
from tests.browser.editor.helpers import MODULE
from tests.browser.helpers import choose_example, expect, file_command


def test_example_dialog_shows_thumbnails_in_the_editor(page):
    page.get_by_role("button", name="Example", exact=True).click()
    dialog = page.get_by_role("dialog", name="例を選択")
    expect(dialog).to_be_visible()
    assert page.context.pages == [page]
    expect(page.locator("#menu")).to_be_hidden()
    expect(dialog.locator("h3")).to_have_text(["電気", "熱"])
    expect(dialog.locator(".example-nav:visible")).to_have_count(0)
    for name, title, count in [("boost", "理想昇圧コンバータ", 7), ("heatsink", "ヒートシンク", 8)]:
        card = dialog.locator(f"[data-example={name}]")
        expect(card).to_have_text(title, use_inner_text=True)
        expect(card.locator("svg .block")).to_have_count(count)
        size = card.bounding_box()
        assert size["width"] / size["height"] == pytest.approx(4 / 3, rel=0.01)
    dialog.locator("#examples-lang-toggle").click()
    dialog.locator("[data-lang=en]").click()
    expect(page.locator("#dialog-title")).to_have_text("Choose an example")
    expect(page.locator("#examples strong")).to_have_text(["Ideal Boost Converter", "Heat Sink"])
    page.keyboard.press("Escape")
    expect(page.locator("#dialog")).to_be_hidden()
    expect(page.locator("#canvas .block")).to_have_count(0)
    expect(page.locator("[data-setting=end_time]")).to_have_value("1")
    expect(page.locator("[data-action=examples]")).to_be_focused()


def test_example_arrows_slide_only_when_the_row_overflows(page):
    # Put both thumbnails in one category to exercise horizontal navigation.
    page.evaluate("""async () => {
        const {config} = await import('/static/build/model.js');
        config.examples.heatsink.domain = 'electrical';
    }""")
    page.click("[data-action=examples]")
    strip = page.locator("#examples-electrical")
    cards = strip.locator("[data-example]")
    previous = page.locator("[data-slide=previous]")
    following = page.locator("[data-slide=next]")
    expect(cards).to_have_count(2)
    expect(previous).to_be_hidden()
    expect(following).to_be_hidden()
    assert cards.first.bounding_box()["y"] == cards.last.bounding_box()["y"]
    page.set_viewport_size({"width": 414, "height": 740})
    expect(following).to_be_visible()
    expect(previous).to_be_hidden()
    expect(cards.last).not_to_be_in_viewport()
    following.click()
    expect(following).to_be_hidden()
    expect(cards.last).to_be_in_viewport(ratio=0.99)
    previous.click()
    expect(previous).to_be_hidden()
    expect(cards.first).to_be_in_viewport(ratio=0.99)
    page.set_viewport_size({"width": 1280, "height": 800})
    expect(following).to_be_hidden()
    expect(cards.last).to_be_in_viewport(ratio=0.99)
    page.click("#cancel-x")
    expect(page.locator("#dialog")).to_be_hidden()
    expect(page.locator("#canvas .block")).to_have_count(0)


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
    expect(names).to_have_count(7)
    expect(page.locator("#project-name")).to_contain_text("既存回路")
    expect(page.locator("#status")).to_contain_text("未保存の変更")
    assert file.read_bytes() == before
    assert module.read_bytes() == original

    page.keyboard.press("Control+z")
    expect(names).to_have_text(["original"])
    expect(page.locator("#status")).to_contain_text("保存済み")
    expect(page.locator("[data-setting=end_time]")).to_have_value("1")
    page.keyboard.press("Control+y")
    expect(names).to_have_count(7)
    page.keyboard.press("Control+s")
    expect(page.locator("#status")).to_contain_text("保存済み")
    saved = json.loads(file.read_bytes())
    assert {b["name"] for b in saved["blocks"]} == {
        "V1", "R1", "L1", "C1", "D1", "SW1", "GND1"}
    assert len(saved["connections"]) == 9
    assert saved["settings"]["time_step"] == 0.00005
    assert "reference - R1_v" in saved["controller_code"]
    assert "reference - R1_v" in file.with_name("controller.py").read_text(encoding="utf-8")
    assert module.read_bytes() != original


def test_boost_and_view_api(page, server):
    choose_example(page)
    expect(page.locator("#canvas .block")).to_have_count(7)
    expect(page.locator("#block-name")).to_have_count(0)
    expect(page.locator("#status")).to_contain_text("未保存の変更")
    editor = Editor(server[1])
    assert editor.select("D1") >= 1
    expect(page.locator("#block-name")).to_have_value("D1")
    editor.set_tool("wire")
    expect(page.locator("#workspace")).to_have_attribute("data-tool", "wire")
    page.keyboard.press("Escape")
    page.click("[data-type=Capacitor]")
    expect(page.locator("#canvas .block")).to_have_count(8)
    page.keyboard.press("Control+z")
    expect(page.locator("#canvas .block")).to_have_count(7)
    with page.expect_download() as download:
        file_command(page, "export")
    exported = json.loads(download.value.path().read_text())
    assert len(exported["blocks"]) == 7
    assert len(exported["connections"]) == 9
    assert "SW1_control =" in exported["controller_code"]
    # Import a valid standalone diagram and save it as a new project.
    data = {"version": 1, "blocks": [], "connections": []}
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
    assert saved == {**data, "settings": DEFAULT_SETTINGS}


def test_heatsink_example_runs_with_its_own_settings(page, server):
    choose_example(page, "heatsink")
    expect(page.locator("[data-setting=time_step]")).to_have_value("0.01")
    expect(page.locator("[data-setting=end_time]")).to_have_value("100")
    page.click("#run")
    page.fill("#dirname", "heatsink")
    page.click("#submit")
    expect(page.locator("footer #status")).to_contain_text("実行完了", timeout=20000)
    with np.load(server[0] / "heatsink/result.npz", allow_pickle=False) as result:
        np.testing.assert_allclose(result["time"], np.linspace(0, 100, 10001))
        assert result["Mass1_T"][0] == pytest.approx(298.15)
        assert result["Mass1_T"][-1] == pytest.approx(318.15)
        assert result["Rheat1_T"][-1] == pytest.approx(328.15)
