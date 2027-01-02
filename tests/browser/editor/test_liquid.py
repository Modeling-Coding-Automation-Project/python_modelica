"""Liquid symbols, port domains and controller I/O in the editor."""

import json

from tests.browser.editor.helpers import switch_language
from tests.browser.helpers import expect, file_command


def check_liquid_terminals(library):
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
            const transfer = spec.parameters.some(p => p.name === 'delaySteps');
            return pins.length !== spec.pins.length || new Set(at).size !== spec.pins.length
                || at.some(s => s.match(/-?\\d+/g).some(n => n % 10))
                || pins.some(p => spec.pinDomains[p.dataset.pin] !== p.dataset.domain)
                || Object.keys(signals).some(k => !document.querySelector('#inspector [data-read="' + k + '"]'))
                || spec.parameters.some(p => {
                    const fixed = transfer && ['timeConstant', 'delaySteps'].includes(p.name);
                    const write = document.querySelector('#inspector [data-write="' + p.name + '"]');
                    return !document.querySelector('#inspector [data-read="' + p.name + '"]') || !!write === fixed;
                })
                || /undefined|NaN|editor\\./.test(block.textContent + document.querySelector('#inspector').textContent);
        }).map(e => e.dataset.type);
    }""") == []


def test_liquid_library_and_terminal_layout(page):
    page.fill("#search", "等温液体")
    library = page.locator("#isothermal-liquid-blocks")
    expect(page.locator("#isothermal-liquid .count")).to_have_text("49")
    expect(library).not_to_contain_text("可変")
    assert library.locator("[data-category]").evaluate_all("els => els.map(e => e.dataset.category)") == [
        "Sources", "Basic", "Lines", "Volumes", "MotorsPumps", "Brakes", "Cylinders", "Valves",
        "DirectionalValves", "Sensors"]
    expect(library.locator(
        "[data-type=HydrodynamicRotor]")).to_have_text("流体羽根車")
    expect(library.locator(
        "[data-type=HydraulicDiscBrake]")).to_have_text("油圧ディスクブレーキ")
    check_liquid_terminals(library)
    switch_language(page, "en")
    expect(page.locator("#isothermal-liquid")
           ).to_contain_text("Isothermal Liquid")
    expect(library).not_to_contain_text("Variable")
    expect(library.locator("[data-type=DoubleActingCylinder]")
           ).to_have_text("Double-Acting Cylinder")
    expect(library.locator("[data-type=HydrodynamicRotor]")
           ).to_have_text("Hydrodynamic Rotor")
    expect(library.locator("[data-type=HydraulicDiscBrake]")
           ).to_have_text("Hydraulic Disc Brake")


def test_thermal_liquid_library_and_terminal_layout(page):
    page.fill("#search", "熱液体")
    library = page.locator("#thermal-liquid-blocks")
    expect(page.locator("#thermal-liquid .count")).to_have_text("10")
    assert library.locator("[data-category]").evaluate_all("els => els.map(e => e.dataset.category)") == [
        "Sources", "Basic", "Lines", "Volumes", "Sensors"]
    expect(library.locator("[data-type=TLChamber]")).to_have_text("混合タンク")
    expect(library.locator(
        "[data-type=TLMechanicalValve]")).to_have_text("機械式絞り弁")
    expect(library.locator(
        "[data-type=TLHydraulicMotor]")).to_have_text("液圧モーター")
    check_liquid_terminals(library)
    switch_language(page, "en")
    expect(page.locator("#thermal-liquid")).to_contain_text("Thermal Liquid")
    expect(library.locator("[data-type=TLChamber]")
           ).to_have_text("Mixing Tank")
    expect(library.locator("[data-type=TLMechanicalValve]")
           ).to_have_text("Mechanically Operated Valve")
    expect(library.locator("[data-type=TLHydraulicMotor]")
           ).to_have_text("Hydraulic Motor")


def test_thermal_liquid_presets_and_preview(page, place, server):
    liquid = page.get_by_label("液体の種類")
    preview = page.locator("#liquid-properties")
    fraction = page.locator("[data-setting=thermal_liquid_concentration]")
    basis = page.locator("[data-setting=thermal_liquid_basis]")
    expect(liquid).to_have_value("ConstantWater")
    expect(preview).to_have_count(0)
    for name in ["Diesel", "JetA", "SAE5W30"]:
        liquid.select_option(name)
        expect(liquid.locator("option:checked")).to_contain_text("近似")
        expect(preview.locator("dd")).to_have_count(8)
    liquid.select_option("Seawater")
    expect(basis).to_have_count(0)
    expect(fraction).to_have_value("0.035")
    fraction.fill("0.121")
    fraction.press("Enter")
    expect(page.locator("#toast")).to_contain_text("0.12")
    fraction.press("Escape")
    liquid.select_option("Glycerol")
    expect(fraction).to_have_value("0.1")
    expect(basis).to_have_count(0)
    expect(page.locator(".liquid-preview:has(#liquid-properties)")
           ).to_contain_text("外挿値")
    liquid.select_option("PropyleneGlycol")
    expect(basis).to_have_value("mass")
    basis.select_option("volume")
    liquid.select_option("Water")
    expect(fraction).to_have_count(0)
    expect(basis).to_have_count(0)
    density = preview.locator("[data-property=density]")
    expect(density).to_contain_text("998")
    place("TLPipe", 300, 200)
    expect(page.locator(
        "[data-param=viscosity], [data-read=viscosity], [data-write=viscosity]")).to_have_count(0)
    expect(page.locator("#inspector")).to_contain_text("水（温度依存）")
    page.click("#canvas", position={"x": 100, "y": 150})
    page.keyboard.press("Control+s")
    page.fill("#dirname", "water-properties")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    settings = json.loads(
        (server[0] / "water-properties/diagram.json").read_bytes())["settings"]
    assert {k: v for k, v in settings.items() if k.startswith("thermal_liquid")} == {
        "thermal_liquid_fluid": "Water"}
    temperature = page.locator("#liquid-temperature")
    temperature.fill("333.15")
    temperature.press("Enter")
    expect(density).to_contain_text("983")
    temperature.fill("900")
    temperature.press("Enter")
    expect(preview).to_contain_text("900")
    expect(density).to_have_count(0)
    expect(page.locator("#status")).to_contain_text("保存済み")


def test_jet_a_preview_at_lowest_measured_temperature(page):
    page.get_by_label("液体の種類").select_option("JetA")
    expect(page.locator(".liquid-preview:has(#liquid-properties)")
           ).to_contain_text("FuelLib POSF10325")
    temperature = page.locator("#liquid-temperature")
    temperature.fill("233.15")
    temperature.press("Enter")
    preview = page.locator("#liquid-properties")
    expect(preview).to_contain_text("233.15 – 473.15 K")
    expect(preview.locator("[data-property=density]")
           ).to_contain_text("843.87")
    expect(preview.locator(
        "[data-property=kinematic_viscosity]")).to_contain_text("9.2000e-6")


def test_thermal_liquid_fraction_and_two_phase_choice_round_trip(page, place, server):
    liquid = page.locator("[data-setting=thermal_liquid_fluid]")
    fraction = page.locator("[data-setting=thermal_liquid_concentration]")
    basis = page.locator("[data-setting=thermal_liquid_basis]")
    page.get_by_label("作動流体").select_option("R134a")
    liquid.select_option("EthyleneGlycol")
    expect(page.locator(".liquid-preview:has(#liquid-properties)")
           ).to_contain_text("MEG")
    fraction.fill("0.05")
    fraction.press("Enter")
    basis.select_option("volume")
    expect(basis).to_have_value("mass")
    expect(page.locator("#toast")).to_contain_text("0.1")
    fraction.fill("0.3")
    fraction.press("Enter")
    basis.select_option("volume")
    expect(page.locator(".liquid-preview:has(#liquid-properties)")
           ).to_contain_text("AEG")
    expect(fraction).to_have_value("0.3")
    for value in ("0.09", "0.61"):
        fraction.fill(value)
        fraction.press("Enter")
        expect(fraction).to_have_attribute(
            "data-error", "editor.invalid.concentration")
        fraction.press("Escape")
    page.keyboard.press("Control+z")
    expect(basis).to_have_value("mass")
    page.keyboard.press("Control+y")
    expect(basis).to_have_value("volume")
    place("TLChamber", 330, 170)
    page.keyboard.press("Control+s")
    page.fill("#dirname", "glycol")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    data = json.loads((server[0] / "glycol/diagram.json").read_bytes())
    assert data["settings"]["thermal_liquid_fluid"] == "EthyleneGlycol"
    assert data["settings"]["thermal_liquid_basis"] == "volume"
    assert data["settings"]["thermal_liquid_concentration"] == .3
    assert data["settings"]["two_phase_fluid"] == "R134a"
    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="glycol").click()
    page.click("#submit")
    expect(basis).to_have_value("volume")
    expect(fraction).to_have_value("0.3")
    switch_language(page, "en")
    expect(page.get_by_label("Liquid type").locator(
        "option:checked")).to_have_text("Ethylene glycol in water")
    expect(page.get_by_label("Working fluid")).to_have_value("R134a")
    expect(page.locator("#liquid-properties")
           ).to_contain_text("Dynamic viscosity")


def test_thermal_liquid_change_preserves_viscosity_bindings(page, place):
    pipe = place("TLPipe", 300, 200)
    liquid = page.locator("[data-setting=thermal_liquid_fluid]")
    viscosity = page.locator("[data-param=viscosity]")
    viscosity.fill("0.003")
    viscosity.press("Enter")
    for mode in ("read", "write"):
        binding = page.locator(f"[data-{mode}=viscosity]")
        binding.check()
        page.click("#canvas", position={"x": 100, "y": 150})
        liquid.select_option("Water")
        expect(page.locator("#toast")).to_contain_text("TLPipe1")
        expect(liquid).to_have_value("ConstantWater")
        pipe.click()
        expect(binding).to_be_checked()
        binding.uncheck()
    page.check("[data-write=viscosity]")
    page.focus("#canvas")
    page.keyboard.press("Control+Shift+x")
    page.click("#canvas", position={"x": 100, "y": 150})
    liquid.select_option("Water")
    expect(liquid).to_have_value("Water")
    pipe.click()
    page.click("[data-write=viscosity]")
    expect(page.locator("[data-write=viscosity]")).to_have_count(0)
    page.click("#canvas", position={"x": 100, "y": 150})
    liquid.select_option("ConstantWater")
    pipe.click()
    expect(viscosity).to_have_value("0.003")


def test_two_phase_fluid_library_and_terminal_layout(page):
    page.fill("#search", "二相流体")
    library = page.locator("#two-phase-fluid-blocks")
    expect(page.locator("#two-phase-fluid .count")).to_have_text("8")
    expect(library.locator("[data-type=TPTurbine]")).to_have_text("蒸気タービン")
    assert library.locator("[data-category]").evaluate_all("els => els.map(e => e.dataset.category)") == [
        "Sources", "Basic", "Volumes", "Sensors"]
    check_liquid_terminals(library)
    library.locator("[data-type=TPReceiverAccumulator]").click()
    expect(page.locator("[data-initial=M] + span")).to_have_text("kg")
    expect(page.locator("[data-initial=U] + span")).to_have_text("J")
    receiver = page.locator("#drawing .block:last-child")
    for side in ("A", "B"):
        liquid = receiver.locator(f"[data-pin={side}L]")
        vapor = receiver.locator(f"[data-pin={side}V]")
        assert vapor.bounding_box()["y"] < liquid.bounding_box()["y"]
    expect(receiver.locator("[data-pin=heatPort]")
           ).to_have_attribute("data-domain", "thermal")
    library.locator("[data-type=TPTurbine]").click()
    expect(page.locator("[data-param=nominalSpeed] + span")
           ).to_have_text("deg/s")
    expect(page.locator("#drawing .block:last-child .block-value")
           ).to_have_text("η = 80%")
    switch_language(page, "en")
    expect(page.locator("#two-phase-fluid")).to_contain_text("Two-Phase Fluid")
    expect(library.locator("[data-type=TPReceiverAccumulator]")
           ).to_have_text("Receiver Accumulator")
    expect(library.locator("[data-type=TPTurbine]")
           ).to_have_text("Steam Turbine")


def test_two_phase_fluid_defaults_and_round_trip(page, place, server):
    fluid = page.get_by_label("作動流体")
    expect(fluid).to_have_value("Water")
    defaults = page.locator("#config").evaluate(
        "el => JSON.parse(el.textContent).twoPhaseFluids.find(f => f.id === 'R744')")
    place("TPReservoir", 160, 200)
    place("TPChamber", 380, 200)
    page.focus("#canvas")
    page.keyboard.press("Control+a")
    page.keyboard.press("g")
    expect(page.locator("#drawing .subsystem")).to_have_count(1)
    page.click("#canvas", position={"x": 100, "y": 150})
    fluid.select_option("R744")
    expect(page.locator("#inspector")).to_contain_text(
        "520,000 – 7,000,000 Pa")
    page.keyboard.press("Control+z")
    expect(fluid).to_have_value("Water")
    page.keyboard.press("Control+y")
    expect(fluid).to_have_value("R744")
    place("TPReceiverAccumulator", 550, 400)
    assert float(page.input_value("[data-initial=U]")) == defaults["U"]
    page.keyboard.press("Control+s")
    page.fill("#dirname", "refrigerant")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    data = json.loads((server[0] / "refrigerant/diagram.json").read_bytes())
    assert data["settings"]["two_phase_fluid"] == "R744"
    components = {b["type"]: b for b in data["blocks"][0]["diagram"]["blocks"]}
    assert components["TPReservoir"]["parameters"] == {
        "pressure": 1_000_000, "specificEnthalpy": defaults["h"]}
    assert components["TPChamber"]["initial"] == {"h": defaults["h"]}
    assert data["blocks"][1]["initial"] == {"M": 1, "U": defaults["U"]}
    file_command(page, "close")
    file_command(page, "open")
    page.locator("#folders button", has_text="refrigerant").click()
    page.click("#submit")
    expect(fluid).to_have_value("R744")
    switch_language(page, "en")
    expect(page.get_by_label("Working fluid").locator(
        "option:checked")).to_have_text("R744 (carbon dioxide)")


def test_two_phase_fluid_preserves_custom_values_and_validates_pressure(page, place):
    reservoir = place("TPReservoir", 320, 150)
    pressure = page.locator("[data-param=pressure]")
    enthalpy = page.locator("[data-param=specificEnthalpy]")
    pressure.fill("200000")
    pressure.press("Enter")
    enthalpy.fill("170000")
    enthalpy.press("Enter")
    page.click("#canvas", position={"x": 100, "y": 150})
    fluid = page.get_by_label("作動流体")
    fluid.select_option("R744")
    expect(page.locator("#toast")).to_contain_text("TPRes1")
    expect(fluid).to_have_value("Water")
    fluid.select_option("R134a")
    reservoir.click()
    expect(pressure).to_have_value("200000")
    expect(enthalpy).to_have_value("170000")
    pressure.fill("3900001")
    pressure.press("Enter")
    expect(pressure).to_have_attribute(
        "data-error", "editor.invalid.twoPhasePressure")
    expect(page.locator("#toast")).to_contain_text("3900000 Pa")
    # An inactive reservoir does not constrain the rest of the network.
    page.focus("#canvas")
    page.keyboard.press("Control+Shift+x")
    page.click("#canvas", position={"x": 100, "y": 150})
    fluid.select_option("R744")
    expect(fluid).to_have_value("R744")
    place("TPReservoir", 560, 150)
    expect(pressure).to_have_value("1000000")


def test_two_phase_fluid_rejects_thermal_liquid_port_but_connects_heat_port(page, place):
    boiler = place("TPChamber", 350, 170)
    expect(page.locator("[data-initial=h] + span")).to_have_text("J/kg")
    reservoir = place("TLReservoir", 570, 170)
    boiler.locator("[data-pin=B]").drag_to(reservoir.locator("[data-pin=A]"))
    expect(page.locator("#toast")).to_contain_text("直接接続できません")
    expect(page.locator("#drawing .wire")).to_have_count(0)
    supply = place("TPMassFlowSource", 120, 170)
    supply.locator("[data-pin=B]").drag_to(boiler.locator("[data-pin=A]"))
    expect(page.locator(
        "#drawing .wire[data-domain=twoPhaseFluid]")).to_have_count(1)
    insulator = place("PerfectInsulator", 350, 400)
    boiler.locator(
        "[data-pin=heatPort]").drag_to(insulator.locator("[data-pin=p]"))
    expect(page.locator(
        "#drawing .wire[data-domain=thermal]")).to_have_count(1)


def test_thermal_liquid_connections_and_heat_port(page, place, server):
    supply = place("TLReservoir", 115, 170)
    page.check("[data-write=temperature]")
    chamber = place("TLChamber", 350, 170)
    expect(chamber.locator(
        "[data-pin][data-domain=thermalLiquid]")).to_have_count(2)
    expect(chamber.locator("[data-pin=heatPort]")
           ).to_have_attribute("data-domain", "thermal")
    expect(page.locator("[data-initial=T] + span")).to_have_text("K")
    for key in ("TA", "HB", "T", "Q_flow"):
        page.check(f"[data-read={key}]")
    insulator = place("PerfectInsulator", 350, 410)
    tank = place("OpenTank", 570, 170)
    chamber.locator("[data-pin=B]").drag_to(tank.locator("[data-pin=A]"))
    expect(page.locator("#toast")).to_contain_text("直接接続できません")
    expect(page.locator("#drawing .wire")).to_have_count(0)
    supply.locator("[data-pin=A]").drag_to(chamber.locator("[data-pin=A]"))
    chamber.locator(
        "[data-pin=heatPort]").drag_to(insulator.locator("[data-pin=p]"))
    expect(page.locator(
        "#drawing .wire[data-domain=thermalLiquid]")).to_have_count(1)
    expect(page.locator(
        "#drawing .wire[data-domain=thermal]")).to_have_count(1)
    page.keyboard.press("Control+s")
    page.fill("#dirname", "thermal-liquid-controls")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    blocks = json.loads(
        (server[0] / "thermal-liquid-controls/diagram.json").read_bytes())["blocks"]
    assert blocks[0]["controller"]["write"] == ["temperature"]
    assert blocks[1]["controller"]["read"] == ["TA", "HB", "T", "Q_flow"]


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
    expect(page.locator(
        "#drawing .wire[data-domain=isothermalLiquid]")).to_have_count(1)


def test_liquid_limits_are_checked_before_saving(page):
    for kind, field, value, error in [
        ("TPReceiverAccumulator", "param=delaySteps", "0.5", "delaySteps"),
        ("TLChamber", "param=timeConstant", "-0.1", "nonnegative"),
        ("TPReservoir", "param=pressure", "999", "twoPhasePressure"),
        ("TPReservoir", "param=pressure", "10000001", "twoPhasePressure"),
        ("TPChamber", "initial=h", "-1", "nonnegative"),
        ("TPTurbine", "param=efficiency", "1.1", "fraction"),
        ("TPTurbine", "param=nominalSpeed", "0", "positive"),
        ("TPReceiverAccumulator", "initial=M", "0", "positive"),
        ("TPReceiverAccumulator", "initial=U", "-1", "nonnegative"),
        ("TLReservoir", "param=temperature", "-1", "nonnegative"),
        ("TLPipe", "initial=T", "-1", "temperature"),
        ("TLChamber", "initial=T", "-1", "temperature"),
        ("TLValve", "param=opening", "1.1", "fraction"),
        ("TLMechanicalValve", "param=stroke", "0", "positive"),
        ("TLHydraulicMotor", "param=Dconst", "0", "positive"),
        ("TLHydraulicMotor", "param=leakage", "-0.001", "nonnegative"),
        ("CounterbalanceValve", "initial=spool", "-0.1", "fraction"),
        ("LaminarRestriction", "param=opening", "-0.1", "fraction"),
        ("SharpEdgedOrifice", "param=opening", "1.1", "fraction"),
        ("SharpEdgedOrifice", "param=reverseRatio", "1.1", "fraction"),
        ("PCLSPump", "param=Dmin", "0.1", "limits"),
        ("HydraulicMotor", "param=Dconst", "-0.00001", "positive"),
        ("HydrodynamicRotor", "param=R", "0", "positive"),
        ("HydraulicDiscBrake", "param=effectiveRadius", "0", "positive"),
        ("HydraulicDiscBrake", "param=mu", "-0.1", "nonnegative"),
        ("HydraulicDiscBrake", "param=staticFrictionRatio", "0.9", "atLeastOne"),
        ("CheckValve", "param=dp_crack", "6000", "limits"),
        ("SuddenExpansion", "param=D_b", "0.01", "limits"),
        ("DoubleActingCylinder", "param=rodDiameter", "0.05", "limits"),
        ("VolumeOpen", "param=Vmax", "0.05", "liquidVolume"),
    ]:
        page.click(f"[data-type={kind}]")
        quantity = page.locator(f"[data-{field}]")
        quantity.fill(value)
        quantity.press("Enter")
        expect(quantity).to_have_attribute(
            "data-error", "editor.invalid." + error)
        quantity.press("Escape")


def test_fluid_transfer_parameters(page, place, server):
    for i, (kind, hint) in enumerate([
        ("DoubleActingCylinder", "ピストン速度"),
        ("CylinderCushion", "絞りの開度"),
        ("HydraulicMotor", "トルク"),
        ("HydraulicDiscBrake", "押し付け力"),
        ("TLMechanicalValve", "弁の開度"),
        ("TLHydraulicMotor", "トルク"),
        ("TLChamber", "熱端子"),
        ("TPChamber", "熱端子"),
        ("TPTurbine", "蒸気から回転軸"),
    ]):
        place(kind, 100 + i % 4 * 160, 140 + i // 4 * 240)
        expect(page.locator("#inspector")).to_contain_text(hint)
        expect(page.locator("#inspector")).to_contain_text("1次遅れの時定数")
        for key, value in (("timeConstant", "0.01"), ("delaySteps", "2")):
            field = page.locator(f"[data-param={key}]")
            expect(field).to_have_value("0")
            field.fill(value)
            field.press("Enter")
            page.check(f"[data-read={key}]")
    switch_language(page, "en")
    expect(page.locator("#inspector")).to_contain_text(
        "First-order time constant")
    expect(page.locator("#inspector")).to_contain_text("Delay (steps)")
    page.keyboard.press("Control+s")
    page.fill("#dirname", "fluid-transfer")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("Saved")
    data = json.loads((server[0] / "fluid-transfer/diagram.json").read_bytes())
    for block in data["blocks"]:
        assert block["parameters"]["timeConstant"] == .01
        assert block["parameters"]["delaySteps"] == 2
        assert block["controller"] == {"read": ["timeConstant", "delaySteps"]}


def test_hydrodynamic_rotor_liquid_and_shaft_connections(page, place):
    pump = place("HydrodynamicRotor", 320, 180)
    expect(page.locator("#block-name")).to_have_value("Impeller1")
    for pin, location in [("A", "0 -60"), ("B", "0 60"), ("p", "-60 0"), ("n", "60 0")]:
        expect(pump.locator(
            f"[data-pin={pin}]")).to_have_attribute("transform", f"translate({location})")
    turbine = place("HydrodynamicRotor", 320, 400)
    momentum = page.locator("[data-param=deltaL]")
    momentum.fill("-2")
    momentum.press("Enter")
    expect(momentum).to_have_value("-2")
    page.check("[data-write=deltaL]")
    shaft = place("Inertia", 110, 180)
    case = place("RotationalReference", 560, 180)
    pump.locator("[data-pin=B]").drag_to(turbine.locator("[data-pin=A]"))
    pump.locator("[data-pin=p]").drag_to(shaft.locator("[data-pin=n]"))
    pump.locator("[data-pin=n]").drag_to(case.locator("[data-pin=p]"))
    expect(page.locator(
        "#drawing .wire[data-domain=isothermalLiquid]")).to_have_count(1)
    expect(page.locator(
        "#drawing .wire[data-domain=rotational]")).to_have_count(2)


def test_liquid_motion_ports_and_valve_control(page, place, server):
    pump = place("ConstantDisplacementPump", 150, 420)
    expect(pump.locator("[data-pin=p]")
           ).to_have_attribute("data-domain", "rotational")
    expect(page.locator("[data-initial=w] + span")).to_have_text("deg/s")
    displacement = page.locator("[data-param=Dconst]")
    displacement.fill("-0.00001")
    displacement.press("Enter")
    page.check("[data-write=Dconst]")
    cylinder = place("DoubleActingCylinder", 390, 140)
    expect(cylinder.locator("[data-pin=p]")
           ).to_have_attribute("data-domain", "translational")
    expect(page.locator("[data-initial=pA] + span")).to_have_text("Pa")
    position = page.locator("[data-initial=s]")
    position.fill("0.2")
    position.press("Enter")
    expect(position).to_have_attribute(
        "data-error", "editor.invalid.liquidStroke")
    position.fill("0.05")
    position.press("Enter")

    valve = place("V4_3OCTandem", 390, 360)
    control = page.locator("input[data-param=control]")
    control.fill("-1.1")
    control.press("Enter")
    expect(control).to_have_attribute(
        "data-error", "editor.invalid.signedFraction")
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
        valve.locator(
            f"[data-pin={key}]").drag_to(cylinder.locator(f"[data-pin={key}]"))
    expect(page.locator(
        "#drawing .wire[data-domain=isothermalLiquid]")).to_have_count(3)
    page.keyboard.press("Control+s")
    page.fill("#dirname", "liquid-controls")
    page.click("#submit")
    expect(page.locator("#status")).to_contain_text("保存済み")
    pump, cylinder, valve = json.loads(
        (server[0] / "liquid-controls/diagram.json").read_bytes())["blocks"]
    assert pump["parameters"]["Dconst"] == -1e-5
    assert pump["controller"]["write"] == ["Dconst"]
    assert cylinder["initial"]["s"] == .05
    assert valve["parameters"]["control"] == -.4
    assert valve["controller"] == {
        "write": ["control", "timeConstant"], "read": ["pP", "qA", "spool"]}
