"""Controller signals, electrical components and thermal connections."""

import json

import numpy as np
import pytest

from tests.browser.editor.helpers import load_rc, open_diagram, switch_language
from tests.browser.helpers import expect, file_command
from tests.browser.viewer.helpers import filter_quantity
from tests.support.circuits import circuit


def test_controller_signals_save_as_and_run(page, server):
    load_rc(page)
    status = page.locator("footer #status")
    period = page.locator("[data-setting=controller_time_step]")
    page.fill("[data-setting=time_step]", "0.00001")
    page.fill("[data-setting=end_time]", "0.000025")
    period.fill("0.000015")
    page.keyboard.press("Control+s")
    expect(page.locator("#toast")).to_contain_text("正の整数倍")
    expect(page.locator("#dialog")).not_to_be_visible()
    period.fill("0.00002")

    source = page.locator('#canvas [data-id="V1"]')
    source.click()
    page.check('input[data-write="V"]')
    page.check('input[data-write="v"]')
    expect(page.locator('input[data-write="V"]')).not_to_be_checked()
    left = source.locator('.controller-port.write[data-signal="v"]')
    expect(left).to_be_visible()
    assert left.bounding_box()["x"] < source.locator(
        ".symbol").bounding_box()["x"]
    page.locator('#canvas [data-id="R1"]').click()
    page.check('input[data-read="R"]')
    expect(page.locator('input[data-write="v"]')).to_have_count(0)
    right = page.locator('#canvas .controller-port.read[data-signal="R"]')
    expect(right).to_be_visible()
    page.keyboard.press("Control+z")
    expect(right).to_have_count(0)
    page.keyboard.press("Control+y")
    expect(right).to_be_visible()
    page.keyboard.press("Control+s")
    page.fill("#dirname", "制御")
    page.click("#submit")
    expect(status).to_contain_text("保存済み")
    folder = server[0] / "制御"
    script = folder / "controller.py"
    data = json.loads((folder / "diagram.json").read_bytes())
    assert data["settings"]["controller_time_step"] == 2e-5
    assert data["blocks"][0]["controller"]["write"] == ["v"]
    assert data["blocks"][1]["controller"]["read"] == ["R"]
    original = script.read_text(encoding="utf-8")
    assert "def step(self, time, R1_R)" in original
    body = "        V1_v = R1_R / 10 if time == 0 else 3.0"
    marker = "        # <<< 制御処理"
    script.write_text(original.replace(
        marker, body + "\n" + marker), encoding="utf-8")

    page.locator('#canvas [data-id="C1"]').click()
    page.check('input[data-read="v"]')
    file_command(page, "saveAs")
    page.fill("#dirname", "制御コピー")
    page.click("#submit")
    expect(page.locator("#dialog")).not_to_be_visible()
    copy = server[0] / "制御コピー"
    code = (copy / "controller.py").read_text(encoding="utf-8")
    assert "def step(self, time, R1_R, C1_v)" in code and body in code
    assert "C1_v" not in script.read_text(encoding="utf-8")
    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="制御コピー").click()
    page.click("#submit")
    expect(period).to_have_value("0.00002")
    expect(right).to_be_visible()
    expect(left).to_be_visible()
    page.click("#run")
    expect(status).to_contain_text("実行完了", timeout=15000)
    with np.load(copy / "result.npz", allow_pickle=False) as result:
        np.testing.assert_allclose(result["V1_v"], [10, 10, 3, 3])


def test_dc_dc_converter_ports_controller_and_waveforms(page, server, place):
    page.fill("[data-setting=end_time]", "0.002")
    supply = place("ConstantVoltage", 90, 310, rotate=True)
    page.fill("[data-param=V]", "375")
    load = place("Resistor", 520, 310, rotate=True)
    page.fill("[data-param=R]", "0.192")
    ground1 = place("Ground", 90, 490)
    ground2 = place("Ground", 520, 490)
    mass = place("ThermalMass", 500, 100)
    page.fill("#search", "DC-DC Converter")
    tile = page.locator("#blocks .tile:visible")
    expect(tile).to_have_text("DC-DCコンバータ")
    expect(tile.locator(".preview .pin")).to_have_count(5)
    converter = place("DCDCConverter", 300, 310)
    expect(converter.locator(".block-name")).to_have_text("DCDC1")
    expect(converter.locator(".block-value")).to_have_text("12 V")
    expect(converter.locator(".heat-lead")).to_have_count(1)
    for key, offset in [("p1", "-60 -60"), ("n1", "-60 60"), ("p2", "60 -60"), ("n2", "60 60")]:
        pin = converter.locator(f"[data-pin={key}][data-domain=electrical]")
        expect(pin).to_have_attribute("transform", f"translate({offset})")
        expect(pin.locator(".pin-label")).to_have_text(key)
    heat = converter.locator("[data-pin=heatPort][data-domain=thermal]")
    expect(heat).to_have_attribute("transform", "translate(0 -60)")
    expect(page.locator("#inspector")).to_contain_text("固定損失")
    expect(page.locator(
        "[data-param=delaySteps], [data-param=tau]")).to_have_count(0)
    for key, unit in [("v1", "V"), ("i1", "A"), ("v2", "V"), ("i2", "A"), ("T", "K"), ("Q_flow", "W")]:
        expect(page.locator(f"[data-initial={key}] + span")).to_have_text(unit)
        expect(page.locator(f"[data-read={key}]")).to_have_count(1)
        expect(page.locator(f"[data-write={key}]")).to_have_count(0)
    for key in ("Vout", "ratedPower", "efficiency", "fixedLoss"):
        expect(page.locator(f"[data-write={key}]")).to_have_count(1)
    efficiency = page.locator("[data-param=efficiency]")
    efficiency.fill("0")
    efficiency.press("Enter")
    expect(efficiency).to_have_attribute(
        "data-error", "editor.invalid.positive")
    efficiency.press("Escape")
    efficiency.fill("1")
    efficiency.press("Enter")
    expect(efficiency).to_have_attribute(
        "data-error", "editor.invalid.dcRatedLoss")
    efficiency.press("Escape")
    page.fill("[data-param=Vout]", "24")
    page.check("[data-write=Vout]")
    page.check("[data-read=Q_flow]")
    expect(converter.locator(".block-value")).to_have_text("24 V")
    expect(converter.locator(".controller-port.read text")).to_have_text("Q_flow")
    expect(converter.locator(".controller-port.write text")).to_have_text("Vout")
    heat.drag_to(mass.locator("[data-pin=p]"))
    wire = page.locator("#drawing .wire[data-domain=thermal] .hit")
    converter.locator(".block-name").click()
    # The heat lead is perpendicular to the corner leads, including after rotation.
    for axis in (0, 1, 0, 1):
        start, bend = wire.get_attribute("points").split()[:2]
        assert start.split(",")[axis] == bend.split(",")[axis]
        page.keyboard.press("r")
    for pin, block, target in [
        ("p1", supply, "p"), ("n1", supply, "n"), ("n1", ground1, "p"),
        ("p2", load, "p"), ("n2", load, "n"), ("n2", ground2, "p"),
    ]:
        converter.locator(
            f"[data-pin={pin}]").drag_to(block.locator(f"[data-pin={target}]"))
    page.click("#run")
    page.fill("#dirname", "dc_dc_converter")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    with np.load(server[0] / "dc_dc_converter/result.npz", allow_pickle=False) as result:
        # At rated output, 3000 W delivered to the load requires 3750 W from the source.
        np.testing.assert_allclose(result["DCDC1_i1"], 10)
        np.testing.assert_allclose(result["DCDC1_i2"], -125)
        np.testing.assert_allclose(result["DCDC1_Q_flow"], 750)
        np.testing.assert_allclose(result["DCDC1_T"], result["Mass1_T"])
        assert result["Mass1_T"][-1] - \
            result["Mass1_T"][0] == pytest.approx(1.5)
    with page.context.expect_page() as opened:
        page.click("#viewer-link")
    viewer = opened.value
    signals = viewer.locator(
        '#list [data-block="DCDC1"] .signal:visible small')
    filter_quantity(viewer, "v")
    expect(signals).to_have_text(["入力電圧 [V]", "出力電圧 [V]"])
    filter_quantity(viewer, "i")
    expect(signals).to_have_text(["入力電流 [A]", "出力電流 [A]"])
    viewer.close()
    converter.locator(".block-name").click()
    switch_language(page, "en")
    expect(page.locator("#inspector")).to_contain_text("Rated efficiency")
    expect(page.locator(".controller-io")).to_contain_text("Output current")


