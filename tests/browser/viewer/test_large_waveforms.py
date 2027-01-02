"""Large waveform chunks, recovery and zooming."""

from urllib.parse import parse_qs, urlsplit

import numpy as np
import pytest

from tests.browser.helpers import expect
from tests.browser.viewer.helpers import PLOTS, signal
from tests.support.circuits import circuit

CHUNK = 65_536


@pytest.fixture(scope="module")
def large_waveform(server):
    store = server[1]
    store.create("", "long-waveform", circuit("R3"))
    time = np.arange(2 * CHUNK + 3, dtype=float)
    voltage = np.zeros_like(time)
    voltage[[CHUNK - 1, CHUNK, 2 * CHUNK, -1]] = [72, -45, 11, -8]
    np.savez_compressed(store.root / "long-waveform/result.npz",
                        time=time, R3_v=voltage, R3_i=voltage / 100)
    return time, voltage


def test_chunked_waveform_retries_only_truncated_part_and_exports_every_sample(page, large_waveform):
    time, voltage = large_waveform
    requests = {"time": [], "R3_v": []}

    def truncate_middle_once(route):
        query = parse_qs(urlsplit(route.request.url).query)
        key = query["key"][0]
        offset, count = int(query["offset"][0]), int(query["count"][0])
        requests[key].append((offset, count))
        if key == "R3_v" and offset == CHUNK and len(requests[key]) == 2:
            short = voltage[offset:offset + count - 1].astype("<f8").tobytes()
            return route.fulfill(content_type="application/octet-stream", body=short)
        route.continue_()

    page.route("**/api/results/series?*", truncate_middle_once)
    with page.expect_response("**/api/results/data?*") as response:
        page.select_option("#project", "long-waveform")
    assert response.value.json()["chunkSamples"] == CHUNK
    signal(page, "R3_v").check()
    plot = page.locator(PLOTS)
    expect(plot).to_be_visible(timeout=15000)
    parts = [(0, CHUNK), (CHUNK, CHUNK), (2 * CHUNK, 3)]
    assert requests == {"time": parts, "R3_v": parts[:2] + parts[1:]}
    assert plot.evaluate("""(plot, n) => {
        const {x, y} = plot.data[0]
        return [x.length, y.length, x.at(-1), y[n-1], y[n], ...y.slice(-3)]
    }""", CHUNK) == [len(time), len(time), time[-1], 72, -45, 11, 0, -8]

    page.click("#file-menu-button")
    with page.expect_download() as download:
        page.click("#csv")
    exported = np.loadtxt(download.value.path(),
                          delimiter=",", skiprows=1, unpack=True)
    np.testing.assert_array_equal(exported, [time, voltage])


def test_clear_aborts_active_chunk_and_leaves_graph_empty(page, large_waveform):
    page.select_option("#project", "long-waveform")
    paused = []

    def middle(request):
        query = parse_qs(urlsplit(request.url).query)
        return query.get("key") == ["R3_v"] and query.get("offset") == [str(CHUNK)]

    def pause_middle(route):
        if middle(route.request):
            paused.append(route)
        else:
            route.continue_()

    page.route("**/api/results/series?*", pause_middle)
    with page.expect_request(middle):
        signal(page, "R3_v").check()
    expect(page.locator("#plot-loading")).to_be_visible()
    with page.expect_event("requestfailed", predicate=middle):
        page.click("#clear")
        paused.pop().continue_()
    expect(page.locator("#plot-loading")).to_be_hidden()
    expect(page.locator("#list input:checked")).to_have_count(0)
    expect(page.locator("#no-plot")).to_be_visible()
    expect(page.locator(PLOTS)).to_have_count(0)
    expect(page.locator("#connection")).not_to_contain_text("読み込みエラー")


def test_refresh_resumes_from_failed_chunk(page, large_waveform):
    page.select_option("#project", "long-waveform")
    offsets = []

    def fail_middle_twice(route):
        query = parse_qs(urlsplit(route.request.url).query)
        if query["key"] == ["R3_v"]:
            offset = int(query["offset"][0])
            offsets.append(offset)
            if offset == CHUNK and offsets.count(CHUNK) <= 2:
                return route.abort("failed")
        route.continue_()

    page.route("**/api/results/series?*", fail_middle_twice)
    signal(page, "R3_v").check()
    expect(page.locator("#connection")).to_contain_text("読み込みエラー")
    expect(page.locator(PLOTS)).to_have_count(0)
    page.click("#refresh")
    plot = page.locator(PLOTS)
    expect(plot).to_be_visible()
    assert offsets == [0, CHUNK, CHUNK, CHUNK, 2 * CHUNK]
    assert plot.evaluate("el => el.data[0].y.at(-1)") == -8


def test_reduced_write_trace_preserves_both_edges_of_a_short_pulse(page, server):
    store = server[1]
    diagram = circuit("SW1")
    diagram["blocks"][0]["controller"] = {"write": ["control"]}
    store.create("", "short-pulse", diagram)
    time = np.arange(4 * CHUNK + 1, dtype=float)
    control = np.zeros_like(time)
    control[101] = 1
    np.savez_compressed(store.root / "short-pulse/result.npz",
                        time=time, SW1_control=control, SW1_v=1 - control, SW1_i=control)
    page.goto(server[0] + "?path=short-pulse")
    signal(page, "SW1_control").check()
    plot = page.locator(PLOTS)
    expect(plot).to_be_visible()
    assert plot.evaluate("""el => {
        const {x, y} = el.data[0];
        const rising = y.indexOf(1);
        return [x[rising], x[rising + 1], y[rising + 1]];
    }""") == [101, 102, 0]


def test_large_plot_keeps_spikes_and_restores_samples_when_zoomed(page, server):
    store = server[1]
    store.create("", "zoom-detail", circuit("R4"))
    time = np.arange(4 * CHUNK + 1, dtype=float)
    voltage = np.zeros_like(time)
    voltage[101:103] = [9, -8]
    np.savez_compressed(store.root / "zoom-detail/result.npz",
                        time=time, R4_v=voltage, R4_i=voltage / 100)
    page.goto(server[0] + "?path=zoom-detail")
    signal(page, "R4_v").check()
    plot = page.locator(PLOTS)
    expect(plot).to_be_visible()
    overview = plot.evaluate("""el => {
        const {x, y} = el.data[0];
        return [x.length, x[0], x.at(-1), y[x.indexOf(101)], y[x.indexOf(102)], x.includes(103)]
    }""")
    assert overview[0] < len(time)
    assert overview[1:] == [0, time[-1], 9, -8, False]
    plot.evaluate(
        "el => Plotly.relayout(el, {'xaxis.range': [95, 110]}).then(() => null)")
    page.wait_for_function(
        "() => document.querySelector('#graphs .plot').data[0].x.includes(103)")
    assert plot.evaluate("el => el._fullLayout.xaxis.range") == [95, 110]
    page.click("#fit")
    page.wait_for_function(
        "() => !document.querySelector('#graphs .plot').data[0].x.includes(103)")
    assert plot.evaluate("el => el._fullLayout.xaxis.range") == [0, time[-1]]
