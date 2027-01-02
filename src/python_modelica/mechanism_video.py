"""Stream viewer frames to an H.264 encoder or copy them into a Motion JPEG AVI."""

import atexit
from contextlib import contextmanager, suppress
from io import BytesIO
import os
from pathlib import Path
import secrets
import shutil
import subprocess
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore, Event, Lock, Thread
from time import monotonic

from flask import Blueprint, request, send_file
from werkzeug.exceptions import ClientDisconnected, RequestEntityTooLarge

from .i18n import tr


FPS = 30
MAX_FRAMES = FPS * 3600
MAX_SIDE = 4096
MAX_PIXELS = 4096 * 2160
MAX_BYTES = 2 * 1024**3
MAX_VIDEOS = 2
IDLE_SECONDS = 120
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_H264_OPTIONS = {
    "h264_nvenc": ("-preset", "p4", "-rc", "vbr", "-cq", "18", "-b:v", "0"),
    "libx264": ("-threads", "2", "-preset", "veryfast", "-tune", "zerolatency", "-crf", "18"),
}


class _VideoError(Exception):
    def __init__(self, message, status=400):
        super().__init__(tr(message))
        self.status = status


def _ffmpeg_exe():
    # Keep older installations usable until the user actually requests video.
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
        from PIL import features

        if features.check_codec("jpg"):
            return get_ffmpeg_exe()
    except (ImportError, RuntimeError, OSError) as exc:
        raise _VideoError("server.videoDependencies", 503) from exc
    raise _VideoError("server.videoDependencies", 503)


def _nvenc_available(executable, resolution):
    # Listing encoders cannot detect a missing driver, an unsupported GPU or
    # exhausted encoder sessions. Try the actual settings and frame size.
    try:
        result = subprocess.run([
            executable, "-nostdin", "-xerror", "-f", "lavfi",
            "-i", f"color=size={resolution}:rate={FPS}", "-frames:v", "1",
            "-c:v", "h264_nvenc", *
            _H264_OPTIONS["h264_nvenc"], "-pix_fmt", "yuv420p", "-f", "null", "-",
        ], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=5, creationflags=_NO_WINDOW)
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _mp4_encoder(executable, resolution):
    if _nvenc_available(executable, resolution):
        return executable, "h264_nvenc"
    # Some Linux wheels ship a CPU-only FFmpeg. Respect an explicit override.
    if os.name == "posix" and not os.environ.get("IMAGEIO_FFMPEG_EXE"):
        system = shutil.which("ffmpeg")
        if system and system != executable and os.path.isabs(system) and _nvenc_available(system, resolution):
            return system, "h264_nvenc"
    return executable, "libx264"


def _frame(size, *, keep_jpeg):
    from PIL import Image

    if request.mimetype != "image/jpeg":
        raise _VideoError("server.videoFrame", 415)
    data = request.get_data(cache=False)
    if not data.endswith(b"\xff\xd9"):
        raise _VideoError("server.videoFrame")
    try:
        # Check dimensions before allocating the decoded image.
        with Image.open(BytesIO(data), formats=["JPEG"]) as image:
            if image.format != "JPEG" or image.size != size:
                raise _VideoError("server.videoFrame")
            if keep_jpeg:
                # image2pipe splits the byte stream at JPEG boundaries. Only
                # accept one complete browser frame per PUT, with no trailers.
                if data.find(b"\xff\xd8", 2) >= 0 or data.find(b"\xff\xd9") != len(data) - 2:
                    raise _VideoError("server.videoFrame")
                image.load()
                return data
            return (image if image.mode == "RGB" else image.convert("RGB")).tobytes()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise _VideoError("server.videoFrame") from exc