def test_transformer_windings_center_tap_and_waveforms(page, server, place):
    page.fill("[data-setting=end_time]", "0.002")
    supply = place("ConstantVoltage", 110, 260, rotate=True)
    page.fill("[data-param=V]", "12")
    load = place("Resistor", 540, 240, rotate=True)
    primary_ground = place("Ground", 110, 430)
    secondary_ground = place("Ground", 435, 430)

    page.fill("#search", "transformer")
    expect(page.locator("#blocks .tile:visible")
           ).to_have_text(["変圧器", "非線形変圧器"])
    tile = page.locator("#blocks .tile[data-type=Transformer]")
    expect(tile.locator(".preview .pin")).to_have_count(5)
    expect(tile.locator(".preview circle")).to_have_count(2)  # Polarity dots
    transformer = place("Transformer", 320, 230)
    expect(transformer.locator(".block-name")).to_have_text("Tr1")
    expect(transformer.locator(".block-value")).to_have_text("n = 1")
    expect(page.locator("#inspector")).to_contain_text("センタータップ")
    for key, location in [("p1", "-60 -60"), ("n1", "-60 60"), ("p2", "60 -60"), ("n2", "60 60"), ("ct", "60 0")]:
        pin = transformer.locator(f"[data-pin={key}][data-domain=electrical]")
        expect(pin).to_have_attribute("transform", f"translate({location})")
        expect(pin.locator(".pin-label")).to_have_text(key)
    ratio = page.locator("[data-param=n]")
    ratio.fill("0")
    ratio.press("Enter")
    expect(ratio).to_have_attribute("data-error", "editor.invalid.positive")
    ratio.fill("2")
    ratio.press("Enter")
    expect(transformer.locator(".block-value")).to_have_text("n = 2")
    for key, unit in [("v1", "V"), ("i1", "A"), ("v2", "V"), ("i2", "A"), ("iCT", "A")]:
        expect(page.locator(f"[data-initial={key}] + span")).to_have_text(unit)
        expect(page.locator(f"[data-read={key}]")).to_have_count(1)
        expect(page.locator(f"[data-write={key}]")).to_have_count(0)
    page.check("[data-read=iCT]")
    page.check("[data-write=n]")

    for pin, block, target in [
        ("p1", supply, "p"), ("n1", supply, "n"), ("n1", primary_ground, "p"),
        ("p2", load, "p"), ("n2", load, "n"), ("ct", secondary_ground, "p"),
    ]:
        transformer.locator(
            f"[data-pin={pin}]").drag_to(block.locator(f"[data-pin={target}]"))
    wires = page.locator("#drawing .wire .hit")
    expect(wires).to_have_count(6)
    transformer.locator(".block-name").click()
    # Even at the corners, leads start horizontally before rotating.
    for axis in (1, 0, 1, 0):
        start, bend = wires.first.get_attribute("points").split()[:2]
        assert start.split(",")[axis] == bend.split(",")[axis]
        page.keyboard.press("r")

    page.click("#run")
    page.fill("#dirname", "transformer")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    with np.load(server[0] / "transformer/result.npz", allow_pickle=False) as result:
        np.testing.assert_allclose(result["Tr1_v2"], 6)
    with page.context.expect_page() as opened:
        page.click("#viewer-link")
    viewer = opened.value
    block = viewer.locator('#list [data-block="Tr1"]')
    expect(block).to_have_attribute("data-domain", "electrical")
    filter_quantity(viewer, "v")
    expect(block.locator(".signal:visible small")
           ).to_have_text(["一次電圧 [V]", "二次電圧 [V]"])
    viewer.click("#stack")
    for key in ("v1", "v2"):
        block.locator(f'input[value="Tr1_{key}"]').check()
    expect(viewer.locator(".plot-heading h3")).to_have_text("電圧 [V]")
    filter_quantity(viewer, "i")
    expect(block.locator(".signal:visible small")).to_have_text(
        ["一次電流 [A]", "二次電流 [A]", "センタータップ電流 [A]"])
    filter_quantity(viewer, "write")
    expect(block.locator(".signal:visible small")).to_have_text("巻数比")
    viewer.close()


def test_pulse_generator_drives_mosfet_gate(page, server, place):
    canvas = page.locator("#canvas")
    page.fill("[data-setting=end_time]", "0.02")
    supply = place("ConstantVoltage", 100, 250, rotate=True)
    page.fill("[data-param=V]", "5.5")
    load = place("Resistor", 260, 115)
    page.fill("[data-param=R]", "5")
    pulse = place("PulseGenerator", 270, 310, rotate=True)
    expect(page.locator("#block-name")).to_have_value("Pulse1")
    for key, invalid, error in [("V", "-1", "nonnegative"), ("f", "0", "positive"),
                                ("duty", "-0.01", "duty"), ("duty", "1.01", "duty")]:
        field = page.locator(f"[data-param={key}]")
        field.fill(invalid)
        field.press("Enter")
        expect(field).to_have_attribute(
            "data-error", f"editor.invalid.{error}")
        field.press("Escape")
    for key, value in [("V", 8), ("f", 100), ("duty", 0.3)]:
        page.fill(f"[data-param={key}]", str(value))
    page.check("[data-write=duty]")
    expect(pulse.locator(".controller-port.write")
           ).to_have_attribute("data-signal", "duty")
    fet = place("MOSFET", 470, 250)
    expect(page.locator("#block-name")).to_have_value("Q1")
    expect(fet.locator("[data-pin][data-domain=electrical]")).to_have_count(3)
    page.fill("[data-param=Vth]", "3")
    page.fill("[data-param=Ron]", "0.5")
    page.fill("[data-param=Goff]", "0")
    ground = place("Ground", 470, 470)

    # The drive circuit connects G to S. The load current flows from D to S.
    for a, source, b, target in [
        (supply, "p", load, "p"), (load, "n", fet, "D"),
        (pulse, "p", fet, "G"), (pulse, "n", fet, "S"),
        (fet, "S", ground, "p"), (supply, "n", ground, "p"),
    ]:
        a.locator(
            f"[data-pin={source}]").drag_to(b.locator(f"[data-pin={target}]"))
    expect(canvas.locator(".wire")).to_have_count(6)
    page.click("#run")
    page.fill("#dirname", "gate-drive")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    with np.load(server[0] / "gate-drive/result.npz", allow_pickle=False) as result:
        high = np.arange(21) % 10 < 3
        np.testing.assert_array_equal(result["Pulse1_v"], 8 * high)
        np.testing.assert_allclose(result["Pulse1_i"], 0, atol=1e-12)
        np.testing.assert_allclose(result["Pulse1_duty"], 0.3)
        np.testing.assert_allclose(result["Q1_i"], high, atol=1e-12)
        np.testing.assert_allclose(result["Q1_v"], np.where(high, 0.5, 5.5))


def test_pulse_generator_drives_igbt_gate(page, server, place):
    page.fill("[data-setting=end_time]", "0.009")
    supply = place("ConstantVoltage", 100, 250, rotate=True)
    page.fill("[data-param=V]", "11.1")
    load = place("Resistor", 280, 110)
    pulse = place("PulseGenerator", 320, 310, rotate=True)
    page.fill("[data-param=V]", "10")
    igbt = place("IGBT", 475, 250)
    expect(page.locator("#block-name")).to_have_value("IGBT1")
    expect(igbt.locator(".block-value")).to_have_text("Vth = 6 V")
    for pin, offset in [("C", "0 -60"), ("G", "-60 0"), ("E", "0 60")]:
        terminal = igbt.locator(f"[data-pin={pin}][data-domain=electrical]")
        expect(terminal).to_have_attribute("transform", f"translate({offset})")
        expect(terminal.locator(".pin-label")).to_have_text(pin)
    field = page.locator("[data-param=Goff]")
    field.fill("-1")
    field.press("Enter")
    expect(field).to_have_attribute("data-error", "editor.invalid.nonnegative")
    field.fill("0")
    ground = place("Ground", 475, 470)
    for a, pin, b, target in [
        (supply, "p", load, "p"), (load, "n", igbt, "C"),
        (pulse, "p", igbt, "G"), (pulse, "n", igbt, "E"),
        (igbt, "E", ground, "p"), (supply, "n", ground, "p"),
    ]:
        a.locator(
            f"[data-pin={pin}]").drag_to(b.locator(f"[data-pin={target}]"))
    page.click("#run")
    page.fill("#dirname", "igbt")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    with np.load(server[0] / "igbt/result.npz", allow_pickle=False) as result:
        # At 10 A the 1 Ω resistor drops 10 V and the IGBT drops 1.1 V.
        on = result["time"] < 0.005
        np.testing.assert_allclose(result["IGBT1_v"], np.where(on, 1.1, 11.1))
        np.testing.assert_allclose(
            result["IGBT1_i"], np.where(on, 10, 0), atol=1e-12)
        np.testing.assert_allclose(result["Pulse1_i"], 0, atol=1e-12)


