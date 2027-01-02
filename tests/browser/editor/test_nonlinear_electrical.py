"""Editor and waveform behavior for nonlinear electrical components."""

import json

import numpy as np

from tests.browser.editor.helpers import switch_language
from tests.browser.helpers import expect
from tests.browser.viewer.helpers import filter_quantity


def test_channel_devices_have_distinct_symbols_and_editable_characteristics(page, place, server):
    paths = set()
    for x, kind, name, gain, threshold in [
        (130, "NChannelJFET", "NJFET1", "beta", -2.3),
        (340, "PChannelJFET", "PJFET1", "beta", 2),
        (550, "PChannelMOSFET", "PMOS1", "K", -1.4),
    ]:
        device = place(kind, x, 240)
        paths.add(device.locator(".symbol").get_attribute("d"))
        expect(device.locator(".block-name")).to_have_text(name)
        expect(device.locator(".block-value")
               ).to_have_text(f"Vth = {threshold} V")
        for pin, location in [("D", "0 -60"), ("G", "-60 0"), ("S", "0 60")]:
            lead = device.locator(f"[data-pin={pin}][data-domain=electrical]")
            expect(lead).to_have_attribute(
                "transform", f"translate({location})")
            expect(lead.locator(".pin-label")).to_have_text(pin)
        field = page.locator(f"[data-param={gain}]")
        expect(page.locator(
            f"[data-param={gain}] + span")).to_have_text("A/V²")
        field.fill("0")
        field.press("Enter")
        expect(field).to_have_attribute(
            "data-error", "editor.invalid.positive")
        field.fill("0.001")
        field.press("Enter")
        expect(page.locator("[data-initial=vGS] + span")).to_have_text("V")
        expect(page.locator("[data-read=iG]")
               ).to_have_count(0 if kind == "PChannelMOSFET" else 1)
        if kind == "PChannelMOSFET":
            expect(page.locator("[data-param=Goff] + span")).to_have_text("S")
        else:
            expect(page.locator("[data-initial=iG] + span")).to_have_text("A")
        page.check("[data-read=i]")
        page.check("[data-read=vGS]")
        page.check("[data-write=Vth]")
    assert len(paths) == 3
    page.keyboard.press("Control+s")
    page.fill("#dirname", "fet-channels")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    diagram = json.loads(
        (server[0] / "fet-channels/diagram.json").read_bytes())
    for block in diagram["blocks"]:
        gain = "K" if block["type"] == "PChannelMOSFET" else "beta"
        assert block["parameters"][gain] == .001
        assert block["controller"] == {"read": ["i", "vGS"], "write": ["Vth"]}


def test_nonlinear_transformer_exposes_initial_currents_for_active_windings(page, place):
    device = place("NonlinearTransformer", 320, 260)
    expect(device.locator(".block-name")).to_have_text("NTr1")
    expect(device.locator(".pin-label")).to_have_text(["p1", "n1", "p2", "n2"])
    expect(device.locator("[data-pin]")).to_have_count(4)
    expect(page.locator("[data-initial=flux] + span")).to_have_text("Wb")
    expect(page.locator("[data-initial=i1] + span")).to_have_text("A")
    expect(page.locator("[data-initial=i2]")).to_have_count(0)
    for key in ("v1", "i1", "v2", "i2", "flux", "iMag"):
        expect(page.locator(f"[data-read={key}]")).to_have_count(1)
    expect(page.locator("[data-write=L2]")).to_have_count(0)
    page.fill("[data-param=L2]", "0.0001")
    page.press("[data-param=L2]", "Enter")
    expect(page.locator("[data-initial=i2] + span")).to_have_text("A")
    page.fill("[data-param=N2]", "50")
    page.press("[data-param=N2]", "Enter")
    expect(device.locator(".block-value")).to_contain_text("100:50")
    switch_language(page, "en")
    expect(page.locator("#inspector")).to_contain_text("Magnetizing current")


