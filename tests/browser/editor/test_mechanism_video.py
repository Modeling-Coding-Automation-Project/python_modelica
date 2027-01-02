"""Render MP4 and AVI clips from a mechanism's recorded motion."""

from io import BytesIO

import imageio_ffmpeg
import numpy as np
from PIL import Image
import pytest

from src.python_modelica.projects import ProjectStore
from tests.browser.helpers import expect
from tests.support.circuits import circuit


def motion(page, server, path, *, run=True):
    store = ProjectStore(server[0])
    data = circuit("Body1", "Body2")
    data["settings"].update(time_step=.05, end_time=1, gravity=0)
    data["camera"] = dict(target=[.5, 0, .5], distance=6, yaw=0, pitch=0)
    data["blocks"][0]["initial"] = dict(y=.15, z=-.55, vz=-.5)
    data["blocks"][0]["parameters"].update(red=240, green=40, blue=40)
    data["blocks"][1]["initial"] = dict(x=1, y=-1.5, z=-1, vz=2.5, qw=1, qy=-1)
    project = store.create("", path, data)
    if run:
        store.run(path, project["revision"])
    page.goto(server[3] + "?path=" + path)
    expect(page.locator("#save-camera")).to_be_enabled()
    return store, project["revision"]


def video_dialog(page):
    expect(page.locator("#play")).to_be_enabled()
    page.click("#file-menu-button")
    page.click("#export-video")
    expect(page.locator("#video-dialog")).to_be_visible()


def decode(path):
    frames = imageio_ffmpeg.read_frames(str(path))
    info = next(frames)
    width, height = info["size"]
    return info, np.frombuffer(b"".join(frames), np.uint8).reshape(-1, height, width, 3)


def highlight_center(frame, compass_left):
    # Body2 stays between the midpoint and the compass. MJPEG can turn
    # individual pixels around the blue Z label cyan.
    red, green, blue = frame[:, frame.shape[1] //
                             2:compass_left].transpose(2, 0, 1)
    y, x = np.nonzero((red < 100) & (green > 150) & (blue > 190))
    assert len(y) > 100
    # Compression can change the number of cyan pixels on each edge.
    return (x.min() + x.max()) / 2, (y.min() + y.max()) / 2