def test_zener_diode_properties_and_limits(page, place):
    page.fill("#search", "zener")
    expect(page.locator("#blocks .tile:visible")).to_have_text(
        ["ツェナーダイオード", "熱出力ツェナーダイオード"])
    device = place("ZenerDiode", 320, 250)
    expect(device.locator(".block-name")).to_have_text("ZD1")
    expect(device.locator(".block-value")).to_have_text("VZ = 15 V")
    for pin, x in [("p", -60), ("n", 60)]:
        expect(device.locator(
            f"[data-pin={pin}]")).to_have_attribute("transform", f"translate({x} 0)")
    for key, unit in [("VZ", "V"), ("IZ", "A"), ("ZZ", "Ω"), ("SZ", "V/K"),
                      ("Tj", "K"), ("Goff", "S"), ("Vf", "V"), ("Ron", "Ω")]:
        expect(page.locator(f"[data-param={key}] + span")).to_have_text(unit)
    for key, value, error in [("IZ", "0", "positive"), ("VZ", "0.05", "zenerKnee"),
                              ("Goff", "0.001", "zenerKnee")]:
        field = page.locator(f"[data-param={key}]")
        field.fill(value)
        field.press("Enter")
        expect(field).to_have_attribute(
            "data-error", f"editor.invalid.{error}")
        field.press("Escape")
    page.fill("[data-param=VZ]", "5.1")
    page.press("[data-param=VZ]", "Enter")
    expect(device.locator(".block-value")).to_have_text("VZ = 5.1 V")
    page.fill("[data-param=SZ]", "-0.02")
    page.press("[data-param=SZ]", "Enter")
    temperature = page.locator("[data-param=Tj]")
    temperature.fill("560")
    temperature.press("Enter")
    expect(temperature).to_have_attribute(
        "data-error", "editor.invalid.zenerKnee")
    temperature.press("Escape")
    page.check("[data-read=i]")
    page.check("[data-write=Tj]")
    expect(device.locator(".controller-port.read")
           ).to_have_attribute("data-signal", "i")
    expect(device.locator(".controller-port.write")
           ).to_have_attribute("data-signal", "Tj")


def test_thyristor_properties_and_gate_wire_follow_rotation(page, place):
    pulse = place("PulseGenerator", 130, 130)
    page.fill("#search", "thyristor")
    expect(page.locator("#blocks .tile:visible")).to_have_text("サイリスタ")
    thyristor = place("Thyristor", 380, 320)
    expect(page.locator("#block-name")).to_have_value("Th1")
    expect(thyristor.locator(".block-value")).to_have_text("VDRM = 100 V")
    for pin, offset in [("A", "-60 0"), ("K", "60 0"), ("G", "30 -60")]:
        terminal = thyristor.locator(
            f"[data-pin={pin}][data-domain=electrical]")
        expect(terminal).to_have_attribute("transform", f"translate({offset})")
        expect(terminal.locator(".pin-label")).to_have_text(pin)
    for key, value, error in [("VTM", "0.7", "thyristorOnVoltage"), ("IGT", "0", "positive"),
                              ("VGT", "0.65", "thyristorGateVoltage"), ("vRef", "0.7", "thyristorGateVoltage")]:
        field = page.locator(f"[data-param={key}]")
        field.fill(value)
        field.press("Enter")
        expect(field).to_have_attribute(
            "data-error", f"editor.invalid.{error}")
        field.press("Escape")
    for key, unit in [("v", "V"), ("i", "A"), ("vGK", "V"), ("iGK", "A"), ("vControl", "V")]:
        expect(page.locator(f"[data-initial={key}] + span")).to_have_text(unit)
        expect(page.locator(f"[data-read={key}]")).to_have_count(1)
        expect(page.locator(f"[data-write={key}]")).to_have_count(0)
    page.check("[data-write=IH]")
    page.check("[data-read=iGK]")
    expect(thyristor.locator(".controller-port.read")
           ).to_have_attribute("data-signal", "iGK")
    expect(thyristor.locator(".controller-port.write")
           ).to_have_attribute("data-signal", "IH")
    thyristor.locator("[data-pin=G]").drag_to(pulse.locator("[data-pin=p]"))
    wire = page.locator("#drawing .wire[data-domain=electrical] .hit")
    thyristor.locator(".block-name").click()
    for axis in (0, 1, 0, 1):
        start, bend = wire.get_attribute("points").split()[:2]
        assert start.split(",")[axis] == bend.split(",")[axis]
        page.keyboard.press("r")


def test_triangle_generator_voltage_limits_and_waveform(page, server, place):
    page.fill("[data-setting=end_time]", "0.008")
    source = place("TriangleGenerator", 240, 250, rotate=True)
    expect(page.locator("#block-name")).to_have_value("Triangle1")
    expect(source.locator(".block-value")).to_have_text("0 … 5 V · 100 Hz")
    for key, invalid, error in [("Vmax", "0", "voltageLimits"), ("Vmin", "6", "voltageLimits"),
                                ("f", "0", "positive")]:
        field = page.locator(f"[data-param={key}]")
        field.fill(invalid)
        field.press("Enter")
        expect(field).to_have_attribute(
            "data-error", f"editor.invalid.{error}")
        field.press("Escape")
    for key, value in [("Vmax", 6), ("Vmin", -2), ("f", 125)]:
        page.fill(f"[data-param={key}]", str(value))
        page.check(f"[data-write={key}]")
    expect(source.locator(".block-value")).to_have_text("-2 … 6 V · 125 Hz")
    load = place("Resistor", 475, 250, rotate=True)
    page.fill("[data-param=R]", "2")
    ground = place("Ground", 240, 470)
    for pin in ("p", "n"):
        source.locator(
            f"[data-pin={pin}]").drag_to(load.locator(f"[data-pin={pin}]"))
    source.locator("[data-pin=n]").drag_to(ground.locator("[data-pin=p]"))
    page.click("#run")
    page.fill("#dirname", "triangle")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    with np.load(server[0] / "triangle/result.npz", allow_pickle=False) as result:
        voltage = np.array([-2, 0, 2, 4, 6, 4, 2, 0, -2])
        np.testing.assert_allclose(result["Triangle1_v"], voltage, atol=1e-12)
        np.testing.assert_allclose(result["R1_i"], voltage / 2, atol=1e-12)


def test_voltage_follower_drives_comparator(page, server, place):
    page.fill("[data-setting=end_time]", "0.009")
    source = place("PulseGenerator", 100, 290, rotate=True)
    ground = place("Ground", 100, 475)
    amp = place("IdealOpAmp", 300, 220)
    expect(amp.locator("[data-pin][data-domain=electrical]")).to_have_count(3)
    expect(amp.locator("[data-pin=p]")
           ).to_have_attribute("transform", "translate(-60 -20)")
    expect(amp.locator("[data-pin=n]")
           ).to_have_attribute("transform", "translate(-60 20)")
    comparator = place("Comparator", 510, 220)
    expect(comparator.locator(
        "[data-pin][data-domain=electrical]")).to_have_count(3)
    ratio = page.locator("[data-param=k]")
    expect(ratio).not_to_be_editable()
    expect(ratio).to_have_value("0.5")
    page.fill("[data-param=Vref]", "16")
    page.press("[data-param=Vref]", "Enter")
    expect(page.locator("[data-param=Vref]")).to_have_attribute(
        "data-error", "editor.invalid.comparatorVoltages")
    expect(ratio).to_have_value("0.5")
    page.fill("[data-param=Vref]", "2.5")
    page.press("[data-param=Vref]", "Enter")
    assert float(ratio.input_value()) == pytest.approx(17.5 / 30)
    expect(comparator.locator(".block-value")).to_have_text("Vref = 2.5 V")
    load = place("Resistor", 510, 440)
    for a, pin, b, target in [
        (source, "p", amp, "p"), (amp, "out",
                                  amp, "n"), (amp, "out", comparator, "p"),
        (comparator, "out", load, "p"), (load, "n",
                                         ground, "p"), (source, "n", ground, "p"),
    ]:
        a.locator(
            f"[data-pin={pin}]").drag_to(b.locator(f"[data-pin={target}]"))
    expect(page.locator("#drawing .wire")).to_have_count(6)
    wires = page.locator("#drawing .wire .hit")
    # Negative feedback turns below the amp, away from the positive input.
    feedback = wires.nth(1).get_attribute("points").split()
    assert max(float(p.split(",")[1]) for p in feedback) > float(
        feedback[-1].split(",")[1])
    amp.locator(".block-name").click()
    for axis in (1, 0):
        bend, endpoint = wires.first.get_attribute("points").split()[-2:]
        assert bend.split(",")[axis] == endpoint.split(",")[axis]
        page.keyboard.press("r")
    page.click("#run")
    page.fill("#dirname", "follower")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    with np.load(server[0] / "follower/result.npz", allow_pickle=False) as result:
        np.testing.assert_allclose(result["OpAmp1_v"], result["Pulse1_v"])
        np.testing.assert_allclose(result["R1_v"], np.where(
            result["Pulse1_v"] > 2.5, 15, -15))


