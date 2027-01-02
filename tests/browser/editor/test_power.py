"""Power network ports, user-facing quantities and configuration choices."""

import json
from math import pi

import pytest

from tests.browser.editor.helpers import switch_language
from tests.browser.helpers import choose_example, expect


def test_three_phase_source_and_load_modes(page, server, place):
    source = place("ThreePhaseVoltageSource", 125, 230)
    expect(source.locator("[data-pin=abc]")
           ).to_have_attribute("transform", "translate(60 0)")
    expect(source.locator("[data-pin=n]")
           ).to_have_attribute("data-domain", "electrical")
    expect(page.locator("[data-param=phase] + span")).to_have_text("deg")
    expect(page.locator("[data-read=P]")).to_have_count(0)
    page.fill("[data-param=phase]", "45")
    page.check("[data-write=V]")
    analysis = page.locator("[data-param=steadyState]")
    expect(analysis.locator("option")).to_have_text(["通常（過渡解析）", "フェーザ解析"])
    analysis.select_option("1")
    expect(analysis).to_have_value("0")
    expect(page.locator("#toast")).to_contain_text("Write")
    page.uncheck("[data-write=V]")
    analysis.select_option("1")
    expect(page.locator("#inspector [data-write]")).to_have_count(0)
    expect(page.locator("[data-read=ia]")).to_be_visible()

    delta = place("DeltaConnectedLoad", 530, 230)
    expect(delta.locator("[data-pin]")).to_have_count(1)
    expect(page.locator(".controller-io")).to_contain_text("a–b 間電圧")
    expect(page.locator("[data-initial] + span")
           ).to_have_text(["A", "A", "A", "V", "V", "V"])
    mode = page.locator("[data-param=mode]")
    expect(mode.locator("option")).to_have_text(["直列", "並列", "定格電力で指定（並列）"])
    mode.select_option("1")
    page.fill("[data-param=L]", "0.02")
    page.press("[data-param=L]", "Enter")
    expect(delta.locator(".block-value")).to_have_text("R ∥ L")
    mode.select_option("2")
    expect(page.locator("[data-param=L]")).to_have_count(0)
    page.fill("[data-param=Q]", "-200")
    mode.select_option("0")
    expect(page.locator("[data-param=Q]")).to_have_count(0)
    expect(page.locator("[data-param=L]")).to_have_value("0.02")
    mode.select_option("2")
    expect(page.locator("[data-param=Q]")).to_have_value("-200")
    expect(page.locator("#inspector [data-write]")).to_have_count(0)
    source.locator("[data-pin=abc]").drag_to(delta.locator("[data-pin=abc]"))
    expect(page.locator(
        "#drawing .wire[data-domain=threePhase]")).to_have_count(1)
    page.keyboard.press("Control+s")
    page.fill("#dirname", "delta")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    data = json.loads((server[0] / "delta/diagram.json").read_bytes())
    source, delta = data["blocks"]
    assert source["parameters"]["steadyState"] == 1
    assert source["parameters"]["phase"] == pytest.approx(pi / 4)
    assert delta["parameters"]["mode"] == 2 and delta["parameters"]["Q"] == -200


def test_transmission_line_and_rlc_properties(page, place):
    page.fill("#search", "送電路")
    expect(page.locator("#library-tree .tile")).to_have_count(2)
    line = place("TransmissionLine", 130, 250)
    expect(line.locator("[data-domain=electrical][data-pin]")).to_have_count(4)
    expect(line.locator(".pin-label")).to_have_text(["p1", "n1", "p2", "n2"])
    expect(page.locator("[data-read=i2]")).to_have_count(1)
    expect(page.locator("[data-param=tap]")).to_have_count(0)
    line = place("ThreePhaseTransmissionLine", 330, 250)
    expect(line.locator("[data-domain=threePhase][data-pin]")).to_have_count(2)
    expect(page.locator("[data-param=tap]")).to_have_value("1")
    expect(page.locator("[data-param=R] + span")).to_have_text("Ω/m")
    expect(page.locator("[data-read=ia2]")).to_have_count(1)
    sections = page.locator("[data-param=sections]")
    for value in ("0", "1.5", "33"):
        sections.fill(value)
        sections.press("Enter")
        expect(sections).to_have_attribute(
            "data-error", "editor.invalid.lineSections")
    sections.fill("2")
    page.select_option("[data-param=model]", "1")
    switch_language(page, "en")
    expect(page.locator("[data-param=model] option:checked")
           ).to_have_text("L section")
    page.fill("#search", "")
    load = place("WyeConnectedLoad", 540, 250)
    expect(load.locator("[data-pin=n]")
           ).to_have_attribute("data-domain", "electrical")
    rlc = place("ThreePhaseRLC", 330, 460)
    expect(page.locator("[data-param=mode] option")
           ).to_have_text(["Series", "Parallel"])
    rlc.locator("[data-pin=out]").drag_to(load.locator("[data-pin=abc]"))
    expect(page.locator(
        "#drawing .wire[data-domain=threePhase]")).to_have_count(1)


def test_ieee_network_is_editable_and_plottable(page):
    choose_example(page, "ieee_39_bus")
    expect(page.locator("#drawing .block")).to_have_count(75)
    expect(page.locator("#inspector")).to_contain_text("フェーザ解析")
    page.click("#drawing [data-id=Gen30] .block-name")
    expect(page.locator("[data-param=steadyState]")).to_have_value("1")
    page.click("#drawing [data-id=Load03] .block-name")
    expect(page.locator("[data-param=mode]")).to_have_value("2")
    page.click("#run")
    page.fill("#dirname", "ieee-39")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=20000)
    with page.context.expect_page() as opened:
        page.click("#viewer-link")
    viewer = opened.value
    expect(viewer.locator("#phasor-table")).to_be_visible()
    expect(viewer.locator("#phasor-table tbody tr")).to_have_count(6)
    viewer.click("#clear")
    block = viewer.locator('#list [data-block="Line01_02"]')
    expect(block).to_have_attribute("data-domain", "threePhase")
    viewer.fill("#filter", "受電端 a 相電圧")
    expect(block.locator(".signal:visible small")
           ).to_have_text(["受電端 a 相電圧 [V]"])
    block.locator('input[value="Line01_02_va2"]').check()
    expect(viewer.locator("#phasor-table tbody tr")
           ).to_have_attribute("data-signal", "Line01_02_va2")
    viewer.click("#show-waveforms")
    expect(viewer.locator(".plot-heading h3")).to_have_text("受電端 a 相電圧 [V]")
    viewer.close()
