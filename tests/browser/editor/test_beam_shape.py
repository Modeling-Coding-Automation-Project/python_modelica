"""Edit local beam rotations and strains in tables and arrays."""

import json
import math

import numpy as np

from src.python_modelica.app import _load_example
from tests.browser.editor.helpers import switch_language
from tests.browser.helpers import choose_example, expect


def table_paste(cell, text):
    cell.evaluate("""(input, text) => {
      const clipboardData = new DataTransfer();
      clipboardData.setData("text/plain", text);
      input.dispatchEvent(new ClipboardEvent("paste", {clipboardData, bubbles: true, cancelable: true}));
    }""", text)


def test_beam_shape_edits_round_trip_with_one_undo(page, server):
    page.click("[data-type=FlexibleBeam]")
    page.fill("[data-param=elements]", "3")
    page.press("[data-param=elements]", "Enter")
    page.click("#edit-beam-shape")
    expect(page.locator("#beam-grid tbody tr")).to_have_count(3)
    expect(page.locator("#beam-mode")).to_have_text("自動配置")
    x = page.locator("#beam-grid input[data-axis=X]")
    y = page.locator("#beam-grid input[data-axis=Y]")
    preview = page.locator("#beam-shape-preview")
    original = preview.screenshot()
    preview.click(position={"x": preview.bounding_box()[
                  "width"] / 2, "y": preview.bounding_box()["height"] * .4})
    expect(page.locator("#beam-selected")).not_to_have_text("要素 1")
    x.first.focus()
    table_paste(x.first, "30\t0\t0\r\n0\t20\t0\r\n0\t0\t-15\r\n")
    expect(x.first).to_have_value("30")
    expect(y.nth(1)).to_have_value("20")
    assert preview.screenshot() != original
    table_paste(y.nth(1), "12\n34")
    expect(y.nth(1)).to_have_value("12")
    expect(y.last).to_have_value("34")
    table_paste(y.last, "12,13,14")
    expect(y.last).to_have_value("34")
    expect(page.locator("#beam-hint")).to_contain_text("貼り付けできません")
    page.click("#beam-array-mode")
    array = page.locator("#beam-array")
    assert json.loads(array.input_value()) == [
        [30, 0, 0], [0, 12, 0], [0, 34, -15]]
    page.click("#beam-rad")
    np.testing.assert_allclose(json.loads(array.input_value()), np.radians([
                               [30, 0, 0], [0, 12, 0], [0, 34, -15]]))
    page.click("#beam-shape-apply")
    expect(page.locator("[data-param=initialStraightA]")).to_have_count(0)
    page.keyboard.press("Control+z")
    expect(page.locator("[data-param=initialStraightA]")).to_have_value("0")
    page.keyboard.press("Control+y")
    page.click("#edit-beam-shape")
    page.click("#beam-shape-reset")
    expect(x.first).to_have_value("0")
    page.click("#beam-shape-cancel")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "beam-rotations")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    saved = json.loads(
        (server[0] / "beam-rotations/diagram.json").read_bytes())
    np.testing.assert_allclose(saved["blocks"][0]["parameters"]["initialRotations"],
                               np.radians([[30, 0, 0], [0, 12, 0], [0, 34, -15]]))


def test_beam_shape_array_validation_and_resegmentation(page):
    page.click("[data-type=FlexibleBeam]")
    switch_language(page, "en")
    page.fill("[data-param=elements]", "2")
    page.press("[data-param=elements]", "Enter")
    page.click("#edit-beam-shape")
    expect(page.locator("#dialog-title")).to_contain_text("Edit initial shape")
    page.click("#beam-array-mode")
    array, apply = page.locator(
        "#beam-array"), page.locator("#beam-shape-apply")
    for source in ("[[0,0,0]]", "[[0,0,0],[1,2]]", "[[150,150,0],[0,0,0]]", "0,0,0\n0,0,180"):
        array.fill(source)
        expect(apply).to_be_disabled()
        expect(page.locator("#beam-error")).to_be_visible()
    array.fill("0,90,0\n0,120,0")
    apply.click()
    count = page.locator("[data-param=elements]")
    count.fill("1")
    count.press("Enter")
    expect(count).to_have_attribute(
        "data-error", "editor.invalid.beamRotation")
    count.fill("4")
    count.press("Enter")
    page.click("#edit-beam-shape")
    y = page.locator("#beam-grid input[data-axis=Y]")
    assert y.evaluate_all("cells => cells.map(c => c.valueAsNumber)") == [
        45, 45, 60, 60]
    y.nth(2).fill("")
    expect(apply).to_be_disabled()
    page.click("#beam-shape-reset")
    apply.click()
    expect(page.locator("[data-param=initialStraightA]")).to_have_value("0")


