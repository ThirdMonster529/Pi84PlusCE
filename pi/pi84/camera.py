"""Capture JPEG and produce a 160x120 portable palette-index preview."""
import io
import shutil
import subprocess
import tempfile
from pathlib import Path
from PIL import Image, ImageOps, ImageChops

WIDTH, HEIGHT = 160, 120
MAX_JPEG = 3_200_000


class CameraError(Exception):
    pass


def preview(jpeg):
    with Image.open(io.BytesIO(jpeg)) as source:
        img = ImageOps.exif_transpose(source).convert("RGB")
        img.thumbnail((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
        frame = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
        frame.paste(img, ((WIDTH-img.width)//2, (HEIGHT-img.height)//2))
    r,g,b=frame.split()
    r=r.point([16+36*((i*5+127)//255) for i in range(256)])
    g=g.point([6*((i*5+127)//255) for i in range(256)])
    b=b.point([(i*5+127)//255 for i in range(256)])
    return ImageChops.add(ImageChops.add(r,g),b).tobytes()


def capture(config, cancelled):
    tool = config.get("camera_utility") or shutil.which("rpicam-still") or shutil.which("libcamera-still")
    if not tool:
        raise CameraError("Camera tools are missing. Install rpicam-apps-lite.")
    try:
        with tempfile.TemporaryDirectory(prefix="pi84-camera-") as folder:
            path = Path(folder) / "capture.jpg"
            cmd = [tool, "--nopreview", "--timeout", "900", "--width",
                   str(config.get("camera_width")), "--height",
                   str(config.get("camera_height")), "--camera",
                   str(config.get("camera_index")), "--quality", "85",
                   "--output", str(path)]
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
                    raise CameraError("Camera capture failed. Check ribbon and driver.")
            if path.stat().st_size > 20_000_000:
                raise CameraError("Camera output too large. Reduce resolution.")
            jpeg = path.read_bytes()
            if len(jpeg) > MAX_JPEG:
                with Image.open(io.BytesIO(jpeg)) as im:
                    im.thumbnail((1920, 1440))
                    buf = io.BytesIO()
                    im.convert("RGB").save(buf, format="JPEG", quality=75)
                    jpeg = buf.getvalue()
            if len(jpeg) > MAX_JPEG:
                raise CameraError("Captured image is too large.")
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
