import json
import os
import tempfile
import threading
from pathlib import Path
from .preferences import DEFAULT

DEFAULT_SETUP_SSID = "Pi84PlusCE"
DEFAULT_SETUP_PASSWORD = "rasberryti"
DEFAULT_MODEL = DEFAULT["model"]
DEFAULTS = {**DEFAULT, "api_key": "", "camera_width": 1920,
            "camera_height": 1080, "serial_port": "", "wlan": "wlan0",
            "setup_after": 30, "native_usb": False, "camera_utility": "", "camera_index": 0}


class Config:
    def __init__(self, path="/var/lib/pi84/config.json"):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self.lock:
            self.data = dict(DEFAULTS)
            if self.path.exists():
                # Never silently overwrite malformed user configuration.
                self.data.update(json.loads(self.path.read_text(encoding="utf-8")))
            changed = False
            if not self.data.get("setup_password"):
                self.data["setup_password"] = DEFAULT_SETUP_PASSWORD
                changed = True
            if not self.data.get("setup_ssid"):
                self.data["setup_ssid"] = DEFAULT_SETUP_SSID
                changed = True
            if changed or not self.path.exists():
                self._save()
            else:
                self.path.chmod(0o600)

    def get(self, key):
        with self.lock:
            return self.data[key]

    def snapshot(self):
        with self.lock:
            return self.data.copy()

    def update(self, **changes):
        with self.lock:
            previous = self.data.copy()
            self.data.update(changes)
            try:
                self._save()
            except Exception:
                self.data = previous
                raise

    def _save(self):
        fd, name = tempfile.mkstemp(prefix=".config-", dir=self.path.parent)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(self.data, stream, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.path)
        finally:
            if os.path.exists(name):
                os.unlink(name)
