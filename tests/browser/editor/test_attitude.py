"""Body orientation edits in the inspector and the 3D preview dialog."""

import json

import numpy as np

from tests.browser.editor.helpers import switch_language
from tests.browser.helpers import expect
from tests.support.circuits import circuit


def check_preview(page, expected):
    values = [float(page.text_content(f"[data-result=q{k}]")) for k in "wxyz"]
    np.testing.assert_allclose(values, expected, atol=5e-5)


def check_inspector(page, expected):
    values = [float(page.input_value(f"[data-initial=q{k}]")) for k in "wxyz"]
    np.testing.assert_allclose(values, expected, atol=1e-12)


def test_body_rotations_compose_in_world_axes_and_commit_as_one_edit(page):
    page.click("[data-type=Body]")
    for k in "wxyz":
        expect(page.locator(f"[data-initial=q{k}]")).not_to_be_editable()
    page.click("#edit-attitude")
    mode = page.locator("#attitude-mode")
    expect(mode.locator("option")).to_have_text(
        ["オイラー角", "回転ベクトルと回転角", "クオータニオン"])
    preview = page.locator("#attitude-preview")
    original = preview.screenshot()
    mode.select_option("euler")
    page.fill("[data-rotation=roll]", "90")
    page.click("#attitude-from-initial")
    check_preview(page, [np.sqrt(.5), np.sqrt(.5), 0, 0])
    assert preview.screenshot() != original

    # A world Y rotation after an X rotation gives a negative Z component.
    mode.select_option("axis")
    page.fill("[data-rotation=x]", "0")
    page.fill("[data-rotation=y]", "3")
    page.fill("[data-rotation=angle]", "90")
    page.click("#attitude-from-current")
    combined = [.5, .5, .5, -.5]
    check_preview(page, combined)
    check_inspector(page, [1, 0, 0, 0])
    page.click("#attitude-apply")
    check_inspector(page, combined)
    page.keyboard.press("Control+z")
    check_inspector(page, [1, 0, 0, 0])
    page.keyboard.press("Control+y")
    check_inspector(page, combined)

    page.click("#edit-attitude")
    check_preview(page, combined)
    mode.select_option("euler")
    page.fill("[data-rotation=yaw]", "90")
    page.click("#attitude-from-initial")
    check_preview(page, [np.sqrt(.5), 0, 0, np.sqrt(.5)])
    page.click("#attitude-reset")
    check_preview(page, [1, 0, 0, 0])
    page.click("#attitude-cancel")
    check_inspector(page, combined)


def test_reset_view_preserves_body_orientation_and_pending_input(page):
    page.click("[data-type=Body]")
    page.click("#edit-attitude")
    page.fill("[data-rotation=roll]", "90")
    page.click("#attitude-from-initial")
    page.fill("[data-rotation=yaw]", "25")
    canvas = page.locator("#attitude-preview")
    original = canvas.screenshot()
    canvas.drag_to(canvas, source_position={
                   "x": 90, "y": 90}, target_position={"x": 200, "y": 160})
    assert canvas.screenshot() != original
    page.get_by_role("button", name="視点を戻す").click()
    assert canvas.screenshot() == original
    check_preview(page, [np.sqrt(.5), np.sqrt(.5), 0, 0])
    expect(page.locator("[data-rotation=yaw]")).to_have_value("25")
    expect(page.locator("#attitude-apply")).to_be_disabled()


def test_invalid_rotations_leave_the_current_quaternion_unchanged(page):
    page.click("[data-type=Body]")
    page.select_option("[data-param=shape]", "2")
    switch_language(page, "en")
    page.click("#edit-attitude")
    page.select_option("#attitude-mode", "quaternion")
    for i, value in enumerate([2, 2, -2, 2]):
        page.fill(f"[data-rotation=q{i}]", str(value))
    page.click("#attitude-from-initial")
    normalized = [.5, .5, -.5, .5]
    check_preview(page, normalized)
    for mode, keys in [("quaternion", ["q0", "q1", "q2", "q3"]), ("axis", ["x", "y", "z"])]:
        page.select_option("#attitude-mode", mode)
        if mode == "axis":
            page.fill("[data-rotation=angle]", "45")
        for key in keys:
            page.fill(f"[data-rotation={key}]", "0")
        page.click("#attitude-from-initial")
        expect(page.locator("#attitude-error")).to_be_visible()
        check_preview(page, normalized)
    page.keyboard.press("Escape")
    expect(page.locator("#dialog")).to_be_hidden()
    check_inspector(page, [1, 0, 0, 0])


def test_imported_body_keeps_raw_inputs_until_a_rotation_is_applied(page):
    data = circuit("Body1")
    data["blocks"][0]["initial"] = dict(qw=.9, qx=.1, qy=.1, z=3)
    page.set_input_files("#import-input", {
        "name": "orientation.json", "mimeType": "application/json", "buffer": json.dumps(data).encode(),
    })
    page.click("#drawing .block-name")
    page.click("#edit-attitude")
    raw = np.array([.9, .1, .1, 0])
    check_preview(page, raw / np.linalg.norm(raw))
    page.click("#attitude-apply")
    check_inspector(page, raw)

    page.click("#edit-attitude")
    page.select_option("#attitude-mode", "quaternion")
    page.fill("[data-rotation=q2]", "")
    page.click("#attitude-from-initial")
    expect(page.locator("#attitude-error")).to_be_visible()
    expect(page.locator("#attitude-apply")).to_be_disabled()
    page.fill("[data-rotation=q2]", "0.1001")
    page.click("#attitude-from-initial")
    page.click("#attitude-apply")
    raw[2] = .1001
    check_inspector(page, raw / np.linalg.norm(raw))
    expect(page.locator("[data-initial=z]")).to_have_value("3")
