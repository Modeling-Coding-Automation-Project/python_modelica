"""Gas composition editor, graph preview, history and gas block ports."""

import json

import numpy as np

from tests.browser.editor.helpers import switch_language
from tests.browser.helpers import expect, file_command


def test_gas_properties_preview_and_round_trip(page, server):
    page.click("#edit-gas")
    popup = page.locator("#gas-editor")
    expect(popup.locator('[name="name"]')).to_have_count(3)
    expect(popup.locator("[name=fraction]")).to_have_count(3)
    expect(popup.locator("[name=R]")).to_have_count(3)
    temperature = popup.locator("[name=probeT]")
    temperature.fill("300")
    cp = popup.locator("[data-property=cp]")
    expect(cp).to_contain_text("1002.098")
    expect(popup.locator("[data-property=R]")).to_contain_text("280.4718")
    expect(popup.locator("#gas-chart polyline")).to_have_count(1)
    expect(popup.locator("#gas-properties dd")).to_have_count(7)
    popup.locator("[name=probeP]").fill("202650")
    expect(popup.locator("[data-property=density]")).to_contain_text("2.408")
    popup.locator("[name=fraction]").first.fill(".5")
    expect(popup.locator("#gas-error")).to_be_visible()
    expect(page.locator("#gas-apply")).to_be_disabled()
    expect(cp).to_have_count(0)
    popup.locator("[name=fraction]").nth(1).fill(".4")
    popup.locator("[name=R]").first.fill("300")
    popup.locator('[name="name"]').first.fill("Test gas")
    temperature.fill("900")
    popup.locator("#gas-component").select_option("1")
    knots = popup.locator("tbody:visible")
    knot = knots.locator("[name=cp]").nth(8)
    knot.fill("100")
    expect(popup.locator("#gas-error")).to_contain_text("O2")
    knot.fill("1200")
    # 0.5 * 1145.530 + 0.4 * 1200 + 0.1 * 1204.254
    expect(cp).to_contain_text("1173.19")
    page.click("#gas-add")
    expect(page.locator("#gas-apply")).to_be_disabled()
    knots.locator("button").last.click()
    page.click("#gas-apply")
    summary = page.locator("#inspector .gas-summary")
    expect(summary).to_contain_text("Test gas 50%")
    page.keyboard.press("Control+z")
    expect(summary).to_contain_text("N2 75%")
    page.keyboard.press("Control+y")
    expect(summary).to_contain_text("Test gas 50%")
    page.click("#edit-gas")
    page.click("#gas-reset")
    expect(popup.locator('[name="name"]').first).to_have_value("N2")
    page.click("#gas-cancel")
    expect(summary).to_contain_text("Test gas 50%")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "mixture")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    settings = json.loads(
        (server[0] / "mixture/diagram.json").read_bytes())["settings"]
    assert set(settings["gas"]) == {"components"}
    components = settings["gas"]["components"]
    assert components[0]["R"] == 300
    assert components[1]["cp"][8] == [900, 1200]
    assert [c["fraction"] for c in components] == [.5, .4, .1]
    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="mixture").click()
    page.click("#submit")
    expect(summary).to_contain_text("Test gas 50%")
    switch_language(page, "en")
    page.get_by_role("button", name="Gas mixture properties").click()
    expect(popup).to_contain_text("Mixture properties")
    temperature.fill("900")
    expect(cp).to_contain_text("1173.19")