def test_comparator_reference_wire_follows_rotation(page, place):
    comparator = place("Comparator", 300, 225)
    ground = place("Ground", 300, 460)
    ref = comparator.locator("[data-pin=ref]")
    expect(ref).to_have_attribute("transform", "translate(0 60)")
    expect(ref.locator(".pin-label")).to_have_text("ref")
    ref.drag_to(ground.locator("[data-pin=p]"))
    wire = page.locator("#drawing .wire[data-domain=electrical] .hit")
    expect(wire).to_have_count(1)
    comparator.locator(".block-name").click()
    # The reference lead starts at the bottom and rotates with the other pins.
    for axis in (0, 1, 0, 1):
        start, turn = wire.get_attribute("points").split()[:2]
        assert start.split(",")[axis] == turn.split(",")[axis]
        page.keyboard.press("r")


def test_four_port_side_captions_fit_between_blocks(page):
    page.set_viewport_size({"width": 1560, "height": 820})
    for kind in ("DCMotor", "TranslationalMultibodyInterface", "RotationalMultibodyInterface"):
        page.click(f"[data-type={kind}]")
    page.keyboard.press("Space")
    viewport = page.locator("#canvas").bounding_box()
    boxes = sorted((b.bounding_box() for b in page.locator(
        "#drawing .block").all()), key=lambda b: b["x"])
    assert len(boxes) == 3
    assert boxes[0]["x"] >= viewport["x"]
    for left, right in zip(boxes, boxes[1:]):
        assert left["x"] + left["width"] < right["x"]
    assert boxes[-1]["x"] + \
        boxes[-1]["width"] <= viewport["x"] + viewport["width"]


def test_split_frame_leads_follow_rotation_and_flip(page):
    failures = page.evaluate("""async () => {
        const {terminalDirection} = await import('/static/build/drawing.js');
        const failures = [];
        for (const [type, top, bottom] of [
            ['DCMotor', ['p', 'flange'], ['n', 'support']],
            ['PMSM', ['abc', 'R'], ['abc2', 'n', 'C']],
            ['BLDC', ['abc', 'R'], ['abc2', 'n', 'C']],
            ['InductionMotor', ['abc', 'R'], ['abc2', 'n', 'C']],
            ['TranslationalMultibodyInterface', ['p', 'frame_b'], ['n', 'frame_a']],
            ['RotationalMultibodyInterface', ['p', 'frame_b'], ['n', 'frame_a']],
            ['PropellerForce', ['p', 'frame_b'], ['n', 'frame_a']],
            ['JetForce', ['A', 'frame_b'], ['B', 'frame_a']],
            ['IntakeDrag', ['A', 'frame_b'], ['B', 'frame_a']],
        ]) {
            for (const [rotation, dx, dy] of [[0, 0, 1], [90, -1, 0], [180, 0, -1], [270, 1, 0]]) {
                for (const flipped of [false, true]) {
                    const block = {type, rotation, flipped, x: 20, y: -40};
                    for (const pin of [...top, ...bottom]) {
                        const sign = top.includes(pin) ? 1 : -1;
                        const {x, y} = terminalDirection(block, pin);
                        if (x !== sign * (flipped ? -dx : dx) || y !== sign * dy)
                            failures.push({type, rotation, flipped, pin, x, y});
                    }
                }
            }
        }
        return failures;
    }""")
    assert not failures


def test_three_phase_routing_order_and_subsystem_ports(page, place):
    ground = place("GroundedNeutral", 110, 330)
    permute = place("PhasePermute", 315, 185)
    order = page.locator("select[data-param=order]")
    expect(order).to_have_value("231")
    assert order.locator("option").evaluate_all("options => options.map(o => o.value)") == [
        "123", "132", "213", "231", "312", "321"]
    expect(permute.locator(".pin-label")).to_have_text(["~123", "~231"])
    paths = permute.locator(".symbol").last
    original = paths.get_attribute("d")
    order.select_option("312")
    expect(permute.locator(".pin-label")).to_have_text(["~123", "~312"])
    assert paths.get_attribute("d") != original
    expect(page.locator(
        "#inspector [data-initial], .controller-io")).to_have_count(0)
    splitter = place("PhaseSplitter", 530, 185)
    expect(splitter.locator(
        "[data-pin][data-domain=electrical] .pin-label")).to_have_text(["a", "b", "c"])
    expect(page.locator(
        "#inspector [data-param], #inspector [data-initial], .controller-io")).to_have_count(0)
    out = permute.locator("[data-pin=out]")
    out.drag_to(splitter.locator("[data-pin=a]"))
    expect(page.locator("#toast")).to_contain_text("直接接続できません")
    expect(page.locator("#drawing .wire")).to_have_count(0)
    out.drag_to(splitter.locator("[data-pin=abc]"))
    ground.locator("[data-pin=abc]").drag_to(permute.locator("[data-pin=abc]"))
    wires = page.locator("#drawing .wire[data-domain=threePhase]")
    expect(wires).to_have_count(2)
    color = wires.first.locator("polyline").last.evaluate(
        "e => getComputedStyle(e).stroke")
    expect(out.locator(".pin")).to_have_css("stroke", color)
    expect(splitter.locator("[data-pin=a] .pin")
           ).not_to_have_css("stroke", color)

    permute.locator(".block-name").click()
    splitter.locator(".block-name").click(modifiers=["Shift"])
    page.keyboard.press("g")
    group = page.locator("#drawing .subsystem")
    expect(group.locator(
        "[data-pin][data-domain=electrical]")).to_have_count(3)
    expect(group.locator(
        "[data-pin][data-domain=threePhase] .pin")).to_have_css("stroke", color)
    expect(wires).to_have_count(1)
    group.dblclick()
    expect(wires).to_have_count(2)
    page.locator("#drawing .port[data-domain=threePhase] .block-name").click()
    expect(page.locator("[data-port-domain]")).to_have_value("threePhase")
    with page.expect_download() as download:
        file_command(page, "export")
    data = json.loads(download.value.path().read_bytes())
    inside = next(b["diagram"]
                  for b in data["blocks"] if b["type"] == "Subsystem")
    permute = next(b for b in inside["blocks"] if b["type"] == "PhasePermute")
    assert permute["parameters"] == {"order": 312}


def test_pmsm_wiring_measurements_and_waveforms(page, server, place):
    page.fill("[data-setting=end_time]", "0.002")
    supply = place("GroundedNeutral", 105, 255)
    ground = place("Ground", 315, 465)
    case = place("RotationalReference", 525, 465)
    motor = place("PMSM", 315, 250)
    expect(page.locator("#block-name")).to_have_value("PMSM1")
    expect(motor.locator(
        "[data-domain=threePhase][data-pin] .pin-label")).to_have_text(["~1", "~2"])
    expect(motor.locator(
        "[data-domain=rotational][data-pin] .pin-label")).to_have_text(["R", "C"])
    expect(motor.locator(
        "[data-domain=electrical][data-pin] .pin-label")).to_have_text("n")
    poles = page.locator("[data-param=N]")
    expect(poles).to_have_value("6")
    poles.fill("1.5")
    poles.press("Enter")
    expect(poles).to_have_attribute(
        "data-error", "editor.invalid.positiveInteger")
    poles.fill("4")
    page.fill("[data-param=theta0]", "30")
    expect(page.locator("[data-param=theta0] + span")).to_have_text("deg")
    expect(page.locator("[data-initial] + span")
           ).to_have_text(["A", "A", "A", "deg", "deg/s", "N·m"])
    page.fill("[data-initial=iq]", "2")
    for key in ["iq", "ia", "vd", "Te"]:
        page.check(f"[data-read={key}]")
        expect(page.locator(f"[data-write={key}]")).to_have_count(0)
    expect(motor.locator(".block-value")).to_have_text("N = 4")
    motor.locator("[data-pin=abc]").drag_to(supply.locator("[data-pin=abc]"))
    motor.locator("[data-pin=n]").drag_to(ground.locator("[data-pin=p]"))
    motor.locator("[data-pin=C]").drag_to(case.locator("[data-pin=p]"))
    for domain in ("threePhase", "electrical", "rotational"):
        expect(page.locator(
            f"#drawing .wire[data-domain={domain}]")).to_have_count(1)
    page.click("#run")
    page.fill("#dirname", "pmsm")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    with np.load(server[0] / "pmsm/result.npz", allow_pickle=False) as result:
        assert result["PMSM1_ia"][0] == pytest.approx(-1)
        assert result["PMSM1_w"][1] > 0
        assert result["PMSM1_Te"][0] == pytest.approx(0.36)
        assert result["PMSM1_iq"][0] == pytest.approx(2)
    with page.context.expect_page() as opened:
        page.click("#viewer-link")
    viewer = opened.value
    block = viewer.locator('#list [data-block="PMSM1"]')
    expect(block).to_have_attribute("data-domain", "threePhase")
    expect(block.locator(".signal small")).to_have_text([
        "a 相電圧 [V]", "b 相電圧 [V]", "c 相電圧 [V]", "a 相電流 [A]", "b 相電流 [A]", "c 相電流 [A]",
        "相対角度 [rad]", "相対角速度 [rad/s]", "トルク [N·m]",
        "d 軸電流 [A]", "q 軸電流 [A]", "零相電流 [A]",
        "d 軸電圧 [V]", "q 軸電圧 [V]", "零相電圧 [V]", "電磁トルク [N·m]",
    ])
    viewer.click("#stack")
    viewer.check('#list input[value="PMSM1_ia"]')
    viewer.check('#list input[value="PMSM1_ib"]')
    expect(viewer.locator(".plot-heading h3")).to_have_text("電流 [A]")
    viewer.uncheck('#list input[value="PMSM1_ia"]')
    viewer.uncheck('#list input[value="PMSM1_ib"]')
    viewer.fill("#filter", "電磁トルク")
    expect(block.locator(".signal:visible small")).to_have_text("電磁トルク [N·m]")
    expect(block.locator(".signal:visible")).to_have_attribute(
        "title", "PMSM1_Te  内部物理変数")
    viewer.check('#list input[value="PMSM1_Te"]')
    expect(viewer.locator(".legend")).to_have_text("PMSM1.Te")
    viewer.close()


