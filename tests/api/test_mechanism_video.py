"""Exercise the mechanism viewer's incremental MP4 and Motion JPEG exports."""

from concurrent.futures import ThreadPoolExecutor
from functools import partial
from io import BytesIO
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep

from imageio_ffmpeg import get_ffmpeg_exe
import numpy as np
from PIL import Image
import pytest

from src.python_modelica import mechanism_video as video
from src.python_modelica.app import create_mechanism_app


URL = "/api/mechanism/videos"


@pytest.fixture
def client(monkeypatch, tmp_path):
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(video, "TemporaryDirectory",
                        partial(TemporaryDirectory, dir=scratch))
    yield create_mechanism_app(tmp_path, build=False).test_client()
    assert not list(scratch.iterdir())


def start(client, frames=1, width=64, height=48, **extra):
    response = client.post(URL, json=dict(
        frames=frames, width=width, height=height, **extra))
    assert response.status_code == 200
    return f"{URL}/{response.json['id']}"


def jpeg(color="red", size=(64, 48)):
    data = BytesIO()
    Image.new("RGB", size, color).save(data, "JPEG")
    return data.getvalue()


def upload(client, path, index, data):
    return client.put(f"{path}/{index}", data=data, content_type="image/jpeg")


def test_mp4_frame_order_rate_and_format(client, tmp_path):
    path = start(client, 3)
    for index, color in enumerate(("red", "lime", "blue")):
        assert upload(client, path, index, jpeg(color)).status_code == 204
    with client.post(path + "/finish") as response:
        assert response.status_code == 200
        assert response.mimetype == "video/mp4" and response.cache_control.no_store
        assert response.is_streamed
        movie = tmp_path / "movie.mp4"
        movie.write_bytes(response.data)
        assert movie.stat().st_size == response.content_length
    assert client.post(path + "/finish").status_code == 404
    decoded = subprocess.run([
        get_ffmpeg_exe(), "-hide_banner", "-i", movie, "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
    ], capture_output=True, check=True)
    info = decoded.stderr.decode()
    assert "Video: h264" in info and "yuv420p" in info and "30 fps" in info and "Audio:" not in info
    pixels = np.frombuffer(decoded.stdout, np.uint8).reshape(3, 48, 64, 3)
    np.testing.assert_allclose(pixels.mean(
        axis=(1, 2)), np.eye(3) * 255, atol=5)


@pytest.mark.parametrize("count", [1, 3])
def test_avi_preserves_the_original_jpegs(client, monkeypatch, tmp_path, count):
    monkeypatch.setattr(video, "_nvenc_available",
                        lambda *_: pytest.fail("AVI does not use NVENC"))
    response = client.post(URL, json=dict(
        frames=count, width=64, height=48, format="avi"))
    assert response.status_code == 200 and response.json["encoder"] == "mjpeg"
    path = f"{URL}/{response.json['id']}"
    frames = [jpeg(c) for c in ("red", "lime", "blue")[:count]]
    for index, frame in enumerate(frames):
        assert upload(client, path, index, frame).status_code == 204
    with client.post(path + "/finish") as movie:
        assert movie.status_code == 200 and movie.mimetype == "video/x-msvideo"
        assert movie.is_streamed and movie.cache_control.no_store
        avi = tmp_path / "movie.avi"
        avi.write_bytes(movie.data)
    packets = subprocess.run([
        get_ffmpeg_exe(), "-hide_banner", "-i", avi, "-c:v", "copy", "-f", "mjpeg", "pipe:1",
    ], capture_output=True, check=True)
    assert packets.stdout == b"".join(frames)
    assert b"Video: mjpeg" in packets.stderr and b"30 fps" in packets.stderr and b"Audio:" not in packets.stderr


