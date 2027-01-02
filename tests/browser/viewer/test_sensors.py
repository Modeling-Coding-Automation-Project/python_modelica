"""Sensor-specific units and grouping across physical domains."""

import numpy as np

from src.python_modelica.blocks.electrical import COMPONENTS
from tests.browser.helpers import expect
from tests.browser.viewer.helpers import filter_quantity, signal
from tests.support.circuits import circuit


def test_three_phase_power_filters_and_units_in_transient_analysis(page, server):
    url, store = server
    diagram = circuit("Vac3ph1", "TPS1", "YLoad1", wires=[
        ("Vac3ph1.abc", "TPS1.p"), ("TPS1.n", "YLoad1.abc"),
    ])
    diagram["blocks"][0]["parameters"]["steadyState"] = 0
    diagram["settings"].update(time_step=.0001, end_time=.001)
    project = store.create("", "three-phase-probe", diagram)
    store.run(project["path"], project["revision"])
    page.goto(url + "?path=three-phase-probe")
    for key in ("activePower", "reactivePower", "apparentPower"):
        filter_quantity(page, key)
        expect(page.locator("#list .signal:visible input")
               ).to_have_value("TPS1_" + key)
        signal(page, "TPS1_" + key).check()
    page.click("#stack")
    headings = page.locator(".plot-heading h3")
    expect(headings).to_have_text(["有効電力 [W]", "無効電力 [var]", "皮相電力 [VA]"])
    page.click("#lang-toggle")
    page.click('[data-lang="en"]')
    expect(headings).to_have_text(
        ["Active power [W]", "Reactive power [var]", "Apparent power [VA]"])


def test_sensor_filters_distinguish_heat_enthalpy_and_transmitted_power(page, server):
    url, store = server
    diagram = circuit("TS1", "MBS1", "TLS1", "TPFS1")
    store.create("", "probes", diagram)
    columns = {f"{block['name']}_{key}": [0, 1] for block in diagram["blocks"]
               for key in COMPONENTS[block["type"]]["measurements"]}
    np.savez_compressed(store.root / "probes/result.npz",
                        time=[0, 1], **columns)
    page.goto(url + "?path=probes")
    for key, domain in [("MBS1", "multibody"), ("TLS1", "thermalLiquid"), ("TPFS1", "twoPhaseFluid")]:
        expect(page.locator(
            f"#list [data-block={key}]")).to_have_attribute("data-domain", domain)
    rows = page.locator("#list .signal:visible input")
    for kind, keys in [
        ("quality", ["TPFS1_x"]), ("enthalpyFlow", ["TLS1_H", "TPFS1_H"]),
        ("entropyFlow", ["TS1_entropyFlow"]), ("Q_flow", ["TS1_Q_flow"]),
        ("power", ["MBS1_power", "TLS1_power"]),
    ]:
        filter_quantity(page, kind)
        expect(rows).to_have_count(len(keys))
        assert rows.evaluate_all(
            "inputs => inputs.map(el => el.value)") == keys
    filter_quantity(page)
    for key in ["MBS1_power", "TS1_entropyFlow", "TS1_Q_flow", "TPFS1_dp", "TPFS1_m"]:
        signal(page, key).check()
    page.click("#overlay")
    expect(page.locator(".plot-heading h3")).to_have_text([
        "熱流量（p → n） [W]", "圧力・質量流量", "エントロピー流量 [W/K]", "仕事率 [W]",
    ])