def test_bldc_back_emf_measurements_and_waveforms(page, server, place):
    page.fill("[data-setting=end_time]", "0.002")
    supply = place("GroundedNeutral", 105, 255)
    ground = place("Ground", 315, 465)
    case = place("RotationalReference", 525, 465)
    motor = place("BLDC", 315, 250)
    expect(page.locator("#block-name")).to_have_value("BLDC1")
    expect(motor.locator(".block-value")).to_have_text("N = 2")
    expect(motor.locator(
        "[data-domain=threePhase][data-pin] .pin-label")).to_have_text(["~1", "~2"])
    expect(motor.locator(
        "[data-domain=rotational][data-pin] .pin-label")).to_have_text(["R", "C"])
    expect(page.locator("[data-param=k] + span")).to_have_text("N·m/A")
    expect(page.locator("[data-param=theta0] + span")).to_have_text("deg")
    expect(page.locator("[data-initial] + span")
           ).to_have_text(["A", "A", "A", "deg", "deg/s", "N·m"])
    page.fill("[data-param=theta0]", "30")
    page.fill("[data-initial=w]", "180")
    for key in ("iAlpha", "iBeta", "i0", "vAlpha", "vBeta", "v0", "Te", "ea", "eb", "ec"):
        expect(page.locator(f"[data-read={key}]")).to_have_count(1)
        expect(page.locator(f"[data-write={key}]")).to_have_count(0)
    page.check("[data-read=ea]")
    motor.locator("[data-pin=abc]").drag_to(supply.locator("[data-pin=abc]"))
    motor.locator("[data-pin=n]").drag_to(ground.locator("[data-pin=p]"))
    motor.locator("[data-pin=C]").drag_to(case.locator("[data-pin=p]"))
    page.click("#run")
    page.fill("#dirname", "bldc")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    with np.load(server[0] / "bldc/result.npz", allow_pickle=False) as result:
        assert result["BLDC1_w"][0] == pytest.approx(np.pi)
        assert max(abs(result[f"BLDC1_i{phase}"][1]) for phase in "abc") > 0
        peak = max(abs(result[f"BLDC1_e{phase}"][0]) for phase in "abc")
        assert peak == pytest.approx(0.05 * np.pi)
    with page.context.expect_page() as opened:
        page.click("#viewer-link")
    viewer = opened.value
    block = viewer.locator('#list [data-block="BLDC1"]')
    expect(block).to_have_attribute("data-domain", "threePhase")
    viewer.fill("#filter", "逆起電力")
    expect(block.locator(".signal:visible small")).to_have_text(
        ["a 相逆起電力 [V]", "b 相逆起電力 [V]", "c 相逆起電力 [V]"])
    viewer.click("#stack")
    for phase in "abc":
        block.locator(f'input[value="BLDC1_e{phase}"]').check()
    expect(viewer.locator(".plot-heading h3")).to_have_text("電圧 [V]")
    viewer.close()


def test_induction_motor_initial_states_and_flux_waveforms(page, server, place):
    page.fill("[data-setting=end_time]", "0.002")
    supply = place("GroundedNeutral", 105, 255)
    ground = place("Ground", 315, 465)
    case = place("RotationalReference", 525, 465)
    motor = place("InductionMotor", 315, 250)
    expect(page.locator("#block-name")).to_have_value("IM1")
    expect(motor.locator(
        "[data-domain=threePhase][data-pin] .pin-label")).to_have_text(["~1", "~2"])
    expect(motor.locator(
        "[data-domain=rotational][data-pin] .pin-label")).to_have_text(["R", "C"])
    expect(motor.locator(
        "[data-domain=electrical][data-pin] .pin-label")).to_have_text("n")
    for key, unit in {"Rs": "Ω", "Rr": "Ω", "Lls": "H", "Llr": "H", "Lm": "H"}.items():
        expect(page.locator(f"[data-param={key}] + span")).to_have_text(unit)
    for key in ("psiAlpha", "psiBeta"):
        expect(page.locator(f"[data-initial={key}] + span")).to_have_text("Wb")
    page.fill("[data-initial=iBeta]", "2")
    page.fill("[data-initial=psiAlpha]", "0.12")
    for key in ("iBeta", "psiAlpha", "ia", "vAlpha", "Te"):
        page.check(f"[data-read={key}]")
        expect(page.locator(f"[data-write={key}]")).to_have_count(0)
    motor.locator("[data-pin=abc]").drag_to(supply.locator("[data-pin=abc]"))
    motor.locator("[data-pin=n]").drag_to(ground.locator("[data-pin=p]"))
    motor.locator("[data-pin=C]").drag_to(case.locator("[data-pin=p]"))
    page.click("#run")
    page.fill("#dirname", "induction")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    with np.load(server[0] / "induction/result.npz", allow_pickle=False) as result:
        assert result["IM1_psiAlpha"][0] == pytest.approx(0.12)
        assert result["IM1_iBeta"][0] == pytest.approx(2)
        assert result["IM1_Te"][0] > 0
        assert result["IM1_ib"][0] == pytest.approx(np.sqrt(3))
        assert result["IM1_w"][1] > 0
    with page.context.expect_page() as opened:
        page.click("#viewer-link")
    viewer = opened.value
    block = viewer.locator('#list [data-block="IM1"]')
    expect(block).to_have_attribute("data-domain", "threePhase")
    filter_quantity(viewer, "flux")
    expect(block.locator(".signal:visible")).to_have_count(2)
    viewer.click("#stack")
    for key in ("psiAlpha", "psiBeta"):
        row = block.locator(f'.signal:has(input[value="IM1_{key}"])')
        expect(row).to_have_attribute("title", f"IM1_{key}  内部物理変数")
        row.locator("input").check()
    expect(viewer.locator(".plot-heading h3")).to_have_text("鎖交磁束 [Wb]")
    viewer.close()


def test_edit_drive_delays_in_legacy_diagram(page, server):
    data = circuit("Motor1", "TInterface1", "RInterface1")
    for block in data["blocks"]:
        del block["parameters"]["timeConstant"], block["parameters"]["delaySteps"]
    open_diagram(page, data, [(-210, 0), (0, 0), (210, 0)])
    page.keyboard.press("f")
    for block in data["blocks"]:
        row = page.locator(f'#block-results [data-block-id="{block["id"]}"]')
        expect(row).to_contain_text("timeConstant = 0 s")
        expect(row).to_contain_text("delaySteps = 0")
        row.click()
        expect(page.locator(
            "[data-param=timeConstant] + span")).to_have_text("s")
        expect(page.locator("#inspector")).to_contain_text("1次遅れの時定数")
        for key, invalid, error, valid in [
            ("timeConstant", "-0.1", "nonnegative",
             "0.025"), ("delaySteps", "1.5", "delaySteps", "2"),
        ]:
            field = page.locator(f"[data-param={key}]")
            expect(field).to_have_value("0")
            field.fill(invalid)
            field.press("Enter")
            expect(field).to_have_attribute(
                "data-error", "editor.invalid." + error)
            field.fill(valid)
            page.check(f"[data-read={key}]")
            expect(page.locator(f"[data-write={key}]")).to_have_count(0)
    switch_language(page, "en")
    expect(page.locator("#inspector")).to_contain_text(
        "First-order time constant")
    expect(page.locator("#inspector")).to_contain_text("Delay (steps)")
    switch_language(page, "ja")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "drive-delays")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    saved = json.loads((server[0] / "drive-delays/diagram.json").read_bytes())
    for block in saved["blocks"]:
        assert block["parameters"]["timeConstant"] == 0.025
        assert block["parameters"]["delaySteps"] == 2
        assert block["controller"] == {"read": ["timeConstant", "delaySteps"]}

    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="drive-delays").click()
    page.click("#submit")
    for block in data["blocks"]:
        page.click(f'#drawing [data-id="{block["id"]}"] .block-name')
        expect(page.locator("[data-param=timeConstant]")
               ).to_have_value("0.025")
        expect(page.locator("[data-param=delaySteps]")).to_have_value("2")