def test_avi_rejects_extra_images_and_trailing_data(client):
    for data in (jpeg() + jpeg(), jpeg() + b"extra\xff\xd9", jpeg(size=(48, 64))):
        path = start(client, format="avi")
        assert upload(client, path, 0, data).status_code == 400
        assert client.post(path + "/finish").status_code == 404


@pytest.mark.parametrize("probe", ["success", "failed", "timeout"])
def test_mp4_probes_requested_size_and_selects_encoder(client, monkeypatch, probe):
    executable = get_ffmpeg_exe()
    commands = []
    launch = subprocess.Popen

    def run(args, **kwargs):
        assert args[0] == executable and "color=size=320x240:rate=30" in args
        assert args[args.index("-c:v") + 1] == "h264_nvenc"
        if probe == "timeout":
            raise subprocess.TimeoutExpired(args, kwargs["timeout"])
        return subprocess.CompletedProcess(args, 0 if probe == "success" else 1)

    def capture(args, **kwargs):
        commands.append(args)
        return launch(args, **kwargs)

    monkeypatch.setenv("IMAGEIO_FFMPEG_EXE", executable)
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(subprocess, "Popen", capture)
    response = client.post(URL, json=dict(
        frames=1, width=320, height=240, format="mp4"))
    expected = "h264_nvenc" if probe == "success" else "libx264"
    assert response.status_code == 200 and response.json["encoder"] == expected
    args, = commands
    assert args[args.index("-c:v") + 1] == expected and "320x240" in args
    assert client.delete(f"{URL}/{response.json['id']}").status_code == 204


@pytest.mark.skipif(video.os.name != "posix", reason="CPU-only Linux wheel fallback")
def test_system_nvenc_when_bundled_ffmpeg_lacks_support(monkeypatch):
    monkeypatch.delenv("IMAGEIO_FFMPEG_EXE", raising=False)
    monkeypatch.setattr(video.shutil, "which", lambda _: "/usr/bin/ffmpeg")
    monkeypatch.setattr(video, "_nvenc_available",
                        lambda exe, _: exe == "/usr/bin/ffmpeg")
    assert video._mp4_encoder("bundled", "320x240") == (
        "/usr/bin/ffmpeg", "h264_nvenc")
    monkeypatch.setenv("IMAGEIO_FFMPEG_EXE", "custom")
    assert video._mp4_encoder("custom", "320x240") == ("custom", "libx264")


def test_invalid_options_and_capacity(client):
    settings = dict(frames=1, width=64, height=48)
    for bad in ({"frames": 0}, {"frames": True}, {"frames": video.MAX_FRAMES + 1},
                {"width": -2}, {"width": 3}, {"height": 2.0}, {"height": 5000},
                {"width": 4096, "height": 4096}, {
                    "filename": "movie.mp4"}, {"fps": 25},
                {"format": "mov"}, {"format": ["avi"]}, {"format": None}):
        response = client.post(URL, json={**settings, **bad})
        assert response.status_code == 400 and response.json["error"]
    assert client.post(URL, json=[]).status_code == 400
    assert client.post(URL, data="x" * 1025,
                       content_type="application/json").status_code == 413
    active = [start(client) for _ in range(video.MAX_VIDEOS)]
    assert len(set(active)) == len(active)
    assert client.post(URL, json=settings).status_code == 429
    for path in active:
        assert client.delete(path).status_code == 204
        assert client.delete(path).status_code == 204
        assert upload(client, path, 0, jpeg()).status_code == 404


def test_bad_uploads_and_incomplete_exports_discard_the_job(client):
    path = start(client)
    assert client.put(path + "/0", data=jpeg()).status_code == 415
    for data in (b"", b"bad jpeg\xff\xd9", jpeg()[:-2], jpeg(size=(48, 64))):
        path = start(client)
        response = upload(client, path, 0, data)
        assert response.status_code == 400 and response.json["error"]
        assert client.post(path + "/finish").status_code == 404
    assert upload(client, start(client), 1, jpeg()).status_code == 409
    assert client.post(start(client) + "/finish").status_code == 409
    path = start(client)
    assert upload(client, path, 0, jpeg()).status_code == 204
    assert upload(client, path, 1, jpeg()).status_code == 409
    path = start(client)
    assert upload(client, path, 0, b"x" *
                  (10 * 1024**2 + 1)).status_code == 413
    assert client.post(path + "/finish").status_code == 404


