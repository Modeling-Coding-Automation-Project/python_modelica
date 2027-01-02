"""Display the initial scene independently of the playback transfer."""

from collections import Counter

import numpy as np

from src.python_modelica.projects import ProjectStore
from tests.browser.helpers import expect
from tests.support.circuits import circuit


def recording(root, path, samples):
    """Move one body along X at 1 m/s without running a long simulation."""
    diagram = circuit("Body1")
    diagram["settings"].update(
        time_step=2 / (samples - 1), end_time=2, gravity=0)
    ProjectStore(root).create("", path, diagram)
    time = np.linspace(0, 2, samples)
    zeros = np.zeros_like(time)
    np.savez(root / path / "result.npz", time=time, Body1_x=time, Body1_y=zeros, Body1_z=zeros,
             Body1_qw=np.ones_like(time), Body1_qx=zeros, Body1_qy=zeros, Body1_qz=zeros)


def test_space_toggles_playback_after_pointer_commands(page, server):
    recording(server[0], "space-playback", 101)
    page.goto(server[3] + "?path=space-playback")
    play = page.locator("#play")
    expect(play).to_be_enabled()
    speed = page.locator("#playback-speed")
    speed.focus()
    speed.dispatch_event("pointerdown")
    speed.select_option("0.1")
    page.keyboard.press("Space")
    expect(play).to_have_attribute("aria-label", "一時停止")
    page.keyboard.press("Space")
    expect(play).to_have_attribute("aria-label", "再生")
    page.click("#grid")
    page.keyboard.down("Space")
    page.keyboard.down("Space")  # auto-repeat must not pause
    page.keyboard.up("Space")
    expect(page.locator("#grid")).to_have_attribute("aria-pressed", "false")
    expect(page.locator("#time")).not_to_have_text("0.000 s")
    page.click(".part-name")
    page.keyboard.press("Space")
    expect(play).to_have_attribute("aria-label", "再生")
    paused = page.locator("#seek").input_value()
    assert 0 < float(paused) < 2
    page.keyboard.press("Space")
    page.wait_for_function(
        "t => Number(document.querySelector('#seek').value) > t", arg=float(paused))
    page.click("#stop")
    expect(page.locator("#time")).to_have_text("0.000 s")
    page.keyboard.press("Space")
    expect(play).to_have_attribute("aria-label", "一時停止")
    play.press("Space")
    expect(play).to_have_attribute("aria-label", "再生")

    # Keyboard navigation still activates the focused control.
    page.locator("#grid").press("Space")
    expect(page.locator("#grid")).to_have_attribute("aria-pressed", "true")
    page.locator("#body-list input").press("Space")
    expect(page.locator("#body-list input")).not_to_be_checked()
    expect(play).to_have_attribute("aria-label", "再生")


def test_b_stops_and_rewinds_without_interfering_with_camera_or_save(page, server):
    recording(server[0], "stop-playback", 101)
    page.goto(server[3] + "?path=stop-playback")
    play = page.locator("#play")
    expect(play).to_be_enabled()
    expect(page.locator("#stop")).to_have_attribute("aria-keyshortcuts", "B")
    page.locator("#seek").fill("1")
    page.keyboard.press("Space")
    expect(play).to_have_attribute("aria-label", "一時停止")
    page.keyboard.press("s")
    expect(play).to_have_attribute("aria-label", "一時停止")
    page.keyboard.press("b")
    expect(play).to_have_attribute("aria-label", "再生")
    expect(page.locator("#time")).to_have_text("0.000 s")
    expect(page.locator("#pose .position")).to_have_text(
        "0.0000, 0.0000, 0.0000 m")

    page.locator("#seek").fill("1")
    page.locator("#viewport").hover()
    page.mouse.down(button="right")
    page.keyboard.press("s")
    page.mouse.up(button="right")
    expect(page.locator("#time")).to_have_text("1.000 s")
    with page.expect_response("**/api/mechanism/camera") as saved:
        page.keyboard.press("Control+s")
    assert saved.value.ok
    expect(page.locator("#time")).to_have_text("1.000 s")
    page.keyboard.press("b")
    expect(page.locator("#time")).to_have_text("0.000 s")


