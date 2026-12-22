import json
import os
from .durability import replace_synced
import tempfile
import threading
from pathlib import Path
from .preferences import DEFAULT

DEFAULT_SETUP_SSID = "Pi84PlusCE"
DEFAULT_SETUP_PASSWORD = "rasberryti"
DEFAULT_MODEL = DEFAULT["model"]
DEFAULTS = {**DEFAULT, "api_key": "", "camera_width": 4608,
            "camera_height": 2592, "camera_autofocus": True,
            "setup_ssid": DEFAULT_SETUP_SSID, "setup_password": DEFAULT_SETUP_PASSWORD,
            "serial_port": "", "wlan": "wlan0", "setup_after": 30,
            "native_usb": False, "camera_utility": "", "camera_index": 0,
            "provider": "groq", "provider_profiles": {}, "instructions": "",
            "smart_context": True, "context_chars": 4500, "auto_titles": True}

# Store the baseline used by the previous runtime, not the user's secret
# values. Only settings still matching an old shipped default are migrated.
# Resolution is a pair: preserve both values if either was customized.
DEFAULT_GROUPS = (("setup_ssid",), ("setup_password",),
                  ("camera_width", "camera_height"), ("camera_autofocus",))
LEGACY_DEFAULTS = {"setup_ssid": "Pi84PlusCE", "setup_password": "rasberryti",
                   "camera_width": 1920, "camera_height": 1080,
                   "camera_autofocus": True}
BASELINE_KEY = "_pi84_default_baseline"


def migrate_defaults(stored, defaults=DEFAULTS):
    if not isinstance(stored, dict):
        raise ValueError("Configuration must be a JSON object.")
    # Older releases consistently wrote their defaults into config.json.
    previous = stored.get(BASELINE_KEY, LEGACY_DEFAULTS)
    if not isinstance(previous, dict):
        previous = LEGACY_DEFAULTS
    result = {**defaults, **stored}
    for group in DEFAULT_GROUPS:
        if all(stored.get(k, previous.get(k, LEGACY_DEFAULTS[k])) ==
               previous.get(k, LEGACY_DEFAULTS[k]) or
               (k in ("setup_ssid", "setup_password") and not stored.get(k))
               for k in group):
            for k in group:
                result[k] = defaults[k]
        else:
            # Missing partner of a customized resolution retains its prior
            # value rather than mixing an old width with a new height.
            for k in group:
                result[k] = stored.get(k, previous.get(k, LEGACY_DEFAULTS[k]))
    for k in ("setup_ssid", "setup_password"):
        if not result.get(k):
            result[k] = defaults[k]
    result[BASELINE_KEY] = {k: defaults[k] for group in DEFAULT_GROUPS for k in group}
    return result


class Config:
    def __init__(self, path="/var/lib/pi84/config.json"):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self.lock:
            exists = self.path.exists()
            # Never silently overwrite malformed user configuration.
            stored = json.loads(self.path.read_text(encoding="utf-8")) if exists else {}
            self.data = migrate_defaults(stored)
            if not exists or self.data != stored:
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
            replace_synced(name, self.path)
        finally:
            if os.path.exists(name):
                os.unlink(name)
