"""Inspect complex voltages and currents without loading instantaneous series."""

import csv
from math import pi, sqrt

import numpy as np
import pytest

from tests.browser.helpers import expect
from tests.browser.viewer.helpers import PLOTS, PROJECT, filter_quantity, signal
from tests.support.circuits import circuit


@pytest.fixture(scope="module")
def phasor_project(server):
    url, store = server
    diagram = circuit("Vac3ph1", "YLoad1", wires=[("Vac3ph1.abc", "YLoad1.abc")])
    diagram["blocks"][0]["parameters"].update(V=400, f=50, phase=pi / 8, steadyState=1)
    diagram["blocks"][1]["parameters"].update(mode=0, R=10, L=0, C=0)
    diagram["settings"].update(time_step=0.001, end_time=0.007)
    project = store.create("", "phasors", diagram)
    store.run(project["path"], project["revision"])
    return url + "?path=phasors"


def test_polar_table_filters_and_csv(page, phasor_project):
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    expect(page.locator("#result-mode")).to_be_hidden()
    page.goto(phasor_project)
    expect(page.locator("#show-phasors")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#phasor-frequency")).to_have_text("50 Hz")
    table = page.locator("#phasor-table")
    expect(table.locator("thead th")).to_have_text(["ブロック", "変数", "振幅（波高値）∠ 位相", "実効値"])
    expect(table.locator(".phasor-block strong")).to_have_text(["Vac3ph1", "YLoad1"])
    expect(table.locator('[data-signal=Vac3ph1_vb] td')).to_have_text(["326.5986 V ∠ -97.5°", "230.9401 V"])
    expect(table.locator('[data-signal=YLoad1_ia] td')).to_have_text(["32.65986 A ∠ 22.5°", "23.09401 A"])
    expect(table.locator('[data-signal=YLoad1_vCa] .polar')).to_have_text("0 V ∠ —")

    page.fill("#filter", "YLoad1")
    filter_quantity(page, "v")
    expect(table.locator(".phasor-block strong")).to_have_text("YLoad1")
    expect(table.locator('[data-signal=YLoad1_ia]')).to_have_count(0)
    page.click("#export")
    expect(page.locator("#html")).to_be_hidden()
    with page.expect_download() as download:
        page.click("#csv")
    assert download.value.suggested_filename == "phasors.csv"
    with download.value.path().open() as source:
        rows = {row["signal"]: row for row in csv.DictReader(source)}
    assert set(rows) == set(table.locator("tbody tr").evaluate_all("rows => rows.map(r => r.dataset.signal)"))
    assert rows["YLoad1_vCa"]["phase_deg"] == ""
    row = rows["YLoad1_va"]
    assert row["unit"] == "V"
    assert [float(row[k]) for k in ("amplitude", "phase_deg", "rms", "frequency_hz")] == pytest.approx(
        [400 * sqrt(2 / 3), 22.5, 400 / sqrt(3), 50])
    page.fill("#filter", "no-matching-signal")
    expect(page.locator("#phasors p")).to_be_visible()
    expect(page.locator("#export")).to_be_disabled()
    assert not any("/api/results/series?" in url for url in requests)


def test_switch_to_instantaneous_plot_and_back(page, phasor_project):
    page.goto(phasor_project)
    signal(page, "YLoad1_va").check()
    page.click("#lang-toggle")
    page.click('[data-lang="en"]')
    expect(page.locator("#phasor-table thead th")).to_have_text(
        ["Block", "Variable", "Amplitude (peak) ∠ Phase", "RMS"])
    expect(page.locator("#phasor-table tbody tr")).to_have_attribute("data-signal", "YLoad1_va")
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
    expect(page.locator("#phasor-table tbody tr")).to_have_attribute("data-signal", "YLoad1_va")
    page.click("#clear")
    expect(page.locator("#phasor-table .phasor-block")).to_have_count(2)
    page.select_option("#project", PROJECT)
    expect(page.locator("#result-mode")).to_be_hidden()
    expect(page.locator("#phasors")).to_be_hidden()
    signal(page, "R1_v").check()
    expect(plot).to_be_visible()