def test_stepper_motor_wiring_step_angle_and_waveforms(page, server, place):
    page.fill("[data-setting=time_step]", "0.0001")
    page.fill("[data-setting=end_time]", "0.002")
    supply = place("ConstantVoltage", 110, 300, rotate=True)
    ground = place("Ground", 110, 470)
    case = place("RotationalReference", 525, 465)
    page.fill("#search", "ステッピングモータ")
    expect(page.locator("#blocks .tile:visible")).to_have_text("ステッピング モーター")
    motor = place("StepperMotor", 325, 250)
    expect(motor.locator(".block-name")).to_have_text("Stepper1")
    expect(motor.locator(".block-value")).to_have_text("1.8 deg")
    expect(motor.locator("[data-domain=electrical][data-pin] .pin-label")
           ).to_have_text(["A+", "A−", "B+", "B−"])
    expect(motor.locator(
        "[data-domain=rotational][data-pin] .pin-label")).to_have_text(["R", "C"])
    angle = page.locator("[data-param=stepAngle]")
    expect(angle).to_have_value("1.8")
    expect(page.locator("[data-param=stepAngle] + span")).to_have_text("deg")
    angle.fill("0.9")
    angle.press("Enter")
    expect(motor.locator(".block-value")).to_have_text("0.9 deg")
    expect(page.locator("[data-initial] + span")
           ).to_have_text(["A", "A", "deg", "deg/s", "N·m"])
    for key in ("ia", "ib", "va", "vb", "Te", "phi", "w", "tau"):
        expect(page.locator(f"[data-read={key}]")).to_have_count(1)
        expect(page.locator(f"[data-write={key}]")).to_have_count(0)
    page.check("[data-read=Te]")
    page.check("[data-read=phi]")
    motor.locator("[data-pin=C]").drag_to(case.locator("[data-pin=p]"))
    for pin in ("p", "n"):
        motor.locator(
            f"[data-pin=b{pin}]").drag_to(supply.locator(f"[data-pin={pin}]"))
    supply.locator("[data-pin=n]").drag_to(ground.locator("[data-pin=p]"))
    page.click("#run")
    page.fill("#dirname", "stepper")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    diagram = json.loads((server[0] / "stepper/diagram.json").read_bytes())
    assert diagram["blocks"][-1]["parameters"]["stepAngle"] == pytest.approx(
        np.deg2rad(0.9))
    with page.context.expect_page() as opened:
        page.click("#viewer-link")
    viewer = opened.value
    block = viewer.locator('#list [data-block="Stepper1"]')
    expect(block).to_have_attribute("data-domain", "electrical")
    expect(block.locator(".signal small")).to_have_text([
        "a 相電流 [A]", "b 相電流 [A]", "a 相電圧 [V]", "b 相電圧 [V]",
        "相対角度 [rad]", "相対角速度 [rad/s]", "トルク [N·m]", "電磁トルク [N·m]",
    ])
    viewer.check('#list input[value="Stepper1_Te"]')
    expect(viewer.locator(".legend")).to_have_text("Stepper1.Te")
    viewer.close()


def test_dc_motor_locked_shaft_and_reaction_torque(page, server, place):
    page.fill("[data-setting=end_time]", "0.1")
    supply = place("ConstantVoltage", 110, 240, rotate=True)
    ground = place("Ground", 110, 410)
    fixed = place("RotationalReference", 520, 175)
    housing = place("RotationalReference", 520, 400)
    motor = place("DCMotor", 310, 240)
    expect(page.locator("#block-name")).to_have_value("Motor1")
    expect(motor.locator(
        "[data-domain=electrical][data-pin]")).to_have_count(2)
    shaft = motor.locator("[data-pin=flange]")
    support = motor.locator("[data-pin=support]")
    expect(shaft).to_have_attribute("data-domain", "rotational")
    expect(support).to_have_attribute("data-domain", "rotational")
    for key, location in [("p", "-30 -70"), ("n", "-30 70"), ("flange", "30 -70"), ("support", "30 70")]:
        expect(motor.locator(
            f"[data-pin={key}]")).to_have_attribute("transform", f"translate({location})")
    expect(page.locator(".controller-io")).to_contain_text("相対角速度")
    for key, unit in [("v", "V"), ("i", "A"), ("phi", "deg"), ("w", "deg/s"), ("tau", "N·m")]:
        expect(page.locator(f"[data-initial={key}] + span")).to_have_text(unit)
    page.fill("[data-param=k]", "2")
    page.check("[data-write=k]")
    page.check("[data-read=w]")
    shaft.drag_to(supply.locator("[data-pin=p]"))
    expect(page.locator("#toast")).to_contain_text("直接接続できません")
    expect(page.locator("#drawing .wire")).to_have_count(0)
    shaft.drag_to(fixed.locator("[data-pin=p]"))
    support.drag_to(housing.locator("[data-pin=p]"))
    for pin in ("p", "n"):
        supply.locator(
            f"[data-pin={pin}]").drag_to(motor.locator(f"[data-pin={pin}]"))
    supply.locator("[data-pin=n]").drag_to(ground.locator("[data-pin=p]"))
    expect(page.locator(
        "#drawing .wire[data-domain=rotational]")).to_have_count(2)
    page.click("#run")
    page.fill("#dirname", "locked-motor")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    with np.load(server[0] / "locked-motor/result.npz", allow_pickle=False) as result:
        np.testing.assert_allclose(result["Motor1_w"], 0)
        np.testing.assert_allclose(
            result["Motor1_i"], (1 - np.exp(-50 * result["time"])) / 10)
        np.testing.assert_allclose(result["Motor1_k"], 2)
        np.testing.assert_allclose(
            result["Motor1_tau"], -2 * result["Motor1_i"])
        np.testing.assert_allclose(result["RRef1_tau"], -result["Motor1_tau"])
        np.testing.assert_allclose(result["RRef2_tau"], result["Motor1_tau"])


def test_sources_and_switch_round_trip_and_control(page, server, place):
    canvas = page.locator("#canvas")
    blocks = canvas.locator(".block")

    page.fill("[data-setting=time_step]", "0.005")
    page.fill("[data-setting=end_time]", "0.02")
    for kind, y, parameters in [
        ("SineVoltage", 105, {"V": 4, "f": 25, "phase": 90}),
        ("SineCurrent", 245, {"I": 0.25, "f": 50, "phase": -30}),
    ]:
        place(kind, 300, y)
        expect(page.locator("[data-param=phase] + span")).to_have_text("deg")
        for key, value in parameters.items():
            page.fill(f"[data-param={key}]", str(value))
            page.check(f"[data-read={key}]")
            page.check(f"[data-write={key}]")
        expect(page.locator("[data-write=i], [data-write=v]")).to_have_count(0)

    place("ConstantCurrent", 300, 385)
    page.check("[data-write=I]")
    page.check("[data-write=i]")
    expect(page.locator("[data-write=I]")).not_to_be_checked()
    place("IdealClosingSwitch", 300, 525)
    state = page.locator("select[data-param=control]")
    expect(state).to_have_value("0")
    state.select_option("1")
    expect(blocks.last.locator(".block-value")).to_contain_text("ON")
    page.fill("[data-param=Ron]", "0.5")
    page.fill("[data-param=Goff]", "0")
    for key in ("control", "Ron", "Goff"):
        page.check(f"[data-read={key}]")
        page.check(f"[data-write={key}]")
    place("Ground", 540, 505)
    expect(blocks.locator(".block-name")
           ).to_have_text(["Vac1", "Iac1", "I1", "SW1", "GND1"])

    # Four parallel branches share a known voltage. Positive current runs from p to n.
    for idx in range(3):
        for pin in ("p", "n"):
            blocks.nth(idx).locator(f"[data-pin={pin}]").drag_to(
                blocks.nth(idx + 1).locator(f"[data-pin={pin}]"))
    blocks.nth(3).locator(
        "[data-pin=n]").drag_to(blocks.last.locator("[data-pin=p]"))
    expect(canvas.locator(".wire")).to_have_count(7)
    page.keyboard.press("Control+s")
    page.fill("#dirname", "交流とスイッチ")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    folder = server[0] / "交流とスイッチ"
    ac_v, ac_i, dc_i, switch, _ = json.loads(
        (folder / "diagram.json").read_bytes())["blocks"]
    for block, amplitude, radians in [(ac_v, "V", np.pi / 2), (ac_i, "I", -np.pi / 6)]:
        keys = [amplitude, "f", "phase"]
        assert block["controller"] == {"read": keys, "write": keys}
        assert block["parameters"]["phase"] == pytest.approx(radians)
    assert dc_i["controller"]["write"] == ["i"]
    assert switch["parameters"] == {"control": 1, "Ron": 0.5, "Goff": 0}

    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="交流とスイッチ").click()
    page.click("#submit")
    for index, degrees in enumerate((90, -30)):
        blocks.nth(index).locator(".block-name").click()
        assert float(page.input_value(
            "[data-param=phase]")) == pytest.approx(degrees)
    expect(page.locator("#status")).to_contain_text("保存済み")
    blocks.nth(3).locator(".block-name").click()
    expect(state).to_have_value("1")
    expect(page.locator("[data-write=control]")).to_be_checked()
    script = folder / "controller.py"
    code = script.read_text(encoding="utf-8").replace(
        "        # <<< 制御処理",
        "        from math import isclose, pi\n"
        "        assert isclose(Vac1_phase, pi / 2) and isclose(Iac1_phase, -pi / 6)\n"
        "        SW1_control = time >= 0.01\n        I1_i = 1.5\n        # <<< 制御処理")
    script.write_text(code, encoding="utf-8")
    page.click("#run")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    with np.load(folder / "result.npz", allow_pickle=False) as result:
        time = result["time"]
        np.testing.assert_allclose(time, np.linspace(0, 0.02, 5))
        voltage = 4 * np.cos(2 * np.pi * 25 * time)
        np.testing.assert_allclose(result["Vac1_v"], voltage, atol=1e-12)
        np.testing.assert_allclose(
            result["Iac1_i"], 0.25 * np.sin(2 * np.pi * 50 * time - np.pi / 6))
        np.testing.assert_allclose(result["I1_i"], 1.5)
        np.testing.assert_allclose(result["SW1_i"], np.where(
            time >= 0.01, voltage / 0.5, 0), atol=1e-12)
        np.testing.assert_allclose(
            result["Vac1_i"], -(result["SW1_i"] + result["Iac1_i"] + result["I1_i"]))

    with page.context.expect_page() as opened:
        page.click("#viewer-link")
    viewer = opened.value
    expect(viewer.locator("#list summary span")).to_have_text(
        ["交流電圧源", "交流電流源", "直流電流源", "理想スイッチ", "グラウンド"])
    viewer.fill("#filter", "AC Current Source")
    expect(viewer.locator("#list summary:visible")).to_have_count(1)
    viewer.check('#list input[value="Iac1_i"]')
    expect(viewer.locator(".legend")).to_have_text("Iac1.i")
    viewer.close()


