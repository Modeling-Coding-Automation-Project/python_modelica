"""Mechanical characteristic curves and variable-ratio transmission controls."""

import json

import pytest
from scipy.interpolate import PchipInterpolator

from tests.browser.editor.helpers import switch_language
from tests.browser.helpers import expect


def save_block(page, server, name):
    page.keyboard.press("Control+s")
    page.fill("#dirname", name)
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    return json.loads((server[0] / name / "diagram.json").read_bytes())["blocks"][0]


def probe(page, mode, fraction):
    chart = page.locator(f"#{mode}-chart rect").bounding_box()
    page.mouse.click(chart["x"] + fraction * chart["width"],
                     chart["y"] + chart["height"] / 2)
    x, _, _, y, _ = page.locator(
        f"#{mode}-preview output").inner_text().split()
    return float(x), float(y)


@pytest.mark.parametrize("kind,input_unit,effort_unit", [
    ("NonlinearTranslationalSpring", "m", "N"),
    ("NonlinearRotationalSpring", "rad", "N·m"),
    ("NonlinearTranslationalDamper", "m/s", "N"),
    ("NonlinearRotationalDamper", "rad/s", "N·m"),
])
def test_curve_editors_and_units(page, place, kind, input_unit, effort_unit):
    block = place(kind, 310, 240)
    spring = kind.endswith("Spring")
    expect(page.locator("[data-param=parameterization]")).to_have_value("0")
    expect(page.locator(
        "[data-param=interpolation], [data-param=extrapolation]")).to_have_count(0)
    expect(page.locator("[data-write]")).to_have_count(int(spring))
    if spring:
        expect(page.locator("[data-write=preload]")).to_have_count(1)
        expect(page.locator("[data-param=preload] + span")
               ).to_have_text("deg" if input_unit == "rad" else "m")
    page.click("#edit-polynomial-table")
    expect(page.locator("#polynomial-editor textarea")).to_have_count(1)
    page.fill("[data-param=coefficients]", "[1, 2, 0, 0, 0]")
    expect(page.locator("#polynomial-preview output")
           ).to_have_text(f"0.5 {input_unit} → 1 {effort_unit}")
    x, y = probe(page, "polynomial", .25)
    assert x < 0 and y == pytest.approx(x - 2 * x**2, rel=2e-5)
    page.fill("[data-param=coefficients]", "[0, 0, 0, 0, 0]")
    assert page.locator("#polynomial-apply").is_disabled() == spring
    page.click("#polynomial-cancel")
    page.select_option("[data-param=parameterization]", "1")
    expect(page.locator(
        "[data-param=symmetry], [data-read=interpolation], [data-write=extrapolation]")).to_have_count(0)
    expect(block.locator(".block-value")).to_contain_text("テーブル")
    switch_language(page, "en")
    expect(page.locator("#edit-mechanical-table")
           ).to_have_text("Edit lookup table")
    page.click("#edit-mechanical-table")
    expect(page.locator("#mechanical-chart circle title")).to_have_count(9)
    expect(page.locator("#mechanical-chart")
           ).to_contain_text(f"[{input_unit}]")
    expect(page.locator("#mechanical-preview h3")
           ).to_contain_text(f"[{effort_unit}]")
    page.click("#mechanical-cancel")


