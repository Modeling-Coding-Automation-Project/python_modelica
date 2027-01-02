"""Inspect complex voltages and currents without loading instantaneous series."""

import csv
from math import pi, sqrt

import numpy as np
import pytest

from tests.browser.helpers import expect
from tests.browser.viewer.helpers import PLOTS, PROJECT, filter_quantity, signal
from tests.support.circuits import circuit


def test_transient_line_and_delta_branch_waveforms(page, server):
    url, store = server
    data = circuit("Vac3ph1", "TL3ph1", "DeltaLoad1", wires=[
        ("Vac3ph1.abc", "TL3ph1.abc"), ("TL3ph1.out", "DeltaLoad1.abc"),
    ])
    data["blocks"][1]["parameters"]["sections"] = 2
    data["settings"].update(time_step=.0001, end_time=.001)
    project = store.create("", "transient-lines", data)
    store.run(project["path"], project["revision"])
    page.goto(url + "?path=transient-lines")
    for key in ("TL3ph1_iLinea_0", "TL3ph1_vLinec_1", "DeltaLoad1_iab"):
        row = page.locator(f'.signal:has(input[value="{key}"])')
        expect(row).to_have_attribute("title", key + "  内部物理変数")
        row.locator("input").check()
    headings = page.locator(".plot-heading h3")
    expect(headings).to_have_text(
        ["区間 1 の a 相電流 [A]", "節点 1 の c 相電圧 [V]", "a–b 間の枝電流 [A]"])
    page.click("#lang-toggle")
    page.click('[data-lang="en"]')
    expect(headings).to_have_text(
        ["Section 1 phase a current [A]", "Node 1 phase c voltage [V]", "a–b branch current [A]"])


def run_phasor_project(server, name, voltage):
    url, store = server
    diagram = circuit("Vac3ph1", "YLoad1", wires=[
                      ("Vac3ph1.abc", "YLoad1.abc")])
    diagram["blocks"][0]["parameters"].update(
        V=voltage, f=50, phase=pi / 8, steadyState=1)
    diagram["blocks"][1]["parameters"].update(mode=0, R=10, L=0, C=0)
    diagram["settings"].update(time_step=0.001, end_time=0.007)
    project = store.create("", name, diagram)
    store.run(project["path"], project["revision"])
    return url + "?path=" + name


@pytest.fixture(scope="module")
def phasor_project(server):
    return run_phasor_project(server, "phasors", 400)


def test_saved_display_mode_survives_reopening_a_steady_state_result(page, server):
    page.goto(run_phasor_project(server, "phasor-display", 400))
    signal(page, "YLoad1_va").check()
    for mode in ("waveforms", "phasors"):
        page.click("#show-" + mode)
        with page.expect_response("**/api/results/waveforms") as saved:
            page.click("#save-project")
        assert saved.value.status == 204
        page.reload()
        expect(signal(page, "YLoad1_va")).to_be_checked()
        expect(page.locator("#show-" + mode)
               ).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#phasor-table tbody tr")
           ).to_have_attribute("data-signal", "YLoad1_va")


def test_polar_table_filters_and_csv(page, phasor_project):
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    expect(page.locator("#result-mode")).to_be_hidden()
    page.goto(phasor_project)
    expect(page.locator("#show-phasors")
           ).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#phasor-frequency")).to_have_text("50 Hz")
    table = page.locator("#phasor-table")
    expect(table.locator("thead th")).to_have_text(
        ["ブロック", "変数", "振幅（波高値）∠ 位相", "実効値"])
    expect(table.locator(".phasor-block strong")
           ).to_have_text(["Vac3ph1", "YLoad1"])
    expect(table.locator('[data-signal=Vac3ph1_vb] td')
           ).to_have_text(["326.5986 V ∠ -97.5°", "230.9401 V"])
    expect(table.locator('[data-signal=YLoad1_ia] td')
           ).to_have_text(["32.65986 A ∠ 22.5°", "23.09401 A"])
    expect(table.locator('[data-signal=YLoad1_vCa] .polar')
           ).to_have_text("0 V ∠ —")

    page.fill("#filter", "YLoad1")
    filter_quantity(page, "v")
    expect(table.locator(".phasor-block strong")).to_have_text("YLoad1")
    expect(table.locator('[data-signal=YLoad1_ia]')).to_have_count(0)
    page.click("#file-menu-button")
    expect(page.locator("#html")).to_be_hidden()
    with page.expect_download() as download:
        page.click("#csv")
    assert download.value.suggested_filename == "phasors.csv"
    with download.value.path().open() as source:
        rows = {row["signal"]: row for row in csv.DictReader(source)}
    assert set(rows) == set(table.locator("tbody tr").evaluate_all(
        "rows => rows.map(r => r.dataset.signal)"))
    assert rows["YLoad1_vCa"]["phase_deg"] == ""
    row = rows["YLoad1_va"]
    assert row["unit"] == "V"
    assert [float(row[k]) for k in ("amplitude", "phase_deg", "rms", "frequency_hz")] == pytest.approx(
        [400 * sqrt(2 / 3), 22.5, 400 / sqrt(3), 50])
    page.fill("#filter", "no-matching-signal")
    expect(page.locator("#phasors p")).to_be_visible()
    expect(page.locator("#csv")).to_be_disabled()
    assert not any("/api/results/series?" in url for url in requests)