def test_initial_strain_uses_local_axes_and_resamples_as_averages(page, server):
    page.click("[data-type=FlexibleBeam]")
    page.fill("[data-param=elements]", "2")
    page.press("[data-param=elements]", "Enter")
    page.click("#edit-beam-shape")
    page.click("#beam-strains")
    expect(page.locator("#beam-unit")).to_be_hidden()
    preview = page.locator("#beam-shape-preview")
    straight = preview.screenshot()
    x = page.locator("#beam-grid input[data-axis=X]")
    table_paste(x.first, "0.5\t0\t0.01\n0\t0.1\t0.04")
    assert preview.screenshot() != straight
    page.click("#beam-array-mode")
    array, apply = page.locator(
        "#beam-array"), page.locator("#beam-shape-apply")
    assert json.loads(array.input_value()) == [[.5, 0, .01], [0, .1, .04]]
    array.fill("[[0,0,-1],[0,0,0]]")
    expect(apply).to_be_disabled()
    array.fill("[[0.5,0,0.01],[0,0.1,0.04]]")
    apply.click()
    page.fill("[data-param=elements]", "3")
    page.press("[data-param=elements]", "Enter")
    page.click("#edit-beam-shape")
    x.first.fill("5")
    page.click("#beam-strains")
    page.click("#beam-array-mode")
    expected = [[.5, 0, .01], [.25, .05, .025], [0, .1, .04]]
    np.testing.assert_allclose(json.loads(array.input_value()), expected)
    page.click("#beam-clear-strains")
    expect(page.locator("#beam-mode")).to_have_text("未指定")
    page.click("#beam-rotations")
    assert json.loads(array.input_value())[0] == [5, 0, 0]
    page.click("#beam-strains")
    array.fill(json.dumps(expected))
    apply.click()
    page.keyboard.press("Control+s")
    page.fill("#dirname", "beam-strain")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    saved = json.loads((server[0] / "beam-strain/diagram.json").read_bytes())
    params = saved["blocks"][0]["parameters"]
    np.testing.assert_allclose(params["initialStrains"], expected)
    assert params["initialRotations"][0][0] == math.radians(5)


def test_elevator_shape_editor_preserves_untouched_angles(page, server):
    page.set_viewport_size({"width": 1024, "height": 680})
    choose_example(page, "elevator")
    page.locator("#drawing .block-name", has_text="Cable").click()
    page.click("#edit-beam-shape")
    expect(page.locator("#beam-shape-apply")).to_be_in_viewport()
    expect(page.locator("#beam-shape-preview")).to_be_in_viewport()
    source = next(b for b in _load_example("elevator")
                  ["blocks"] if b["name"] == "Cable")
    rotations = source["parameters"]["initialRotations"]
    expect(page.locator("#beam-grid tbody tr")).to_have_count(len(rotations))
    page.locator("#beam-grid [data-axis=X]").last.fill("5")
    page.click("#beam-shape-apply")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "beam-edit-one")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    saved = json.loads((server[0] / "beam-edit-one/diagram.json").read_bytes())
    params = next(b["parameters"]
                  for b in saved["blocks"] if b["name"] == "Cable")
    rotations[-1][0] = math.radians(5)
    assert params["initialRotations"] == rotations
    assert params["initialStrains"] == source["parameters"]["initialStrains"]


def test_beam_shape_clipboard_buttons_and_keyboard_fallback(page):
    # Avoid permissions prompts and shared system clipboard state on CI workers.
    page.evaluate("""() => {
        Object.defineProperty(navigator, "clipboard", { value: {
            writeText: async value => window.clip = value,
            readText: async () => window.clip
        }});
    }""")
    page.click("[data-type=FlexibleBeam]")
    page.fill("[data-param=elements]", "2")
    page.press("[data-param=elements]", "Enter")
    page.click("#edit-beam-shape")
    page.evaluate("window.clip = '0,30,5\\n0,15,0'")
    page.click("#beam-paste")
    expect(page.locator("#beam-grid [data-axis=Y]").first).to_have_value("30")
    page.click("#beam-copy")
    assert page.evaluate("window.clip") == "0\t30\t5\n0\t15\t0"
    page.click("#beam-array-mode")
    page.click("#beam-copy")
    assert json.loads(page.evaluate("window.clip")) == [[0, 30, 5], [0, 15, 0]]
    page.evaluate(
        "() => { navigator.clipboard.readText = async () => { throw Error('denied') } }")
    page.click("#beam-paste")
    array = page.locator("#beam-array")
    expect(array).to_be_focused()
    expect(page.locator("#beam-hint")).to_contain_text("Ctrl+V")
    assert array.evaluate(
        "a => a.selectionStart === 0 && a.selectionEnd === a.value.length")
    array.fill("[[1,2,3]]")
    expect(page.locator("#beam-shape-apply")).to_be_disabled()
    array.fill("[[0,0,45],[0,0,25]]")
    page.click("#beam-table-mode")
    expect(page.locator("#beam-grid [data-axis=Z]").last).to_have_value("25")
