"""Commented blocks stay editable but have no physical effect."""

import json

import numpy as np

from tests.browser.editor.helpers import load_rc, switch_language
from tests.browser.helpers import expect, file_command
from tests.support.circuits import circuit


def test_comment_excludes_one_parallel_branch_and_restores_it_after_reopen(page, server):
    diagram = circuit("V1", "GND1", "R1", "R2", wires=[
        ("V1.n", "GND1.p"), ("V1.p", "R1.p"), ("R1.n", "V1.n"),
        ("V1.p", "R2.p"), ("R2.n", "V1.n"),
    ])
    diagram["settings"]["end_time"] = .01
    for block, x in zip(diagram["blocks"], [-220, -220, 0, 220], strict=True):
        ground = block["type"] == "Ground"
        block.update(x=x, y=-200 if ground else 0,
                     rotation=0 if ground else 270)
    page.set_input_files("#import-input", {
        "name": "parallel.json", "mimeType": "application/json", "buffer": json.dumps(diagram).encode(),
    })
    resistor = page.locator("#drawing [data-id=R2] .block-name")
    resistor.click()
    page.keyboard.press("Control+Shift+x")
    expect(page.locator("#drawing .commented.block .block-name")).to_have_text("R2")
    expect(page.locator("#drawing .wire.commented")).to_have_count(2)
    expect(page.locator("#inspector .comment-note")).to_contain_text("コメント化")
    page.click("#drawing [data-id=R1] .block-name")
    expect(page.locator("#inspector .target-link",
           has_text="R2.")).to_have_count(0)
    page.click("#run")
    page.fill("#dirname", "commented-branch")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    folder = server[0] / "commented-branch"
    saved = json.loads((folder / "diagram.json").read_bytes())
    assert saved["connections"] == diagram["connections"]
    assert saved["blocks"][-1] == dict(diagram["blocks"][-1], commented=True)
    with np.load(folder / "result.npz", allow_pickle=False) as result:
        assert "R2_i" not in result
        np.testing.assert_allclose(result["V1_i"], -.12)

    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="commented-branch").click()
    page.click("#submit")
    resistor.click()
    page.click("[data-menu=Edit]")
    action = page.locator("#menu [data-action=comment]")
    expect(action).to_contain_text("コメント解除")
    action.click()
    expect(page.locator("#drawing .commented")).to_have_count(0)
    expect(page.locator("#status")).to_contain_text("未保存")
    page.click("#run")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    saved = json.loads((folder / "diagram.json").read_bytes())
    assert saved["blocks"][-1]["commented"] is False
    with np.load(folder / "result.npz", allow_pickle=False) as result:
        np.testing.assert_allclose(result["R2_i"], .12)
        np.testing.assert_allclose(result["V1_i"], -.24)


def test_comment_selection_is_one_edit_and_ignores_fields_and_auto_repeat(page):
    load_rc(page)
    commented = page.locator("#drawing .block.commented")
    page.click("[data-menu=Edit]")
    expect(page.locator("#menu [data-action=comment]")).to_be_disabled()
    page.click("#drawing [data-id=R1]")
    page.press("#block-name", "Control+Shift+x")
    expect(commented).to_have_count(0)
    page.focus("#canvas")
    page.keyboard.press("Control+Alt+x")
    expect(commented).to_have_count(0)
    for key in ("Control", "Shift", "x", "x"):
        page.keyboard.down(key)
    for key in ("x", "Shift", "Control"):
        page.keyboard.up(key)
    expect(commented).to_have_count(1)
    page.keyboard.press("Control+a")
    page.keyboard.press("Control+Shift+x")
    expect(commented).to_have_count(4)
    page.keyboard.press("Control+z")
    expect(commented.locator(".block-name")).to_have_text("R1")
    page.keyboard.press("Control+y")
    expect(commented).to_have_count(4)
    page.keyboard.press("Control+Shift+x")
    expect(commented).to_have_count(0)


def test_comments_on_subsystems_and_ports_affect_both_levels(page, place):
    fixed = place("Fixed", 150, 250)
    body = place("Body", 470, 250)
    fixed.locator(
        "[data-pin=frame_b]").drag_to(body.locator("[data-pin=frame_a]"))
    force = place("WorldForce", 470, 420)
    force.locator(".block-name").click()
    body.locator(".block-name").click(modifiers=["Shift"])
    page.keyboard.press("g")
    page.keyboard.press("Control+Shift+x")
    subsystem = page.locator("#drawing .subsystem")
    expect(page.locator("#drawing .wire.commented")).to_have_count(1)
    subsystem.dblclick()
    expect(page.locator("#level-name")).to_contain_text("コメント化")
    page.locator("#drawing .block-name", has_text="Body1").click()
    expect(page.locator("#inspector .comment-note")).to_contain_text("上位")
    page.keyboard.press("Escape")
    fixed.locator(".block-name").click()
    expect(page.locator("#inspector")).not_to_contain_text("固定するボディ")
    subsystem.click()
    page.keyboard.press("Control+Shift+x")
    fixed.locator(".block-name").click()
    expect(page.locator("#inspector")).to_contain_text("Subsystem1.Body1")
    port = page.locator("#inspector .target-link").inner_text().split(".")[-1]
    subsystem.dblclick()
    page.locator("#drawing .port .block-name", has_text=port).click()
    page.keyboard.press("Control+Shift+x")
    switch_language(page, "en")
    expect(page.locator("#inspector .comment-note")
           ).to_contain_text("commented out")
    page.keyboard.press("Escape")
    expect(page.locator("#drawing .wire.commented")).to_have_count(1)
    fixed.locator(".block-name").click()
    expect(page.locator("#inspector")).not_to_contain_text("Subsystem1.Body1")
    page.keyboard.press("Control+z")
    expect(page.locator("#inspector")).to_contain_text("Subsystem1.Body1")
