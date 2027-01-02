"""Project-local Body imports use the same file in the editor and on disk."""

import json
from shutil import copyfile

import pytest

from tests import ROOT
from tests.browser.editor.helpers import switch_language
from tests.browser.helpers import expect, file_command

EXPORTS = ROOT / "src/python_modelica/examples/Quadcopter_3D_model/Exports"


def test_imported_body_preview_and_first_save(page, server):
    page.click("[data-type=Body]")
    contact = page.locator("select[data-param=contactShape]")
    expect(contact).to_have_count(0)
    page.select_option("[data-param=shape]", label="インポート")
    expect(contact).to_have_value("0")
    expect(contact.locator("option")).to_have_text(
        ["凸包近似", "路面メッシュ", "三角形メッシュ"])
    contact.select_option(label="路面メッシュ")
    expect(page.locator(
        "[data-i18n='editor.mb.roadSurfaceHint']")).to_contain_text("60°")
    path = page.locator("#mesh-path")
    for invalid in ["../model.obj", "/model.stl", "model.gltf"]:
        path.fill(invalid)
        path.press("Enter")
        expect(path).to_have_attribute("data-error", "editor.invalid.meshPath")
    path.fill("./Quadcopter_3D_model/Exports/Prop_FL_CW.fbx")
    # Ctrl+S commits the path. The save must wait for the metadata response.
    path.press("Control+s")
    page.fill("#dirname", "imported-prop")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    folder = server[0] / "imported-prop"
    block, = json.loads((folder / "diagram.json").read_bytes())["blocks"]
    assert block["mesh"] == "./Quadcopter_3D_model/Exports/Prop_FL_CW.fbx"
    assert block["parameters"]["contactShape"] == 1
    assert (folder / block["mesh"]).read_bytes() == (EXPORTS /
                                                     "Prop_FL_CW.fbx").read_bytes()
    for axis in "XYZ":
        field = page.locator(f"[data-param=length{axis}]")
        expect(field).not_to_be_editable()
        assert float(field.input_value()) == pytest.approx(
            block["parameters"]["length" + axis])
        expect(page.locator(
            f"[data-param=r_CM_{axis.lower()}]")).to_have_value("0")

    page.click("#edit-attitude")
    expect(page.locator("#attitude-status")).to_be_hidden()
    canvas = page.locator("#attitude-preview")
    original = canvas.screenshot()
    page.fill("[data-rotation=roll]", "90")
    page.click("#attitude-from-initial")
    assert canvas.screenshot() != original
    page.click("#attitude-cancel")
    switch_language(page, "en")
    expect(page.locator("[data-param=shape] option:checked")
           ).to_have_text("Import")
    expect(contact.locator("option")).to_have_text(
        ["Convex Hull", "Road Surface", "Triangle Mesh"])
    expect(contact).to_have_value("1")
    page.select_option("[data-param=shape]", "0")
    expect(contact).to_have_count(0)
    expect(path).to_have_count(0)
    expect(page.locator("[data-param=lengthX]")).to_be_editable()
    page.keyboard.press("Control+s")
    expect(page.locator("#status")).to_contain_text("Saved")
    block, = json.loads((folder / "diagram.json").read_bytes())["blocks"]
    assert "mesh" not in block
    assert block["parameters"]["contactShape"] == 0


def test_imported_body_file_change_preserves_center_and_reopens(page, server):
    page.click("[data-type=Body]")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "mesh-change")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    models = server[0] / "mesh-change/models"
    models.mkdir()
    page.select_option("[data-param=shape]", "3")
    page.select_option("[data-param=contactShape]", label="三角形メッシュ")
    page.fill("[data-param=r_CM_z]", "0.025")
    path = page.locator("#mesh-path")
    for ext in ("obj", "stl", "glb"):
        copyfile(EXPORTS / f"Prop_FL_CW.{ext}", models / f"prop.{ext}")
        path.fill(f"./models/prop.{ext}")
        path.press("Enter")
        expect(path).to_have_attribute("title", f"./models/prop.{ext}")
        expect(page.locator("[data-param=r_CM_z]")).to_have_value("0.025")
        assert float(page.input_value(
            "[data-param=lengthZ]")) == pytest.approx(0.0115, abs=1e-6)
    path.fill("./models/missing.fbx")
    path.press("Enter")
    expect(page.locator("#toast")).to_contain_text("missing.fbx が見つかりません")
    expect(path).to_have_value("./models/prop.glb")
    page.keyboard.press("Control+s")
    expect(page.locator("#status")).to_contain_text("保存済み")
    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="mesh-change").click()
    page.click("#submit")
    page.click("#drawing .block-name")
    expect(path).to_have_value("./models/prop.glb")
    expect(page.locator("[data-param=contactShape]")).to_have_value("2")
    expect(page.locator("[data-param=r_CM_z]")).to_have_value("0.025")
