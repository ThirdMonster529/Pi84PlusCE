"""Capture JPEG and produce a 160x120 portable palette-index preview."""
import io
import shutil
import subprocess
import tempfile
from pathlib import Path
from PIL import Image, ImageOps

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
    pixels = frame.tobytes()
    return bytes(16 + 36*((pixels[i]*5+127)//255) + 6*((pixels[i+1]*5+127)//255) + (pixels[i+2]*5+127)//255
                 for i in range(0,len(pixels),3))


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