def test_zero_voltage_has_no_phase(page, server):
    page.goto(run_phasor_project(server, "zero_voltage", 0))
    expect(page.locator(
        '#phasor-table [data-signal=YLoad1_va] .polar')).to_have_text("0 V ∠ —")
    page.click("#file-menu-button")
    with page.expect_download() as download:
        page.click("#csv")
    with download.value.path().open() as source:
        rows = {row["signal"]: row for row in csv.DictReader(source)}
    assert rows["YLoad1_va"]["phase_deg"] == ""


def test_three_phase_probe_exports_signed_power_without_phase(page, server):
    url, store = server
    diagram = circuit("Vac3ph1", "YLoad1", "TPS1", wires=[
        ("Vac3ph1.abc", "TPS1.n"), ("TPS1.p", "YLoad1.abc"),
    ])
    diagram["blocks"][0]["parameters"].update(V=400, f=50, steadyState=1)
    # Reversed probe and 8 + j6 Ω per phase. Only apparent power stays positive.
    diagram["blocks"][1]["parameters"].update(
        mode=0, R=8, L=6 / (2 * pi * 50), C=0)
    project = store.create("", "reverse-power", diagram)
    store.run(project["path"], project["revision"])
    page.goto(url + "?path=reverse-power")
    values = [
        ("activePower", "有効電力", -12800, "W"),
        ("reactivePower", "無効電力", -9600, "var"),
        ("apparentPower", "皮相電力", 16000, "VA"),
    ]
    for key, label, value, unit in values:
        row = page.locator(f'#phasor-table [data-signal="TPS1_{key}"]')
        expect(row.locator("td")).to_have_text([f"{value} {unit}", "—"])
        expect(row).to_contain_text(label)
    page.click("#file-menu-button")
    with page.expect_download() as download:
        page.click("#csv")
    with download.value.path().open() as source:
        rows = {row["signal"]: row for row in csv.DictReader(source)}
    assert rows["TPS1_va"]["constant"] == ""
    for key, _, value, unit in values:
        row = rows["TPS1_" + key]
        assert row["phase_deg"] == "" and row["unit"] == unit
        assert float(row["constant"]) == pytest.approx(value)
        signal(page, "TPS1_" + key).check()
    page.click("#show-waveforms")
    page.click("#overlay")
    expect(page.locator(".plot-heading h3")
           ).to_have_text([f"{label} [{unit}]" for _, label, _, unit in values])
    for plot, (_, _, value, _) in zip(page.locator(PLOTS).all(), values, strict=True):
        np.testing.assert_allclose(plot.evaluate(
            "p => Array.from(p.data[0].y)"), value)


def test_switch_to_instantaneous_plot_and_back(page, phasor_project):
    page.goto(phasor_project)
    signal(page, "YLoad1_va").check()
    page.click("#lang-toggle")
    page.click('[data-lang="en"]')
    expect(page.locator("#phasor-table thead th")).to_have_text(
        ["Block", "Variable", "Amplitude (peak) ∠ Phase", "RMS"])
    expect(page.locator("#phasor-table tbody tr")
           ).to_have_attribute("data-signal", "YLoad1_va")
    page.click("#show-waveforms")
    expect(page.locator("#phasors")).to_be_hidden()
    plot = page.locator(PLOTS)
    expect(plot).to_be_visible()
    t = np.arange(8) * 0.001
    np.testing.assert_allclose(plot.evaluate("p => Array.from(p.data[0].y)"),
                               400 * sqrt(2 / 3) * np.sin(2 * pi * 50 * t + pi / 8))
    page.click("#measure")
    page.click("#show-phasors")
    expect(page.locator("#readout")).to_be_hidden()
    expect(page.locator("#phasor-table tbody tr")
           ).to_have_attribute("data-signal", "YLoad1_va")
    page.click("#clear")
    expect(page.locator("#phasor-table .phasor-block")).to_have_count(2)
    page.select_option("#project", PROJECT)
    expect(page.locator("#result-mode")).to_be_hidden()
    expect(page.locator("#phasors")).to_be_hidden()
    signal(page, "R1_v").check()
    expect(plot).to_be_visible()