def test_preview_while_loading_and_retry_only_failed_playback_chunk(page, server):
    recording(server[0], "playback-retry", 20_001)
    page.add_init_script("""
        const send = window.fetch;
        window.offsets = [];
        window.fetch = async (url, options) => {
            const request = new URL(url, location.href);
            if (request.pathname === '/api/mechanism/playback') {
                const offset = Number(request.searchParams.get('offset'));
                window.offsets.push(offset);
                if (offset === 0 && !window.resumePlayback) {
                    await new Promise(resolve => window.resumePlayback = resolve);
                } else if (offset > 0) {
                    window.failedOffset ??= offset;
                    if (window.failedOffset === offset) {
                        const attempt = offsets.filter(i => i === offset).length;
                        if (attempt === 1) throw new TypeError('connection dropped');
                        if (attempt === 2) {
                            // Even a 200 response can be incomplete. Force a retry on the next poll.
                            const response = await send(url, options);
                            return new Response((await response.arrayBuffer()).slice(0, 32),
                                                {headers: response.headers});
                        }
                    }
                }
            }
            return send(url, options);
        };
    """)
    page.goto(server[3] + "?path=playback-retry")
    page.wait_for_function("typeof window.resumePlayback === 'function'")
    body = page.locator('#body-list input[value="Body1"]')
    expect(body).to_be_checked()
    expect(page.locator("#empty-model")).to_be_hidden()
    expect(page.locator("#play")).to_be_disabled()
    viewport = page.locator("#viewport")
    visible = viewport.screenshot()
    body.uncheck()
    assert viewport.screenshot() != visible
    body.check()

    page.evaluate("resumePlayback()")
    expect(page.locator("#play")).to_be_enabled()
    expect(page.locator("#warning")).to_be_hidden()
    page.locator("#seek").fill("2")
    expect(page.locator("#time")).to_have_text("2.000 s")
    expect(page.locator("#pose .position")).to_have_text(
        "2.0000, 0.0000, 0.0000 m")
    attempts = Counter(page.evaluate("offsets"))
    assert attempts.pop(page.evaluate("failedOffset")) == 3
    assert attempts[0] == 1 and all(count == 1 for count in attempts.values())


def test_footer_shows_only_requested_vectors_while_loading(page, server):
    recording(server[0], "vector-status", 101)
    page.add_init_script("""
        const send = window.fetch;
        const wait = new Promise(resolve => window.resumeVectors = resolve);
        window.vectorRequests = 0;
        window.fetch = async (url, options) => {
            if (new URL(url, location.href).pathname === '/api/mechanism/vectors') {
                window.vectorRequests++;
                await wait;
            }
            return send(url, options);
        };
    """)
    page.goto(server[3] + "?path=vector-status")
    status = page.locator("footer #status span")
    expect(status).to_have_text("シミュレーション結果")
    page.click("#force-vectors")
    expect(status).to_be_visible()
    expect(status).to_have_text("力ベクトルを読み込み中…")
    page.click("#torque-vectors")
    expect(status).to_have_text("力・トルクベクトルを読み込み中…")
    page.click("#force-vectors")
    expect(status).to_have_text("トルクベクトルを読み込み中…")
    page.click("#torque-vectors")
    expect(status).to_have_text("シミュレーション結果")
    page.click("#torque-vectors")
    expect(status).to_have_text("トルクベクトルを読み込み中…")
    page.evaluate("resumeVectors()")
    expect(status).to_have_text("シミュレーション結果")
    page.click("#force-vectors")
    expect(status).to_have_text("シミュレーション結果")
    assert page.evaluate("vectorRequests") == 1


