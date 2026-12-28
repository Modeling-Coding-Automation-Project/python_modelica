"""Encode one JPEG at a time and stream the finished, silent MP4 to the viewer."""

import atexit
from contextlib import contextmanager, suppress
from io import BytesIO
from pathlib import Path
import secrets
import subprocess
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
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


def _frame(size):
    from PIL import Image

    if request.mimetype != "image/jpeg":
        raise _VideoError("server.videoFrame", 415)
    data = request.get_data(cache=False)
    if not data.endswith(b"\xff\xd9"):
        raise _VideoError("server.videoFrame")
    try:
        # Check dimensions before allocating the decoded image. Send exactly one
        # RGB frame to FFmpeg, even if the request contains trailing JPEG data.
        with Image.open(BytesIO(data), formats=["JPEG"]) as image:
            if image.format != "JPEG" or image.size != size:
                raise _VideoError("server.videoFrame")
            return (image if image.mode == "RGB" else image.convert("RGB")).tobytes()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise _VideoError("server.videoFrame") from exc


class _Video:
    def __init__(self, width, height, frames):
        executable = _ffmpeg_exe()
        self.size = width, height
        self.frames = frames
        self.index = 0
        self.writing = Lock()
        self.done = Event()
        self.touched = monotonic()
        self.temp = TemporaryDirectory(prefix="pm-video-")
        self.output = Path(self.temp.name) / "video.mp4"
        try:
            self.process = subprocess.Popen([
                executable, "-nostdin", "-xerror",
                "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}",
                "-framerate", str(FPS), "-i", "pipe:0", "-an",
                "-filter_threads", "1", "-c:v", "libx264", "-threads", "2",
                "-preset", "veryfast", "-tune", "zerolatency", "-crf", "18",
                "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(self.output),
            ], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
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
        pixels = _frame(self.size)
        if self.done.is_set():
            raise _VideoError("server.videoMissing", 404)
        try:
            self.process.stdin.write(pixels)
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
    api = Blueprint("mechanism_video", __name__, url_prefix="/api/mechanism/videos")
    videos: dict[str, _Video] = {}
    lock = Lock()

    def remove(token):
        with lock:
            video = videos.pop(token, None)
            if video:
                video.done.set()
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
        if (not isinstance(body, dict) or body.keys() != {"width", "height", "frames"}
                or any(type(v) is not int or v <= 0 for v in body.values())
                or body["frames"] > MAX_FRAMES or body["width"] * body["height"] > MAX_PIXELS
                or any(body[k] % 2 or body[k] > MAX_SIDE for k in ("width", "height"))):
            raise _VideoError("server.videoSettings")
        token = secrets.token_urlsafe(24)
        with lock:
            if len(videos) >= MAX_VIDEOS:
                raise _VideoError("server.videoBusy", 429)
            video = videos[token] = _Video(**body)
        try:
            Thread(target=expire, args=(token, video), daemon=True).start()
        except RuntimeError:
            cancel(token)
            raise
        return {"id": token}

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
            response = send_file(video.output, mimetype="video/mp4", conditional=False, etag=False)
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