@pytest.mark.parametrize("kind,pins,value,heat_offset", [
    ("DiodeWithHeat", ["p", "n"], "Vt = 0.04 V", "0 -60"),
    ("ZenerDiodeWithHeat", ["p", "n"], "VZ = 15 V", "0 -60"),
    ("MOSFETWithHeat", ["D", "G", "S"], "Vth = 2.5 V", "60 0"),
    ("IGBTWithHeat", ["C", "G", "E"], "Vth = 6 V", "60 0"),
    ("ThyristorWithHeat", ["A", "G", "K"], "VDRM = 100 V", "0 60"),
])
def test_semiconductor_heat_port(page, place, kind, pins, value, heat_offset):
    mass = place("ThermalMass", 520, 340)
    device = place(kind, 180, 260)
    expect(device.locator(".block-value")).to_have_text(value)
    contacts = device.locator("[data-pin][data-domain=electrical]")
    assert [pin.get_attribute("data-pin") for pin in contacts.all()] == pins
    heat = device.locator("[data-pin=heatPort][data-domain=thermal]")
    expect(heat).to_have_attribute("transform", f"translate({heat_offset})")
    expect(device.locator(".heat-lead")).to_have_count(1)
    expect(page.locator("[data-initial=Q_flow] + span")).to_have_text("W")
    expect(page.locator("[data-initial=T] + span")).to_have_text("K")
    expect(page.locator("[data-write=delaySteps]")).to_have_count(0)
    page.fill("[data-param=delaySteps]", "3")
    page.check("[data-read=T]")
    page.check("[data-write=tau]")
    if kind == "ThyristorWithHeat":
        field = page.locator("[data-param=VGT]")
        field.fill("0.65")
        field.press("Enter")
        expect(field).to_have_attribute("data-error",
                                        "editor.invalid.thyristorGateVoltage")
        field.press("Escape")
    heat.drag_to(mass.locator("[data-pin=p]"))
    wire = page.locator("#drawing .wire[data-domain=thermal] .hit")
    device.locator(".block-name").click()
    expect(page.locator(
        ".connection[data-domain=thermal] .target-link")).to_have_text("Mass1.p")
    expect(page.locator("[data-param=delaySteps]")).to_have_value("3")
    start = wire.get_attribute("points").split()[0]
    page.keyboard.press("r")
    assert wire.get_attribute("points").split()[0] != start


def test_battery_lookup_tables(page, place, server):
    place("BatteryCell", 210, 190)
    button = page.locator("#edit-battery-tables")
    expect(button).to_contain_text("ルックアップテーブル")
    expect(page.locator(
        "[data-read$=Table], [data-write$=Table]")).to_have_count(0)
    expect(page.locator("[data-write=capacity]")).to_have_count(1)
    button.click()
    expect(page.locator("#battery-tables textarea")).to_have_count(6)

    def field(key):
        return page.locator(f"#battery-tables [data-param={key}]")

    reference = json.loads(field("EmTable").input_value())
    assert np.shape(reference) == (3, 10)
    field("socTable").fill("[0, 1.2]")
    page.click("#battery-apply")
    expect(page.locator("#battery-error")).to_contain_text("0 から 1")
    for key, bad, valid in [
        ("socTable", "[0, 0.5, 0.5]", "[0., .5, 1.0,]"),
        ("temperatureTable", "[-1, 300]", "[+280., 3.0e2]"),
        ("EmTable", "[[3, 3.5], [3.2, 3.7, 4.2]]",
         "[[3.0, 3.5, 4.0],\n [3.2, 3.7, 4.2]]"),
        ("R0Table", "[[0, 1, 2], [1, 2, 3]]",
         "[[1.e-3, .002, .003], [.002, .003, .004]]"),
        ("R1Table", "[[1, 1, 1], [1, 1, 1e999]]",
         "[[.01, .02, .03], [.02, .03, .04]]"),
        ("tauTable", "[[1, 2, 3], [4, 5, '6']]", "[[1, 2, 3], [4, 5, 6]]"),
    ]:
        field(key).fill(bad)
        page.click("#battery-apply")
        expect(page.locator("#battery-error")).to_contain_text(key)
        expect(field(key)).to_be_focused()
        field(key).fill(valid)
    page.click("#battery-apply")
    expect(page.locator("#dialog")).not_to_be_visible()
    page.keyboard.press("Control+z")
    button.click()
    assert json.loads(field("EmTable").input_value()) == reference
    field("socTable").fill("[0, 1]")
    page.click("#battery-cancel")
    page.keyboard.press("Control+y")
    page.keyboard.press("Control+d")
    button.click()
    page.click("#battery-reset")
    page.click("#battery-apply")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "cell-tables")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    saved = json.loads((server[0] / "cell-tables/diagram.json").read_bytes())
    first, second = [block["parameters"] for block in saved["blocks"]]
    assert first["socTable"] == [
        0, 0.5, 1] and first["temperatureTable"] == [280, 300]
    assert first["R0Table"][0] == [0.001, 0.002, 0.003]
    assert first["EmTable"] == [[3, 3.5, 4], [3.2, 3.7, 4.2]]
    assert second["EmTable"] == reference

    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="cell-tables").click()
    page.click("#submit")
    switch_language(page, "en")
    page.locator("#canvas .block-name", has_text="Cell1").click()
    expect(button).to_contain_text("Edit lookup tables")
    button.click()
    assert json.loads(field("tauTable").input_value()) == [
        [1, 2, 3], [4, 5, 6]]