class _Video:
    def __init__(self, width, height, frames, container):
        executable = _ffmpeg_exe()
        resolution = f"{width}x{height}"
        if container == "avi":
            self.encoder = "mjpeg"
            self.mimetype = "video/x-msvideo"
            options = ["-f", "image2pipe", "-framerate", str(FPS), "-c:v", "mjpeg",
                       "-i", "pipe:0", "-an", "-c:v", "copy"]
        else:
            executable, self.encoder = _mp4_encoder(executable, resolution)
            self.mimetype = "video/mp4"
            options = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", resolution,
                       "-framerate", str(FPS), "-i", "pipe:0", "-an", "-filter_threads", "1",
                       "-c:v", self.encoder, *_H264_OPTIONS[self.encoder],
                       "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
        self.size = width, height
        self.frames = frames
        self.index = 0
        self.writing = Lock()
        self.done = Event()
        self.touched = monotonic()
        self.temp = TemporaryDirectory(prefix="pm-video-")
        self.output = Path(self.temp.name) / f"video.{container}"
        try:
            self.process = subprocess.Popen([
                executable, "-nostdin", "-xerror", *options, str(self.output),
            ], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=_NO_WINDOW)
        except Exception:
            self.temp.cleanup()
            raise
        atexit.register(self.close)

    def close(self):
        atexit.unregister(self.close)
        # Killing first also releases a writer blocked on a full pipe.
        try:
            if self.process.poll() is None:
                self.process.kill()
            self.process.wait()
        finally:
            with suppress(OSError):
                self.process.stdin.close()
            self.temp.cleanup()

    def check_size(self):
        if self.output.exists() and self.output.stat().st_size > MAX_BYTES:
            raise _VideoError("server.videoTooLarge", 413)

    def write(self, index):
        if index != str(self.index) or self.index >= self.frames:
            raise _VideoError("server.videoOrder", 409)
        frame = _frame(self.size, keep_jpeg=self.encoder == "mjpeg")
        if self.done.is_set():
            raise _VideoError("server.videoMissing", 404)
        try:
            self.process.stdin.write(frame)
        except (ValueError, OSError) as exc:
            if self.done.is_set():
                raise _VideoError("server.videoMissing", 404) from exc
            raise
        self.index += 1
        self.check_size()

    def finish(self):
        if self.index != self.frames:
            raise _VideoError("server.videoOrder", 409)
        self.process.stdin.close()
        if self.process.wait(timeout=60) or not self.output.stat().st_size:
            raise _VideoError("server.videoEncode", 500)
        self.check_size()


def create_video_blueprint():
    api = Blueprint("mechanism_video", __name__,
                    url_prefix="/api/mechanism/videos")
    videos: dict[str, _Video] = {}
    lock = Lock()
    slots = BoundedSemaphore(MAX_VIDEOS)

    def remove(token):
        with lock:
            video = videos.pop(token, None)
            if video:
                video.done.set()
                slots.release()
            return video

    def expire(token, video):
        # One sleeping watchdog per active encoder, independent of request traffic.
        while not video.done.wait(max(0, video.touched + IDLE_SECONDS - monotonic())):
            if monotonic() - video.touched >= IDLE_SECONDS:
                cancel(token)
                return

    @contextmanager
    def writer(token):
        with lock:
            video = videos.get(token)
            if not video:
                raise _VideoError("server.videoMissing", 404)
            if not video.writing.acquire(blocking=False):
                raise _VideoError("server.videoOrder", 409)
            video.touched = monotonic()
        try:
            yield video
        except Exception:
            cancel(token)
            raise
        finally:
            video.writing.release()

    @api.post("")
    def start():
        if request.content_length is not None and request.content_length > 1024:
            raise RequestEntityTooLarge()
        body = request.get_json(silent=True)
        if (not isinstance(body, dict) or body.keys() - {"format"} != {"width", "height", "frames"}
                or body.get("format", "mp4") not in ("mp4", "avi")
                or any(type(body[k]) is not int or body[k] <= 0 for k in ("width", "height", "frames"))
                or body["frames"] > MAX_FRAMES or body["width"] * body["height"] > MAX_PIXELS
                or any(body[k] % 2 or body[k] > MAX_SIDE for k in ("width", "height"))):
            raise _VideoError("server.videoSettings")
        token = secrets.token_urlsafe(24)
        # Reserve a slot while probing hardware, without blocking uploads or cancellation.
        if not slots.acquire(blocking=False):
            raise _VideoError("server.videoBusy", 429)
        try:
            video = _Video(body["width"], body["height"],
                           body["frames"], body.get("format", "mp4"))
        except Exception:
            slots.release()
            raise
        with lock:
            videos[token] = video
        try:
            Thread(target=expire, args=(token, video), daemon=True).start()
        except RuntimeError:
            cancel(token)
            raise
        return {"id": token, "encoder": video.encoder}

    @api.put("/<token>/<index>")
    def frame(token, index):
        with writer(token) as video:
            video.write(index)
        return "", 204

    @api.post("/<token>/finish")
    def finish(token):
        with writer(token) as video:
            video.finish()
            if not remove(token):
                raise _VideoError("server.videoMissing", 404)
        # Hand ownership to WSGI. Close the file before removing the directory,
        # including on Windows and when the client disconnects mid-download.
        try:
            response = send_file(
                video.output, mimetype=video.mimetype, conditional=False, etag=False)
            response.direct_passthrough = False
            response.call_on_close(video.close)
            return response
        except Exception:
            video.close()
            raise

    @api.delete("/<token>")
    def cancel(token):
        video = remove(token)
        if video:
            video.close()
        return "", 204

    @api.errorhandler(_VideoError)
    def invalid(error):
        return {"error": str(error)}, error.status

    @api.errorhandler(ClientDisconnected)
    def disconnected(_error):
        return {"error": tr("server.videoFrame")}, 400

    @api.errorhandler(OSError)
    @api.errorhandler(RuntimeError)
    @api.errorhandler(subprocess.SubprocessError)
    def unavailable(_error):
        return {"error": tr("server.videoEncode")}, 500

    @api.after_request
    def no_cache(response):
        response.cache_control.no_store = True
        return response

    return api