def test_asymmetric_polynomial_and_lookup_data_survive_mode_change(page, place, server):
    place("NonlinearRotationalSpring", 310, 240)
    page.select_option("[data-param=symmetry]", "1")
    page.click("#edit-polynomial-table")
    for invalid in ["[1, 2]", "[1, 0, 0, 0, 1e400]", "[2, 0, -1, 0, 0]"]:
        page.fill("[data-param=negativeCoefficients]", invalid)
        expect(page.locator("#polynomial-apply")).to_be_disabled()
    page.fill("[data-param=coefficients]", "[1, 0, 3, 0, 0]")
    page.fill("[data-param=negativeCoefficients]", "[4, -1, 2, 0, 0]")
    page.fill("#polynomial-range", "2")
    expect(page.locator("#polynomial-preview output")
           ).to_have_text("1 rad → 4 N·m")
    x, y = probe(page, "polynomial", .25)
    assert x < 0 and y == pytest.approx(4 * x + x**2 + 2 * x**3, rel=2e-5)
    page.click("#polynomial-apply")
    page.select_option("[data-param=parameterization]", "1")
    page.click("#edit-mechanical-table")
    page.select_option("#mechanical-interpolation", "1")
    page.select_option("#mechanical-extrapolation", "2")
    for axis, row in [("[-1,1]", "[-1,1]"), ("[0,1,2]", "[1,2,3]"), ("[-1,1,1]", "[-1,2,3]"),
                      ("[-1,1,2]", "[0,1]"), ("[1,2,3]", "[3,1,1e400]")]:
        page.fill("[data-param=inputTable]", axis)
        page.fill("[data-param=effortTable]", row)
        expect(page.locator("#mechanical-error")).to_be_visible()
        expect(page.locator("#mechanical-apply")).to_be_disabled()
    page.fill("[data-param=inputTable]", "[-1, 1, 2]")
    page.fill("[data-param=effortTable]", "[-1, 3, 9]")
    # Include the automatic unloaded point in the preview, not the saved arrays.
    expect(page.locator("#mechanical-chart circle title")).to_have_count(4)
    curve = PchipInterpolator([-1, 0, 1, 2], [-1, 0, 3, 9])
    for fraction in [.15, .5, .85]:
        x, y = probe(page, "mechanical", fraction)
        assert y == pytest.approx(float(curve(x)), rel=2e-5)
    page.select_option("#mechanical-interpolation", "0")
    x, y = probe(page, "mechanical", .5)
    assert y == pytest.approx(3 * x, rel=2e-5)
    page.select_option("#mechanical-interpolation", "1")
    page.click("#mechanical-apply")
    expect(page.locator("[data-param=interpolation]")).to_have_value("1")
    expect(page.locator("[data-param=extrapolation]")).to_have_value("2")
    page.click("#edit-mechanical-table")
    page.click("#mechanical-reset")
    expect(page.locator("#mechanical-chart circle title")).to_have_count(9)
    expect(page.locator("#mechanical-interpolation")).to_have_value("0")
    page.click("#mechanical-cancel")
    saved = save_block(page, server, "nonlinear-curves")["parameters"]
    assert saved["symmetry"] == saved["parameterization"] == saved["interpolation"] == 1
    assert saved["extrapolation"] == 2
    assert saved["coefficients"] == [1, 0, 3, 0,
                                     0] and saved["negativeCoefficients"] == [4, -1, 2, 0, 0]
    assert saved["inputTable"] == [-1, 1,
                                   2] and saved["effortTable"] == [-1, 3, 9]


def test_linear_table_needs_a_third_point_before_switching_to_smooth(page, place):
    place("NonlinearTranslationalDamper", 310, 240)
    page.select_option("[data-param=parameterization]", "1")
    page.click("#edit-mechanical-table")
    page.fill("[data-param=inputTable]", "[1,2]")
    page.fill("[data-param=effortTable]", "[10,30]")
    expect(page.locator("#mechanical-chart circle title")).to_have_count(3)
    page.click("#mechanical-apply")
    page.select_option("[data-param=interpolation]", "1")
    expect(page.locator("[data-param=interpolation]")).to_have_value("0")
    expect(page.locator("#toast")).to_contain_text("3 点以上")


def test_variable_ratio_transmission_controls(page, place, server):
    block = place("VariableRatioTransmission", 310, 240)
    expect(page.locator(
        "[data-param=efficiency], [data-param=powerThreshold]")).to_have_count(0)
    expect(page.locator("[data-param=muB], [data-param=muF]")).to_have_count(2)
    expect(page.locator(
        "[data-write=losses], [data-write=reverse]")).to_have_count(0)
    for name in ("wB", "wF", "tauF", "twist", "lossPower", "reverse", "losses"):
        expect(page.locator(f"[data-read={name}]")).to_have_count(1)
    expect(page.locator("[data-initial=tau] + span")).to_have_text("N·m")
    expect(page.locator("#inspector")).to_contain_text("−tau / kp")
    page.select_option("[data-param=reverse]", "1")
    page.select_option("[data-param=losses]", "1")
    expect(page.locator(
        "[data-param=powerThreshold] + span")).to_have_text("W")
    page.fill("[data-param=efficiency]", "0.92")
    page.press("[data-param=efficiency]", "Enter")
    page.fill("[data-param=ratio]", "-2")
    page.press("[data-param=ratio]", "Enter")
    expect(block.locator(".block-value")).to_have_text("ratio = -2")
    page.check("[data-write=ratio]")
    saved = save_block(page, server, "variable-ratio")
    assert saved["controller"]["write"] == ["ratio"]
    assert saved["parameters"]["efficiency"] == .92
    assert saved["parameters"]["losses"] == saved["parameters"]["reverse"] == 1