def other_body_height(frame):
    # Body1 moves just left of centre, between the instruments and Body2.
    width = frame.shape[1]
    red, green, blue = frame[:, width * 35 //
                             100:width // 2].transpose(2, 0, 1)
    y, _ = np.nonzero((red > 140) & (green < 90) & (blue < 90))
    assert len(y) > 100
    return y.mean()


@pytest.mark.parametrize(("container", "codec"), [("mp4", "h264"), ("avi", "mjpeg")])
def test_video_matches_live_selection_and_restores_follow_camera(page, server, container, codec):
    page.add_init_script("window.showDirectoryPicker = undefined")
    motion(page, server, "video-motion-" + container)
    seek = page.locator("#seek")
    expect(seek).to_be_enabled()
    seek.fill("0.75")
    page.select_option("#playback-speed", "0.5")
    page.click("#grid")
    page.click("#highlight")
    page.click("#follow-position")
    page.click('.part-name[title="Body2"]')
    page.click("#toggle-navball")
    expect(page.locator("#following strong")).to_have_text("Body2")
    expect(page.locator("#nav-part")).to_have_text("Body2")

    # Compare decoded frames to the actual view at each endpoint, including
    # the new follow target staying in the same place while the other body moves.
    stage = page.locator("#stage")
    stills = []
    for time in ("0.125", "0.375"):
        seek.fill(time)
        stills.append(np.asarray(Image.open(
            BytesIO(stage.screenshot())).convert("RGB")))
    seek.fill("0.75")
    before = stage.screenshot()
    video_dialog(page)
    expect(page.locator("#video-directory")).to_be_hidden()
    expect(page.locator("#video-speed")).to_have_value("0.5")
    expect(page.locator("#video-format")).to_have_value("mp4")
    expect(page.locator("#video-format-hint")).to_contain_text("NVIDIA NVENC")
    page.fill("#video-start", "0.125")
    page.fill("#video-end", "0.375")
    page.fill("#video-speed", "2")
    page.fill("#video-name", "運動の記録.mp4")
    if container == "avi":
        page.select_option("#video-format", "avi")
        expect(page.locator("#video-name")).to_have_value("運動の記録")
        expect(page.locator("#video-suffix")).to_have_text(".avi")
        expect(page.locator("#video-format-hint")).to_contain_text("再圧縮せず")
    with page.expect_download(timeout=15000) as download:
        page.click("#video-submit")
    assert download.value.suggested_filename == "運動の記録." + container
    expect(page.locator("#video-dialog")).to_be_hidden()
    expect(seek).to_have_value("0.75")
    expect(page.locator("#playback-speed")).to_have_value("0.5")
    assert stage.screenshot(style="#toast { visibility: hidden }") == before

    info, frames = decode(download.value.path())
    assert info["codec"] == codec and info["fps"] == 30
    assert len(frames) == 4  # ceil(0.25 seconds at 30 fps / 2)
    assert info["size"] == pytest.approx(stills[0].shape[1::-1], abs=1)
    bounds = stage.bounding_box()
    compass_left = round(page.locator(
        "#compass").bounding_box()["x"] - bounds["x"])
    first = highlight_center(stills[0], compass_left)
    assert highlight_center(
        stills[-1], compass_left) == pytest.approx(first, abs=1)
    assert other_body_height(stills[-1]) > other_body_height(stills[0]) + 20
    for actual, expected in zip((frames[0], frames[-1]), stills, strict=True):
        center = highlight_center(expected, compass_left)
        assert highlight_center(
            actual, compass_left) == pytest.approx(center, abs=4)
        assert other_body_height(actual) == pytest.approx(
            other_body_height(expected), abs=4)
        for selector in ("#nav-attitude", "#nav-direction"):
            dial = page.locator(selector).bounding_box()
            x = round(dial["x"] - bounds["x"])
            y = round(dial["y"] - bounds["y"])
            crop = np.s_[y:y + round(dial["height"]),
                         x:x + round(dial["width"])]
            assert np.abs(expected[crop].astype(
                float) - actual[crop]).mean() < 25


def test_video_requires_results_and_valid_inputs_then_writes_chosen_directory(page, server):
    page.add_init_script("""window.showDirectoryPicker = async () => ({
        name: '動画',
        async getFileHandle(name, options) {
            if (!options?.create && name !== 'existing.mp4') throw new DOMException('No file', 'NotFoundError');
            return { async createWritable() {
                const chunks = [];
                return new WritableStream({
                    write: chunk => chunks.push(chunk),
                    async close() {
                        const file = new Blob(chunks);
                        window.written = [name, await file.slice(4, 8).text()];
                    }
                });
            }};
        }
    })""")
    store, revision = motion(page, server, "video-output", run=False)
    page.click("#file-menu-button")
    expect(page.locator("#export-video")).to_be_disabled()
    store.run("video-output", revision)
    page.reload()
    video_dialog(page)
    expect(page.locator("#video-start")).to_have_value("0")
    expect(page.locator("#video-end")).to_have_value("1")
    requests = []
    page.on("request", lambda r: requests.append(r)
            if r.url.endswith("/api/mechanism/videos") else None)
    for field, invalid, valid, error in [
        ("start", "-1", "0", "終了時刻"),
        ("end", "2", "1", "終了時刻"),
        ("speed", "0.0001", "1", "1 時間"),
        ("end", "0", "0.01", "終了時刻"),
        ("speed", "0", "1", "再生速度"),
        ("name", "../demo", "existing", "ファイル名"),
    ]:
        page.fill("#video-" + field, invalid)
        page.click("#video-submit")
        expect(page.locator("#video-error")).to_contain_text(error)
        page.fill("#video-" + field, valid)
    page.click("#video-directory")
    expect(page.locator("#video-folder")).to_contain_text("動画")
    page.once("dialog", lambda dialog: dialog.dismiss())
    page.click("#video-submit")
    expect(page.locator("#video-submit")).to_be_enabled()
    assert not requests
    page.fill("#video-name", "短い動画.AVI")
    expect(page.locator("#video-format")).to_have_value("avi")
    expect(page.locator("#video-suffix")).to_be_hidden()
    page.fill("#video-name", "短い動画.mp4")
    expect(page.locator("#video-format")).to_have_value("mp4")
    page.click("#video-submit")
    expect(page.locator("#video-dialog")).to_be_hidden(timeout=15000)
    assert page.evaluate("window.written") == ["短い動画.mp4", "ftyp"]


def test_cancel_while_waiting_for_video_id_releases_the_new_job(page, server):
    motion(page, server, "video-start-cancel")
    video_dialog(page)
    pending = []
    page.route("**/api/mechanism/videos", pending.append)
    with page.expect_request("**/api/mechanism/videos"):
        page.click("#video-submit")
    expect(page.locator("#video-progress")).to_be_visible()
    # The encoder exists, but the browser hasn't received its ID yet.
    route, = pending
    started = route.fetch()
    assert started.ok
    job = "/api/mechanism/videos/" + started.json()["id"]
    page.click("#video-cancel")
    with page.expect_response(lambda r: r.request.method == "DELETE" and r.url.endswith(job)) as removed:
        route.fulfill(response=started)
    assert removed.value.status == 204
    expect(page.locator("#video-dialog")).to_be_hidden()
    expect(page.locator("#play")).to_be_enabled()


def test_cancel_and_failed_video_upload_release_job_and_restore_time(page, server):
    motion(page, server, "video-cancel")
    seek = page.locator("#seek")
    expect(seek).to_be_enabled()
    seek.fill("0.75")
    pending = []

    def gpu(route):
        # Keep a real job to cancel, but report GPU selection even on a CPU-only host.
        started = route.fetch()
        route.fulfill(response=started, json={
                      **started.json(), "encoder": "h264_nvenc"})

    def upload(route):
        if route.request.method != "PUT":
            route.continue_()
        elif not pending:
            pending.append(route)
        else:
            route.fulfill(status=500, json={"error": "Recording failed"})

    page.route("**/api/mechanism/videos", gpu, times=1)
    page.route("**/api/mechanism/videos/**", upload)
    video_dialog(page)
    with page.expect_request(lambda r: r.method == "PUT" and "/videos/" in r.url):
        page.click("#video-submit")
    expect(page.locator("#video-progress")).to_be_visible()
    expect(page.locator("#video-encoder")).to_contain_text("NVIDIA NVENC")
    with page.expect_response(lambda r: r.request.method == "DELETE" and "/videos/" in r.url) as removed:
        page.click("#video-cancel")
    assert removed.value.ok
    expect(page.locator("#video-dialog")).to_be_hidden()
    expect(seek).to_have_value("0.75")

    video_dialog(page)
    with page.expect_response(lambda r: r.request.method == "DELETE" and "/videos/" in r.url) as removed:
        page.click("#video-submit")
    assert removed.value.ok
    expect(page.locator("#video-error")).to_be_visible()
    expect(page.locator("#video-submit")).to_be_enabled()
    page.click("#video-cancel")
    expect(seek).to_have_value("0.75")
    expect(page.locator("#play")).to_be_enabled()
