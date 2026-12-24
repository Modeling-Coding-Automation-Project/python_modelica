"""Isothermal-liquid symbols, port domains and controller I/O in the editor."""

import json

from tests.browser.editor.helpers import switch_language
from tests.browser.helpers import expect


def test_liquid_library_and_terminal_layout(page):
    page.fill("#search", "等温流体")
    library = page.locator("#isothermal-liquid-blocks")
    expect(page.locator("#isothermal-liquid .count")).to_have_text("46")
    expect(library).not_to_contain_text("可変")
    assert library.locator("[data-category]").evaluate_all("els => els.map(e => e.dataset.category)") == [
        "Sources", "Basic", "Lines", "Volumes", "MotorsPumps", "Cylinders", "Valves", "DirectionalValves"]

    # Also exercise the larger sectional valves. Every connector needs a distinct
    # position on the editor grid and each signal must appear in the inspector.
    assert library.locator(".tile").evaluate_all("""tiles => {
        const catalog = JSON.parse(document.querySelector('#config').textContent).catalog;
        return tiles.filter(tile => {
            tile.click();
            const spec = catalog.find(b => b.type === tile.dataset.type);
            const block = document.querySelector('#drawing .block:last-child');
            const pins = [...block.querySelectorAll('[data-pin]')];
            const at = pins.map(p => p.getAttribute('transform'));
            const signals = {...spec.initial, ...spec.measurements};
            return pins.length !== spec.pins.length || new Set(at).size !== spec.pins.length
                || at.some(s => s.match(/-?\\d+/g).some(n => n % 10))
                || pins.some(p => spec.pinDomains[p.dataset.pin] !== p.dataset.domain)
                || Object.keys(signals).some(k => !document.querySelector('#inspector [data-read="' + k + '"]'))
                || spec.parameters.some(p => !document.querySelector('#inspector [data-write="' + p.name + '"]'))
                || /undefined|NaN|editor\\./.test(block.textContent + document.querySelector('#inspector').textContent);
        }).map(e => e.dataset.type);
    }""") == []
    switch_language(page, "en")
    expect(page.locator("#isothermal-liquid")).to_contain_text("Isothermal Liquid")
    expect(library).not_to_contain_text("Variable")
    expect(library.locator("[data-type=DoubleActingCylinder]")).to_have_text("Double-Acting Cylinder")


def test_liquid_flow_source_and_controlled_orifice(page, place):
    source = place("ConstVolumeSource", 200, 200)
    expect(page.locator("#inspector")).to_contain_text("吸入側の B")
    page.check("[data-write=flowRate]")
    orifice = place("SharpEdgedOrifice", 440, 200)
    expect(orifice.locator(".block-value")).to_have_text("Ø5 mm")
    for name, value in (("opening", "0.25"), ("reverseRatio", "0")):
        field = page.locator(f"[data-param={name}]")
        expect(field).to_have_value("1")
        field.fill(value)
        field.press("Enter")
        page.check(f"[data-write={name}]")
    expect(orifice.locator(".block-value")).to_have_text("25%")
    source.locator("[data-pin=B]").drag_to(orifice.locator("[data-pin=A]"))
    expect(page.locator("#drawing .wire[data-domain=isothermalLiquid]")).to_have_count(1)


def test_liquid_limits_are_checked_before_saving(page):
    for kind, field, value, error in [
        ("CounterbalanceValve", "initial=spool", "-0.1", "fraction"),
        ("LaminarRestriction", "param=opening", "-0.1", "fraction"),
        ("SharpEdgedOrifice", "param=opening", "1.1", "fraction"),
        ("SharpEdgedOrifice", "param=reverseRatio", "1.1", "fraction"),
        ("PCLSPump", "param=Dmin", "0.1", "limits"),
        ("HydraulicMotor", "param=Dconst", "-0.00001", "positive"),
        ("CheckValve", "param=dp_crack", "6000", "limits"),
        ("SuddenExpansion", "param=D_b", "0.01", "limits"),
        ("DoubleActingCylinder", "param=rodDiameter", "0.05", "limits"),
        ("VolumeOpen", "param=Vmax", "0.05", "liquidVolume"),
    ]:
        page.click(f"[data-type={kind}]")
        quantity = page.locator(f"[data-{field}]")
        quantity.fill(value)
        quantity.press("Enter")
        expect(quantity).to_have_attribute("data-error", "editor.invalid." + error)
        quantity.press("Escape")


def test_liquid_motion_ports_and_valve_control(page, place, server):
    pump = place("ConstantDisplacementPump", 150, 420)
    expect(pump.locator("[data-pin=p]")).to_have_attribute("data-domain", "rotational")
    expect(page.locator("[data-initial=w] + span")).to_have_text("deg/s")
    displacement = page.locator("[data-param=Dconst]")
    displacement.fill("-0.00001")
    displacement.press("Enter")
    page.check("[data-write=Dconst]")
    cylinder = place("DoubleActingCylinder", 390, 140)
    expect(cylinder.locator("[data-pin=p]")).to_have_attribute("data-domain", "translational")
    expect(page.locator("[data-initial=pA] + span")).to_have_text("Pa")
    position = page.locator("[data-initial=s]")
    position.fill("0.2")
    position.press("Enter")
    expect(position).to_have_attribute("data-error", "editor.invalid.liquidStroke")
    position.fill("0.05")
    position.press("Enter")

    valve = place("V4_3OCTandem", 390, 360)
    control = page.locator("input[data-param=control]")
    control.fill("-1.1")
    control.press("Enter")
    expect(control).to_have_attribute("data-error", "editor.invalid.signedFraction")
    control.fill("-0.4")
    control.press("Enter")
    expect(valve.locator(".block-value")).to_have_text("u = -0.4")
    page.check("[data-write=control]")
    page.check("[data-write=timeConstant]")
    for key in ("pP", "qA", "spool"):
        page.check(f"[data-read={key}]")
    pump.locator("[data-pin=p]").drag_to(valve.locator("[data-pin=P]"))
    expect(page.locator("#toast")).to_contain_text("直接接続できません")
    expect(page.locator("#drawing .wire")).to_have_count(0)
    pump.locator("[data-pin=A]").drag_to(valve.locator("[data-pin=P]"))
    for key in ("A", "B"):
        valve.locator(f"[data-pin={key}]").drag_to(cylinder.locator(f"[data-pin={key}]"))
    expect(page.locator("#drawing .wire[data-domain=isothermalLiquid]")).to_have_count(3)
    page.keyboard.press("Control+s")
    page.fill("#dirname", "liquid-controls")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    pump, cylinder, valve = json.loads((server[0] / "liquid-controls/diagram.json").read_bytes())["blocks"]
    assert pump["parameters"]["Dconst"] == -1e-5
    assert pump["controller"]["write"] == ["Dconst"]
    assert cylinder["initial"]["s"] == .05
    assert valve["parameters"]["control"] == -.4
    assert valve["controller"] == {"write": ["control", "timeConstant"], "read": ["pP", "qA", "spool"]}
