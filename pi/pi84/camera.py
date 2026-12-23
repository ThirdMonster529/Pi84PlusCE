"""Capture JPEG and produce a 160x120 portable palette-index preview."""
import io
import logging
import os
import select
import threading
import time
import shutil
import subprocess
import tempfile
from pathlib import Path
from PIL import Image, ImageOps, ImageChops

WIDTH, HEIGHT = 160, 120
FAST_WIDTH, FAST_HEIGHT = 80, 60
MAX_FRAME = 1_000_000
PREVIEW_FPS = 20  # requested producer rate, not a hardware FPS promise
MAX_JPEG = 3_200_000
LOG = logging.getLogger("pi84.camera")


class CameraError(Exception):
    pass


def preview(jpeg):
    with Image.open(io.BytesIO(jpeg)) as source:
        # JPEG draft decoding saves RAM on the Pi Zero for large photos.
        source.draft("RGB", (WIDTH, HEIGHT))
        img = ImageOps.exif_transpose(source)
        img.thumbnail((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
        img = img.convert("RGB")
        frame = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
        frame.paste(img, ((WIDTH-img.width)//2, (HEIGHT-img.height)//2))
    return palette(frame)


_LEVELS = [(i*5+127)//255 for i in range(256)]
_R = [16+36*i for i in _LEVELS]
_G = [6*i for i in _LEVELS]


def palette(rgb):
    r, g, b = rgb.split()
    return ImageChops.add(ImageChops.add(r.point(_R), g.point(_G)), b.point(_LEVELS)).tobytes()


def live_preview(jpeg, fast=False, zoom=False):
    """Live-only conversion, using cheaper bilinear filtering at small sizes.
    Magnification is centered digital crop, never changes the still capture.
    """
    size = (FAST_WIDTH, FAST_HEIGHT) if fast else (WIDTH, HEIGHT)
    with Image.open(io.BytesIO(jpeg)) as source:
        if not (1 <= source.width <= 640 and 1 <= source.height <= 480):
            raise CameraError("Unexpected viewfinder dimensions.")
        img = source.convert("RGB")
        if zoom:
            w,h=img.size
            img=img.crop((w//4,h//4,w-w//4,h-h//4))
        img.thumbnail(size, Image.Resampling.BILINEAR)
        frame=Image.new("RGB",size)
        frame.paste(img,((size[0]-img.width)//2,(size[1]-img.height)//2))
        # Magnify the crop even when it is smaller than the output canvas.
        if zoom and img.size != size:
            frame=ImageOps.pad(img,size,method=Image.Resampling.BILINEAR,color=(0,0,0))
        return palette(frame)


def still_command(config, tool, path):
    width, height = int(config.get("camera_width")), int(config.get("camera_height"))
    if not (64 <= width <= 8192 and 64 <= height <= 8192 and width*height <= 32_000_000):
        raise CameraError("Invalid camera resolution.")
    cmd = [tool, "--nopreview", "--timeout", "2000", "--width", str(width),
           "--height", str(height), "--camera", str(config.get("camera_index")),
           "--quality", "95"]
    if config.get("camera_autofocus"):
        cmd += ["--autofocus-mode", "auto", "--autofocus-on-capture",
                "--autofocus-range", "full"]
    return cmd + ["--output", str(path)]


def fit_jpeg(jpeg, cancelled, maximum=MAX_JPEG):
    """Prefer full pixel dimensions. Lower JPEG quality before resampling."""
    if len(jpeg) <= maximum:
        return jpeg
    with Image.open(io.BytesIO(jpeg)) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
    # Keep the native 12 MP dimensions whenever possible, with a bounded
    # number of attempts. No repeated encode/decode generations.
    for attempt in range(5):
        for quality in (90, 80, 70, 60, 50):
            if cancelled.is_set():
                raise CameraError("Capture cancelled.")
            with io.BytesIO() as buf:
                image.save(buf, format="JPEG", quality=quality)
                if buf.tell() <= maximum:
                    return buf.getvalue()
        # Only if all full-size encodes exceed the budget, reduce dimensions.
        if attempt < 4:
            resized = image.resize((max(1, image.width*4//5), max(1, image.height*4//5)),
                                   Image.Resampling.LANCZOS)
            image.close()
            image = resized
    raise CameraError("Captured image is too large.")


def capture(config, cancelled):
    tool = config.get("camera_utility") or shutil.which("rpicam-still") or shutil.which("libcamera-still")
    if not tool:
        raise CameraError("Camera tools are missing. Install rpicam-apps-lite.")
    try:
        with tempfile.TemporaryDirectory(prefix="pi84-camera-") as folder:
            path = Path(folder) / "capture.jpg"
            cmd = still_command(config, tool, path)
            with subprocess.Popen(cmd, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL) as proc:
                for _ in range(300):
                    if proc.poll() is not None:
                        break
                    if cancelled.wait(0.1):
                        proc.kill()
                        raise CameraError("Capture cancelled.")
                if proc.poll() is None:
                    proc.kill()
                    raise CameraError("Camera timed out.")
                if proc.returncode != 0:
                    raise CameraError("Capture failed. Check camera, ribbon and AF support.")
            if cancelled.is_set():
                raise CameraError("Capture cancelled.")
            if path.stat().st_size > 20_000_000:
                raise CameraError("Camera output too large. Reduce resolution.")
            jpeg = path.read_bytes()
            with Image.open(io.BytesIO(jpeg)) as im:
                original_size = im.size
            jpeg = fit_jpeg(jpeg, cancelled)
            with Image.open(io.BytesIO(jpeg)) as im:
                final_size = im.size
            LOG.info("Captured %sx%s; prepared %sx%s JPEG (%s bytes)",
                     *original_size, *final_size, len(jpeg))
            return jpeg, preview(jpeg)
    except (OSError, ValueError) as exc:
        raise CameraError("Cannot read camera capture.") from exc


class MJPEGFrames:
    """Bounded stream parser. Keep only the last complete JPEG per read."""
    def __init__(self):
        self.buffer = bytearray()

    def feed(self, data):
        self.buffer.extend(data)
        latest = None
        while True:
            start = self.buffer.find(b"\xff\xd8")
            if start < 0:
                self.buffer[:] = self.buffer[-1:]
                break
            del self.buffer[:start]
            end = self.buffer.find(b"\xff\xd9", 2)
            newer = self.buffer.find(b"\xff\xd8", 2)
            if newer >= 0 and (end < 0 or newer < end):
                del self.buffer[:newer]
                continue
            if end < 0:
                if len(self.buffer)>MAX_FRAME:
                    self.buffer[:] = self.buffer[-1:]
                break
            if end+2 <= MAX_FRAME:
                latest = bytes(self.buffer[:end+2])
            del self.buffer[:end+2]
        return latest


class LiveCamera:
    """Drain the camera stream continuously, decode only requested new frames.
    One latest JPEG and a bounded partial frame; no queued stale video.
    """
    def __init__(self, cfg):
        self.process = self.reader = None
        self.stop = threading.Event()
        self.changed = threading.Condition()
        self.latest = None
        self.sequence = self.delivered = 0
        self.error = None
        tool = shutil.which("rpicam-vid") or shutil.which("libcamera-vid")
        if not tool:
            raise CameraError("Live camera tool missing. Install rpicam-apps.")
        try:
            self.process = subprocess.Popen(
                [tool, "--nopreview", "--timeout", "0", "--codec", "mjpeg",
                 "--width", str(WIDTH), "--height", str(HEIGHT), "--framerate", str(PREVIEW_FPS),
                 "--camera", str(cfg.get("camera_index")), "--output", "-"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
            os.set_blocking(self.process.stdout.fileno(), False)
            self.reader = threading.Thread(target=self._read, args=(self.process,), daemon=True)
            self.reader.start()
        except OSError as exc:
            self.close()
            raise CameraError("Could not start viewfinder.") from exc

    def _read(self, proc):
        parser = MJPEGFrames()
        try:
            fd = proc.stdout.fileno()
            while not self.stop.is_set():
                if not select.select([fd], [], [], .15)[0]:
                    if proc.poll() is not None:
                        break
                    continue
                try:
                    data = os.read(fd, 65536)
                except BlockingIOError:
                    continue
                if not data:
                    break
                latest = parser.feed(data)
                if latest is not None:
                    with self.changed:
                        self.latest = latest
                        self.sequence += 1
                        self.changed.notify_all()
        except (OSError, ValueError):
            pass
        finally:
            with self.changed:
                self.error = "Camera stream ended. Check camera and ribbon."
                self.changed.notify_all()

    def close(self):
        self.stop.set()
        with self.changed:
            self.changed.notify_all()
        proc, self.process = self.process, None
        if proc is not None:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            if self.reader is not None:
                self.reader.join(timeout=.5)
            if proc.stdout:
                proc.stdout.close()

    def frame(self, cancel, fast=False, zoom=False):
        deadline = time.monotonic()+4
        with self.changed:
            while self.sequence == self.delivered:
                if cancel.is_set() or self.stop.is_set():
                    raise CameraError("Viewfinder cancelled.")
                if self.error:
                    raise CameraError(self.error)
                remaining = deadline-time.monotonic()
                if remaining <= 0:
                    raise CameraError("No viewfinder frame received.")
                self.changed.wait(min(.05,remaining))
            if cancel.is_set() or self.stop.is_set():
                raise CameraError("Viewfinder cancelled.")
            latest = self.latest
            self.delivered = self.sequence
        try:
            return live_preview(latest,fast,zoom)
        except (OSError, ValueError) as exc:
            raise CameraError("Invalid camera frame.") from exc
