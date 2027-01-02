"""Signal retrieval, retries and cache invalidation."""

from struct import pack, unpack
from urllib.parse import parse_qs, urlsplit

import pytest

from tests.browser.helpers import expect
from tests.browser.viewer.helpers import PLOTS, PROJECT, signal


def test_fetches_only_selected_binary_series_and_reuses_time(page):
    requests = []

    def observe(request):
        url = urlsplit(request.url)
        if url.path == "/api/results/series":
            requests.append((parse_qs(url.query), request))

    page.on("request", observe)
    with page.expect_response("**/api/results/data?*") as response:
        page.reload()
    metadata = response.value.json()
    assert metadata["samples"] == 3 and "time" not in metadata
    assert all("values" not in item for item in metadata["signals"])
    expect(page.locator("#list input")).to_have_count(6)
    expect(page.locator("#list input:checked")).to_have_count(0)
    expect(page.locator("#no-plot")).to_be_visible()
    expect(page.locator("#csv")).to_be_disabled()
    expect(page.locator("#html")).to_be_disabled()
    page.select_option("#x-axis", "V1_v")
    page.select_option("#x-axis", "time")
    assert not requests

    signal(page, "R1_i").check()
    expect(page.locator(PLOTS)).to_have_count(1)
    assert sorted(query["key"][0] for query, _ in requests) == ["R1_i", "time"]
    for query, request in requests:
        assert query["path"] == [PROJECT]
        assert query["revision"] == [metadata["revision"]]
        values = unpack("<3d", request.response().body())
        expected = [0, 0.001, 0.002] if query["key"] == [
            "time"] else [0.12] * 3
        assert values == pytest.approx(expected)

    signal(page, "R1_v").check()
    expect(page.locator(PLOTS)).to_have_count(2)
    page.select_option("#x-axis", "V1_v")
    page.wait_for_function("""() =>
        document.querySelector('#graphs .js-plotly-plot')?.data?.[0]?.x?.[0] === 12""")
    # Refresh the same revision. Neither the axes nor the selected signals changed.
    with page.expect_response("**/api/results/data?*"):
        page.click("#refresh")
    expect(page.locator("#connection")).to_contain_text("読み込み済み")
    expect(page.locator("#list input:checked")).to_have_count(2)
    expect(page.locator("#x-axis")).to_have_value("V1_v")
    expect(page.locator(PLOTS)).to_have_count(2)
    assert sorted(query["key"][0] for query, _ in requests) == [
        "R1_i", "R1_v", "V1_v", "time"]


@pytest.mark.parametrize("failure", ["truncated", "network"])
def test_retries_incomplete_series_once(page, failure):
    attempts = 0

    def interrupt_first_voltage(route):
        nonlocal attempts
        if parse_qs(urlsplit(route.request.url).query)["key"] == ["R1_v"]:
            attempts += 1
            if attempts == 1:
                if failure == "network":
                    return route.abort("failed")
                # Two complete doubles look valid but metadata promises three samples.
                return route.fulfill(content_type="application/octet-stream", body=pack("<2d", 12, 12))
        route.continue_()

    page.route("**/api/results/series?*", interrupt_first_voltage)
    signal(page, "R1_v").check()
    page.wait_for_function("""() => {
        const y = document.querySelector('#graphs .js-plotly-plot')?.data?.[0]?.y
        return y?.length === 3 && y[2] === 12
    }""")
    assert attempts == 2
    expect(signal(page, "R1_v")).to_be_checked()
    expect(page.locator("#connection")).not_to_contain_text("読み込みエラー")


def test_retry_failure_keeps_current_plot_and_refresh_fetches_only_missing_signal(page):
    signal(page, "R1_v").check()
    expect(page.locator(PLOTS)).to_have_count(1)
    requested = []
    paused = []

    def interrupt_current(route):
        key, = parse_qs(urlsplit(route.request.url).query)["key"]
        requested.append(key)
        if len(requested) == 1:
            return paused.append(route)
        if len(requested) == 2:
            return route.abort("failed")
        route.continue_()

    page.route("**/api/results/series?*", interrupt_current)
    signal(page, "R1_i").check()
    expect(page.locator("#plot-loading")).to_be_visible()
    paused.pop().abort("failed")
    expect(page.locator("#connection")).to_contain_text("読み込みエラー")
    expect(page.locator("#plot-loading")).to_be_hidden()
    expect(page.locator("#list input:checked")).to_have_count(2)
    expect(page.locator(".legend")).to_have_text("R1.v")
    expect(page.locator("#csv")).to_be_disabled()
    expect(page.locator("#html")).to_be_disabled()
    page.click("#refresh")
    expect(page.locator(PLOTS)).to_have_count(2)
    expect(page.locator("#csv")).to_be_enabled()
    expect(page.locator("#html")).to_be_enabled()
    assert requested == ["R1_i"] * 3


def test_new_result_during_selection_replaces_cached_series(page, server):
    signal(page, "R1_v").check()
    expect(page.locator(PLOTS)).to_have_count(1)
    requests = []

    def update_before_first_request(route):
        query = parse_qs(urlsplit(route.request.url).query)
        if not requests:
            # Simulate publication between fetching the list and requesting another curve.
            (server[1].root / PROJECT / "result.npz").touch()
        requests.append((query["key"][0], query["revision"][0]))
        route.continue_()

    page.route("**/api/results/series?*", update_before_first_request)
    with page.expect_response(lambda response: response.status == 409):
        signal(page, "R1_i").check()
    expect(page.locator(PLOTS)).to_have_count(2)
    assert requests[0][0] == "R1_i"
    assert sorted(key for key, _ in requests[1:]) == ["R1_i", "R1_v", "time"]
    revision, = {rev for _, rev in requests[1:]}
    assert revision != requests[0][1]