def test_gas_library_and_coupling_ports(page, place):
    page.fill("#search", "気体")
    expect(page.locator("#gas-blocks [data-type]")).to_have_count(8)
    place("GasReservoir", 90, 145)
    for kind, x in [("GasCompressor", 260), ("GasTurbine", 450)]:
        machine = place(kind, x, 145)
        expect(machine.locator("[data-pin=A]")
               ).to_have_attribute("data-domain", "gas")
        expect(machine.locator("[data-pin=p]")
               ).to_have_attribute("data-domain", "rotational")
        expect(page.locator("[data-read=power]")).to_have_count(1)
        if kind == "GasCompressor":
            efficiency = page.locator("[data-param=efficiency]")
            efficiency.fill("0")
            efficiency.press("Enter")
            expect(efficiency).to_have_attribute(
                "data-error", "editor.invalid.positive")
            efficiency.fill(".84")
            efficiency.press("Enter")
    place("GasMassFlowSource", 610, 145)
    place("GasOrifice", 90, 405)
    chamber = place("GasChamber", 260, 405)
    port = chamber.locator("[data-pin=heatPort]")
    expect(port).to_have_attribute("data-domain", "thermal")
    expect(port).to_have_attribute("transform", "translate(0 60)")
    expect(page.locator("[data-read=Q_flow]")).to_have_count(1)
    burner = place("GasCombustor", 450, 405)
    expect(burner.locator("[data-pin=fuel]")
           ).to_have_attribute("data-domain", "thermalLiquid")
    expect(page.locator("[data-initial=P]")).to_have_value("101325")
    expect(page.locator("[data-read=fuelRate]")).to_have_count(1)
    nozzle = place("GasNozzle", 610, 405)
    for key, domain, location in [
        ("A", "gas", "-60 0"), ("B", "gas", "60 0"),
        ("p", "translational", "0 60"), ("n", "translational", "0 -60"),
    ]:
        pin = nozzle.locator(f"[data-pin={key}]")
        expect(pin).to_have_attribute("data-domain", domain)
        expect(pin).to_have_attribute("transform", f"translate({location})")
    for key in ("timeConstant", "delaySteps"):
        expect(page.locator(f"[data-param={key}]")).to_have_value("0")
    expect(page.locator("[data-read=thrust]")).to_have_count(1)
    expect(page.locator("#inspector")).to_contain_text("排気ノズル")


def test_jet_force_connects_gas_and_two_rigidly_joined_frames(page, place, server):
    page.fill("[data-setting=end_time]", "0.01")
    inlet = place("GasReservoir", 110, 160)
    page.fill("[data-param=pressure]", "250000")
    ambient = place("GasReservoir", 110, 430)
    mount = place("Body", 565, 430)
    nozzle = place("Body", 565, 160)
    jet = place("JetForce", 300, 290)
    expect(page.locator("#block-name")).to_have_value("JetForce1")
    expect(page.locator("#inspector .preview .pin")).to_have_count(4)
    expect(page.locator("#inspector .gas-summary")).to_contain_text("N2 75%")
    expect(page.locator("[data-write]")).to_have_count(2)
    expect(page.locator("[data-write=area]")).to_have_count(1)
    expect(page.locator("[data-write=intakeDrag]")).to_have_count(1)
    expect(page.locator("[data-param=nx]")).to_have_value("1")
    expect(page.locator(".controller-io")).to_contain_text("作用力 X（ワールド座標系）")
    expect(page.locator(".controller-io")).to_contain_text("正味推力")
    for key in ("mA", "mB", "thrust", "exitVelocity", "exitPressure", "exitTemperature", "f", "fx", "fy", "fz"):
        expect(page.locator(f"[data-read={key}]")).to_have_count(1)
    page.fill("[data-param=intakeDrag]", "8")
    for key, domain, location, target, other in [
        ("A", "gas", "-30 -70", inlet, "A"), ("B", "gas", "-30 70", ambient, "A"),
        ("frame_b", "multibody", "30 -70", nozzle, "frame_a"),
        ("frame_a", "multibody", "30 70", mount, "frame_a"),
    ]:
        pin = jet.locator(f"[data-pin={key}]")
        expect(pin).to_have_attribute("data-domain", domain)
        expect(pin).to_have_attribute("transform", f"translate({location})")
        pin.drag_to(target.locator(f"[data-pin={other}]"))
    page.click("#run")
    page.fill("#dirname", "jet-thrust")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    with np.load(server[0] / "jet-thrust/result.npz", allow_pickle=False) as result:
        assert result["Body1_vx"][-1] > 0
        for key in ("x", "y", "z", "vx", "vy", "vz"):
            np.testing.assert_allclose(
                result["Body1_" + key], result["Body2_" + key])
        # The default body origin is offset from its centre of mass. Thrust follows the rotating frames.
        force_xyz = np.array([result["JetForce1_f" + axis] for axis in "xyz"])
        np.testing.assert_allclose(
            result["JetForce1_f"], result["JetForce1_thrust"] - 8)
        np.testing.assert_allclose(np.linalg.norm(
            force_xyz, axis=0), result["JetForce1_f"])
        assert force_xyz[0, 0] > 0 and force_xyz[1, -1] > 0
    with page.context.expect_page() as opened:
        page.click("#viewer-link")
    viewer = opened.value
    for key, label in [("fx", "作用力 X（ワールド座標系） [N]"), ("f", "正味推力 [N]"), ("thrust", "総推力 [N]")]:
        row = viewer.locator(f'.signal:has(input[value="JetForce1_{key}"])')
        expect(row.locator("small")).to_have_text(label)
    viewer.close()
    page.goto(server[3] + "?path=jet-thrust")
    expect(page.locator("#play")).to_be_enabled()
    page.check('#source-list input[value="JetForce1"]')
    expect(page.locator("#pose .vector")).to_have_text(
        f"{force_xyz[0, 0]:.4f}, 0.0000, 0.0000 N")