def test_battery_lookup_preview_interpolates_without_changing_initial_values(page, place):
    place("BatteryCell", 210, 190)
    page.click("#edit-battery-tables")
    chart, value = page.locator(
        "#battery-chart"), page.locator("#battery-value")
    expect(chart.locator("polyline")).to_have_count(3)
    expect(page.locator("#battery-title")).to_have_text("開回路電圧 Em [V]")
    expect(page.locator("#battery-charge")).to_have_value("0.78")
    expect(page.locator("#battery-temperature")).to_have_value("288.15")
    for key, unit in [("R0", "Ω"), ("R1", "Ω"), ("tau", "s")]:
        page.click(f"[data-curve={key}Table]")
        expect(value).to_contain_text(unit)
    page.fill("#battery-tables [data-param=socTable]", "[.1, .4, 1]")
    expect(chart).to_be_hidden()
    expect(page.locator("#battery-message")).to_contain_text("tauTable")
    page.fill("#battery-tables [data-param=temperatureTable]", "[280, 300]")
    # Preview this matrix as soon as it fits the new axes, even while the other tables are invalid.
    voltage = page.locator("#battery-tables [data-param=EmTable]")
    voltage.fill("[[3, 3.3, 4.2], [3.4, 3.7, 4.6]]")
    expect(chart).to_be_visible()
    expect(chart.locator("polyline")).to_have_count(2)
    expect(page.locator("#battery-legend span")
           ).to_have_text(["280 K", "300 K"])
    expect(page.locator("[data-curve=EmTable]")
           ).to_have_attribute("aria-pressed", "true")
    page.fill("#battery-charge", "0.25")
    page.fill("#battery-temperature", "290")
    expect(value).to_have_text("3.35 V")
    voltage.fill("[[3, 3.3, 4.2], [3.4, 3.9, 4.6]]")
    expect(value).to_have_text("3.4 V")
    page.fill("#battery-temperature", "350")
    page.fill("#battery-charge", "0")
    expect(value).to_have_text("3.4 V")  # Both axes clamp to the nearest edge.
    page.fill("#battery-charge", "")
    expect(chart.locator(".lookup-marker circle")).to_have_count(0)
    plot = chart.locator("rect").bounding_box()
    page.mouse.move(plot["x"] + .5 * plot["width"],
                    plot["y"] + .5 * plot["height"])
    page.mouse.down()
    expect(chart.locator(".lookup-marker circle")).to_have_count(1)
    assert float(page.input_value("#battery-charge")
                 ) == pytest.approx(.5, abs=.01)
    page.mouse.move(plot["x"] + .8 * plot["width"],
                    plot["y"] + .5 * plot["height"])
    page.mouse.up()
    assert float(page.input_value("#battery-charge")
                 ) == pytest.approx(.8, abs=.01)
    page.click("#battery-reset")
    expect(chart.locator("polyline")).to_have_count(3)
    page.click("#battery-apply")
    expect(page.locator("#inspector [data-initial=soc]")).to_have_value("0.78")
    expect(page.locator("#inspector [data-initial=T]")).to_have_value("288.15")


def test_battery_cell_states_and_waveforms(page, place):
    cell = place("BatteryCell", 210, 190)
    expect(cell.locator(".block-value")).to_have_text("31 A·h")
    expect(cell.locator("[data-pin=heatPort]")
           ).to_have_attribute("transform", "translate(0 60)")
    expect(page.locator("#inspector [data-initial]")).to_have_count(3)
    expect(page.locator("[data-initial=vRC] + span")).to_have_text("V")
    for key, invalid, error in [("soc", "1.01", "fraction"), ("soc", "-0.01", "fraction"),
                                ("T", "-1", "temperature")]:
        field = page.locator(f"[data-initial={key}]")
        field.fill(invalid)
        field.press("Enter")
        expect(field).to_have_attribute(
            "data-error", f"editor.invalid.{error}")
        field.press("Escape")
    page.fill("[data-initial=soc]", "0.65")
    page.check("[data-read=soc]")
    page.check("[data-read=vRC]")
    expect(page.locator("[data-write=soc]")).to_have_count(0)
    load = place("Resistor", 210, 415)
    ground = place("Ground", 475, 415)
    for pin in ("p", "n"):
        cell.locator(
            f"[data-pin={pin}]").drag_to(load.locator(f"[data-pin={pin}]"))
    cell.locator("[data-pin=n]").drag_to(ground.locator("[data-pin=p]"))
    page.click("#run")
    page.fill("#dirname", "cell")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("実行完了", timeout=15000)
    with page.context.expect_page() as opened:
        page.click("#viewer-link")
    viewer = opened.value
    group = viewer.locator('#list [data-block="Cell1"]')
    expect(group).to_have_attribute("data-domain", "electrical")
    filter_quantity(viewer, "soc")
    expect(viewer.locator("#list .signal:visible small")).to_have_text("充電率")
    group.locator('input[value="Cell1_soc"]').check()
    expect(viewer.locator(".plot-heading h3")).to_have_text("充電率")
    filter_quantity(viewer, "v")
    expect(group.locator(".signal:visible small")
           ).to_have_text(["電圧 [V]", "分極電圧 [V]"])
    viewer.close()


def test_thermal_connections_rotation_and_round_trip(page, server):
    canvas = page.locator("#canvas")
    page.locator("[data-type=ResistorWithHeatTransfer]").drag_to(
        canvas, target_position={"x": 220, "y": 290})
    resistor = canvas.locator(".block", has_text="Rheat1")
    expect(resistor.locator(
        "[data-pin][data-domain=electrical]")).to_have_count(2)
    page.fill("[data-param=tau]", "0.1")
    delay = page.locator("[data-param=delaySteps]")
    delay.fill("2.5")
    delay.press("Enter")
    expect(delay).to_have_attribute("data-error", "editor.invalid.delaySteps")
    delay.fill("3")
    page.fill("[data-initial=Q_flow]", "0.5")
    page.check("[data-read=delaySteps]")
    page.check("[data-write=tau]")
    expect(page.locator("[data-write=delaySteps]")).to_have_count(0)

    page.locator("[data-type=ThermalMass]").drag_to(canvas,
                                                    target_position={"x": 500, "y": 290})
    mass = canvas.locator(".block", has_text="Mass1")
    expect(mass.locator("[data-pin]")).to_have_count(1)
    for kg, label in [("1", "1 kg"), ("0.025", "25 g"), ("5e-8", "50 µg"), ("0.0001", "100 mg")]:
        page.fill("[data-param=m]", kg)
        page.press("[data-param=m]", "Enter")
        expect(mass.locator(".block-value")).to_have_text(label)
    temperature = page.locator("[data-initial=T]")
    expect(temperature).to_have_value("293.15")
    temperature.fill("-2")
    temperature.press("Enter")
    expect(temperature).to_have_attribute(
        "data-error", "editor.invalid.temperature")
    temperature.fill("300")
    page.check("[data-read=T]")
    page.check("[data-read=Q_flow]")
    page.check("[data-write=c]")

    pin = mass.locator("[data-pin=p]")
    resistor.locator("[data-pin=p]").drag_to(pin)
    expect(canvas.locator(".wire")).to_have_count(0)
    expect(page.locator("#toast")).to_contain_text("直接接続できません")
    resistor.locator("[data-pin=heatPort]").drag_to(pin)
    wire = canvas.locator(".wire[data-domain=thermal] .hit")
    upright = wire.get_attribute("points").split()[0]
    resistor.locator(".block-name").click()
    expect(page.locator(
        ".connection[data-domain=thermal] .target-link")).to_have_text("Mass1.p")
    page.keyboard.press("r")
    rotated = wire.get_attribute("points").split()[0]
    page.keyboard.press("Control+s")
    page.fill("#dirname", "熱回路")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    data = json.loads((server[0] / "熱回路/diagram.json").read_bytes())
    heat, load = data["blocks"]
    assert heat["parameters"] == {"R": 1, "tau": 0.1, "delaySteps": 3}
    assert heat["initial"] == {"v": 0, "i": 0, "T": 0, "Q_flow": 0.5}
    assert heat["controller"] == {"read": ["delaySteps"], "write": ["tau"]}
    assert load["initial"] == {"T": 300, "Q_flow": 0}
    assert load["parameters"]["m"] == 0.0001
    assert load["controller"] == {"read": ["T", "Q_flow"], "write": ["c"]}
    assert data["connections"][0]["from"] == {
        "block": heat["id"], "pin": "heatPort"}
    assert upright == f"{heat['x'] + 60},{-heat['y']}"
    assert rotated == f"{heat['x']},{-heat['y'] + 60}"

    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="熱回路").click()
    page.click("#submit")
    assert wire.get_attribute("points").split()[0] == rotated
    mass.locator(".block-name").click()
    expect(temperature).to_have_value("300")
    expect(page.locator("[data-write=c]")).to_be_checked()


def test_thermal_component_fields(page):
    page.fill("#search", "HeatTransfer")
    for kind, params, pins in [
        ("TemperatureSource", ["T0"], 2), ("HeatFlowRateSource", ["Q0"], 2),
        ("ConductiveHeatTransfer", ["k", "A", "L"],
         2), ("ConvectiveHeatTransfer", ["h", "A"], 2),
        ("RadiativeHeatTransfer", ["epsilon", "A"],
         2), ("PerfectInsulator", [], 1),
        ("ThermalResistance", ["R"], 2), ("ThermalReference", [], 1),
    ]:
        page.click(f"[data-type={kind}]")
        expect(page.locator(
            "#inspector .connection[data-domain=thermal]")).to_have_count(pins)
        assert [p.get_attribute("data-write")
                for p in page.locator("[data-write]").all()] == params
        assert [p.get_attribute("data-read") for p in page.locator("[data-read]").all()] == [
            *params, "T", "Q_flow"]
        if kind in ("ThermalResistance", "RadiativeHeatTransfer"):
            field = page.locator(f"[data-param={params[0]}]")
            field.fill("0" if kind == "ThermalResistance" else "1.1")
            field.press("Enter")
            assert not field.evaluate("el => el.validity.valid")
            field.fill("0.25")
            field.press("Enter")
            assert field.evaluate("el => el.validity.valid")