def test_cancel_while_receiving_a_frame(client, monkeypatch):
    receiving, resume = Event(), Event()
    decode = video._frame

    def delayed(size, *, keep_jpeg):
        receiving.set()
        assert resume.wait(5)
        return decode(size, keep_jpeg=keep_jpeg)

    monkeypatch.setattr(video, "_frame", delayed)
    path = start(client)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(
            upload, client.application.test_client(), path, 0, jpeg())
        try:
            assert receiving.wait(5)
            assert upload(client, path, 0, jpeg()).status_code == 409
            assert client.delete(path).status_code == 204
        finally:
            resume.set()
        assert pending.result(timeout=5).status_code == 404


def test_disconnected_upload_and_stopped_encoder_release_resources(client, monkeypatch):
    path = start(client)
    interrupted = client.put(path + "/0", data=b"short", content_type="image/jpeg",
                             environ_overrides={"CONTENT_LENGTH": "123"})
    assert interrupted.status_code == 400 and interrupted.json["error"]
    assert client.post(path + "/finish").status_code == 404

    launch = subprocess.Popen

    def stopped(*args, **kwargs):
        process = launch(*args, **kwargs)
        process.kill()
        process.wait(timeout=5)
        return process

    monkeypatch.setattr(subprocess, "Popen", stopped)
    path = start(client, width=320, height=240)
    failed = upload(client, path, 0, jpeg(size=(320, 240)))
    assert failed.status_code == 500 and failed.json["error"]
    assert client.post(path + "/finish").status_code == 404


def test_abandoned_video_expires_without_another_request(client, monkeypatch, tmp_path):
    monkeypatch.setattr(video, "IDLE_SECONDS", .1)
    path = start(client)
    deadline = monotonic() + 5
    while list((tmp_path / "scratch").iterdir()) and monotonic() < deadline:
        sleep(.02)
    assert client.post(path + "/finish").status_code == 404


def test_download_can_close_before_reading_the_entire_file(client):
    data = BytesIO()
    pixels = np.random.default_rng(1).integers(
        0, 256, (480, 640, 3), dtype=np.uint8)
    Image.fromarray(pixels).save(data, "JPEG")
    path = start(client, width=640, height=480)
    assert upload(client, path, 0, data.getvalue()).status_code == 204
    with client.post(path + "/finish") as response:
        assert response.status_code == 200
        assert len(next(iter(response.response))) < response.content_length


def test_size_limit_and_encoder_start_failure(client, monkeypatch):
    monkeypatch.setattr(video, "MAX_BYTES", 1)
    path = start(client)
    response = upload(client, path, 0, jpeg())
    if response.status_code == 204:
        response = client.post(path + "/finish")
    assert response.status_code == 413 and response.json["error"]
    monkeypatch.setattr(video, "_ffmpeg_exe",
                        lambda: "nonexistent-pm-test-ffmpeg")
    response = client.post(URL, json=dict(frames=1, width=64, height=48))
    assert response.status_code == 500 and response.json["error"]


@pytest.mark.parametrize("package", ["imageio_ffmpeg", "PIL"])
def test_missing_dependencies_affect_only_video_export(monkeypatch, tmp_path, package):
    monkeypatch.setitem(sys.modules, package, None)
    client = create_mechanism_app(tmp_path, build=False).test_client()
    assert client.get("/").status_code == 200
    response = client.post(URL, json=dict(frames=1, width=64, height=48))
    assert response.status_code == 503
    assert "imageio-ffmpeg" in response.json["error"] and "Pillow" in response.json["error"]