def test_intake_drag_uses_gas_flow_and_frame_airspeed(page, place, server):
    page.fill("[data-setting=end_time]", "0.01")
    page.fill("[data-setting=gravity]", "0")
    inlet = place("GasReservoir", 100, 120)
    outlet = place("GasReservoir", 540, 490)
    flow = place("GasMassFlowSource", 270, 490)
    page.fill("[data-param=massFlowRate]", "2")
    mount = place("Body", 540, 320)
    page.fill("[data-initial=vx]", "8")
    intake = place("Body", 540, 120)
    page.fill("[data-initial=vx]", "8")
    ram = place("IntakeDrag", 270, 220)
    expect(page.locator("#inspector .preview .pin")).to_have_count(4)
    expect(page.locator("#inspector .gas-summary")).to_contain_text("N2 75%")
    expect(page.locator("[data-write]")).to_have_count(0)
    for key in ("pA", "TB", "mA", "HB", "speed", "drag", "axialDrag", "fx", "fy", "fz"):
        expect(page.locator(f"[data-read={key}]")).to_have_count(1)
    page.fill("[data-param=windX]", "3")
    for key, target, other in [
        ("A", inlet, "A"), ("B", flow, "A"),
        ("frame_a", mount, "frame_a"), ("frame_b", intake, "frame_a"),
    ]:
        ram.locator(
            f"[data-pin={key}]").drag_to(target.locator(f"[data-pin={other}]"))
    flow.locator("[data-pin=B]").drag_to(outlet.locator("[data-pin=A]"))
    page.click("#run")
    page.fill("#dirname", "intake")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    with np.load(server[0] / "intake/result.npz", allow_pickle=False) as result:
        assert result["Body1_vx"][-1] < 8
        np.testing.assert_allclose(result["IntakeDrag1_speed"][0], 5)
        np.testing.assert_allclose(result["IntakeDrag1_drag"][0], 10)
        np.testing.assert_allclose(result["IntakeDrag1_axialDrag"][0], 10)
        np.testing.assert_allclose(result["IntakeDrag1_fx"][0], -10)
    with page.context.expect_page() as opened:
        page.click("#viewer-link")
    viewer = opened.value
    for key, label in [("speed", "吸気口の対気速度 [m/s]"), ("drag", "吸気抵抗の大きさ [N]"),
                       ("axialDrag", "軸方向の吸気抵抗（局所 −X が正） [N]")]:
        row = viewer.locator(f'.signal:has(input[value="IntakeDrag1_{key}"])')
        expect(row.locator("small")).to_have_text(label)
    viewer.close()
    page.goto(server[3] + "?path=intake")
    expect(page.locator("#play")).to_be_enabled()
    page.check('#source-list input[value="IntakeDrag1"]')
    expect(page.locator("#pose .vector")).to_contain_text("-10.0000,")