def test_vector_toggle_recovers_partial_response_and_keeps_playback_position(page, server, monkeypatch):
    from src.python_modelica import mechanism

    monkeypatch.setattr(mechanism, "_CHUNK_BYTES", 512)
    data = circuit("Body1", "ContactForce1", "Fixed1", wires=[
        ("Body1.frame_a", "ContactForce1.frame_a"), ("Fixed1.frame_b",
                                                     "ContactForce1.frame_b"),
    ])
    data["blocks"][0]["parameters"]["shape"] = 2
    ProjectStore(server[0]).create("", "vector-retry", data)
    time = np.linspace(0., 2., 101)
    zeros = np.zeros_like(time)
    touching = time >= 1.96
    # A longer initial contact makes the transfer span multiple chunks.
    touching |= time < 1.
    np.savez(server[0] / "vector-retry/result.npz", time=time, Body1_x=zeros, Body1_y=zeros,
             Body1_z=np.where(touching, -.01, .1), Body1_qw=np.ones_like(time),
             Body1_qx=zeros, Body1_qy=zeros, Body1_qz=zeros, ContactForce1_fx=zeros,
             ContactForce1_fy=zeros, ContactForce1_fz=100. * touching)
    page.add_init_script("""
        const send = window.fetch;
        window.offsets = [];
        window.fetch = async (url, options) => {
            const request = new URL(url, location.href);
            if (request.pathname !== '/api/mechanism/vectors') return send(url, options);
            const offset = Number(request.searchParams.get('offset'));
            window.offsets.push(offset);
            const attempt = offsets.filter(i => i === offset).length;
            if (offset === 512 && attempt === 1) throw new TypeError('connection dropped');
            const response = await send(url, options);
            if (offset === 512 && attempt === 2) {
                return new Response((await response.arrayBuffer()).slice(0, 32), {headers: response.headers});
            }
            return response;
        };
    """)
    page.goto(server[3] + "?path=vector-retry")
    expect(page.locator("#play")).to_be_enabled()
    page.locator("#seek").fill("1.916")
    markers = page.locator("#joint-markers")
    blank = markers.evaluate("c => c.toDataURL()")
    page.click("#force-vectors")
    expect(page.locator("#status span")).to_have_text("シミュレーション結果")
    expect(page.locator("#force-vectors")
           ).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#toast")).to_be_hidden()
    expect(page.locator("#time")).to_have_text("1.916 s")
    assert markers.evaluate("c => c.toDataURL()") == blank
    page.locator("#seek").fill("2")
    assert markers.evaluate("c => c.toDataURL()") != blank
    attempts = Counter(page.evaluate("offsets"))
    assert attempts.pop(512) == 3
    assert len(attempts) >= 2 and all(
        count == 1 for count in attempts.values())


def test_new_result_replaces_partial_tracks(page, server):
    recording(server[0], "playback-update", 10_001)
    page.add_init_script("""
        const send = window.fetch;
        window.fetch = async (url, options) => {
            const request = new URL(url, location.href);
            if (request.pathname === '/api/mechanism/playback' &&
                Number(request.searchParams.get('offset')) > 0 && !window.resumePlayback) {
                await new Promise(resolve => window.resumePlayback = resolve);
            }
            return send(url, options);
        };
    """)
    page.goto(server[3] + "?path=playback-update")
    page.wait_for_function("typeof window.resumePlayback === 'function'")
    result = server[0] / "playback-update" / "result.npz"
    with np.load(result) as data:
        tracks = dict(data)
    tracks["Body1_x"] += 3
    np.savez(result, **tracks)
    page.evaluate("resumePlayback()")
    expect(page.locator("#play")).to_be_enabled()
    expect(page.locator("#pose .position")).to_have_text(
        "3.0000, 0.0000, 0.0000 m")
    page.locator("#seek").fill("2")
    expect(page.locator("#pose .position")).to_have_text(
        "5.0000, 0.0000, 0.0000 m")
    expect(page.locator("#warning")).to_be_hidden()


def test_switching_projects_discards_late_playback(page, server):
    recording(server[0], "playback-old", 11)
    ProjectStore(server[0]).create("", "playback-new", circuit("Body2"))
    # Hold a complete response so aborting the request cannot prevent delivery.
    page.add_init_script("""
        const send = window.fetch;
        window.fetch = async (url, options) => {
            const response = await send(url, options);
            if (new URL(url, location.href).pathname !== '/api/mechanism/playback') return response;
            const bytes = await response.arrayBuffer();
            await new Promise(resolve => window.resumePlayback = resolve);
            return new Response(bytes, {headers: response.headers, status: response.status});
        };
    """)
    page.goto(server[3] + "?path=playback-old")
    page.wait_for_function("typeof window.resumePlayback === 'function'")
    expect(page.locator("#pose strong")).to_have_text("Body1")
    page.select_option("#project", "playback-new")
    expect(page.locator("#pose strong")).to_have_text("Body2")
    page.evaluate("""() => new Promise(resolve => {
        resumePlayback();
        requestAnimationFrame(() => requestAnimationFrame(resolve));
    })""")
    expect(page.locator("#pose strong")).to_have_text("Body2")
    expect(page.locator("#play")).to_be_disabled()
    expect(page.locator("#warning")).to_be_hidden()