def test_magnetization_curve_preview_validation_and_saved_vectors(page, place, server):
    place("NonlinearInductor", 320, 240)
    mode = page.locator("[data-param=coreMode]")
    expect(page.locator(
        "[data-write=coreMode], [data-write$=Table], [data-read$=Table]")).to_have_count(0)
    expect(page.locator("#edit-core-table")).to_have_count(0)
    mode.select_option("1")
    expect(page.locator("[data-param=Lsat]")).to_have_count(0)
    page.click("#edit-core-table")
    page.fill("[data-param=currentTable]", "[0, 1, 2]")
    expect(page.locator("#core-error")).to_be_visible()
    expect(page.locator("#core-apply")).to_be_disabled()
    page.fill("[data-param=fluxTable]", "[0, 2.e-5, 2.5e-5]")
    # Mirror the positive knots through the origin, leaving the input arrays unchanged.
    expect(page.locator("#core-chart circle title")).to_have_count(5)
    expect(page.locator("#core-preview output")
           ).to_have_text("1 A → 0.00002 Wb")
    page.click("#core-apply")
    mode.select_option("2")
    expect(page.locator("[data-param=coreArea] + span")).to_have_text("m²")
    page.click("#edit-core-table")
    page.fill("[data-param=fieldTable]", "[-500, 0, 500]")
    page.fill("[data-param=densityTable]", "[-1.2, 0, 0]")
    expect(page.locator("#core-apply")).to_be_disabled()
    page.fill("[data-param=densityTable]", "[-1.2, 0, 1.2]")
    expect(page.locator("#core-chart circle title")).to_have_count(3)
    box = page.locator("#core-chart rect").bounding_box()
    page.mouse.click(box["x"] + .75 * box["width"],
                     box["y"] + box["height"] / 2)
    field, _, _, density, _ = page.locator(
        "#core-preview output").inner_text().split()
    np.testing.assert_allclose(
        [float(field), float(density)], [250, .6], rtol=.02)
    page.click("#core-apply")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "magnetic-tables")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    diagram = json.loads(
        (server[0] / "magnetic-tables/diagram.json").read_bytes())
    parameters = diagram["blocks"][0]["parameters"]
    assert parameters["coreMode"] == 2
    assert parameters["fluxTable"] == [0, 2e-5, 2.5e-5]
    assert parameters["densityTable"] == [-1.2, 0, 1.2]


def test_nonlinear_inductor_core_flux_in_waveform_viewer(page, place, server):
    page.fill("[data-setting=time_step]", "0.0001")
    page.fill("[data-setting=end_time]", "0.001")
    supply = place("ConstantVoltage", 150, 250, rotate=True)
    page.fill("[data-param=V]", "0.01")
    ground = place("Ground", 150, 430)
    device = place("NonlinearInductor", 400, 250, rotate=True)
    expect(device.locator(".block-name")).to_have_text("NL1")
    expect(page.locator("[data-initial=flux] + span")).to_have_text("Wb")
    expect(page.locator("[data-initial=iMag]")).to_have_count(0)
    expect(page.locator("[data-read=iMag]")).to_have_count(1)
    saturated = page.locator("[data-param=Lsat]")
    saturated.fill("1")
    saturated.press("Enter")
    expect(saturated).to_have_attribute(
        "data-error", "editor.invalid.saturatedInductance")
    saturated.press("Escape")
    for pin in ("p", "n"):
        supply.locator(
            f"[data-pin={pin}]").drag_to(device.locator(f"[data-pin={pin}]"))
    ground.locator("[data-pin=p]").drag_to(supply.locator("[data-pin=n]"))
    page.click("#run")
    page.fill("#dirname", "nonlinear-core")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    with np.load(server[0] / "nonlinear-core/result.npz", allow_pickle=False) as result:
        np.testing.assert_allclose(
            result["NL1_flux"], .01 * result["time"] / 10)
    with page.context.expect_page() as opened:
        page.click("#viewer-link")
    viewer = opened.value
    signals = viewer.locator('#list [data-block="NL1"]')
    filter_quantity(viewer, "coreFlux")
    expect(signals.locator(".signal:visible small")).to_have_text("磁束 [Wb]")
    signals.locator('input[value="NL1_flux"]').check()
    expect(viewer.locator(".plot-heading h3")).to_have_text("磁束 [Wb]")
    filter_quantity(viewer, "i")
    expect(signals.locator(".signal:visible small")
           ).to_have_text(["電流 [A]", "巻線電流 [A]"])
    viewer.close()
