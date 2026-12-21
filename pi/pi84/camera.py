"""Capture JPEG and produce a 160x120 portable palette-index preview."""
import io
import logging
import shutil
import subprocess
import tempfile
from pathlib import Path
from PIL import Image, ImageOps, ImageChops

WIDTH, HEIGHT = 160, 120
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
    r,g,b=frame.split()
    r=r.point([16+36*((i*5+127)//255) for i in range(256)])
    g=g.point([6*((i*5+127)//255) for i in range(256)])
    b=b.point([(i*5+127)//255 for i in range(256)])
    return ImageChops.add(ImageChops.add(r,g),b).tobytes()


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


class LiveCamera:
    """One persistent MJPEG producer, pull frames on demand, never queue video on USB."""
    def __init__(self, cfg):
        import os
        self.process = None
        self.buffer = bytearray()
        self.cfg = cfg
        tool = shutil.which("rpicam-vid") or shutil.which("libcamera-vid")
        if not tool:
            raise CameraError("Live camera tool missing. Install rpicam-apps.")
        try:
            self.process = subprocess.Popen(
                [tool, "--nopreview", "--timeout", "0", "--codec", "mjpeg",
                 "--width", str(WIDTH), "--height", str(HEIGHT), "--framerate", "15",
                 "--camera", str(cfg.get("camera_index")), "--output", "-"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
            os.set_blocking(self.process.stdout.fileno(), False)
        except OSError as exc:
            self.close()
            raise CameraError("Could not start viewfinder.") from exc

    def close(self):
        proc, self.process = self.process, None
        if proc is not None:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            if proc.stdout:
                proc.stdout.close()

    def frame(self, cancel):
        import os
        import select
        import time
        deadline = time.monotonic()+4
        latest = None
        while time.monotonic()<deadline and not cancel.is_set():
            if not self.process or self.process.poll() is not None:
                raise CameraError("Viewfinder failed. Check camera and driver.")
            fd = self.process.stdout.fileno()
            if not select.select([fd],[],[],0.1)[0]:
                if latest is not None:
                    break
                continue
            try:
                data = os.read(fd,65536)
            except BlockingIOError:
                continue
            if not data:
                raise CameraError("Camera stream ended.")
            self.buffer.extend(data)
            while True:
                start = self.buffer.find(b"\xff\xd8")
                if start<0:
                    self.buffer[:] = self.buffer[-1:]
                    break
                del self.buffer[:start]
                end = self.buffer.find(b"\xff\xd9",2)
                if end<0:
                    if len(self.buffer)>1_000_000:
                        self.buffer.clear()
                    break
                latest = bytes(self.buffer[:end+2])
                del self.buffer[:end+2]
            # Drain ready frames but don't starve the receiver on a busy pipe.
            if latest is not None and (not select.select([fd],[],[],0)[0] or time.monotonic()>deadline-3.9):
                break
        if cancel.is_set():
            raise CameraError("Viewfinder cancelled.")
        if latest is None:
            raise CameraError("No viewfinder frame received.")
        try:
            return preview(latest)
        except (OSError, ValueError) as exc:
            raise CameraError("Invalid camera frame.") from exc
