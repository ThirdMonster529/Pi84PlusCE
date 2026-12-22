"""Stable bootstrap owns signed staging and activation; runtime only requests it."""
import logging
import re
import time
import subprocess
import sys
from pathlib import Path
import ota
import rollback

LOG = logging.getLogger("pi84.ota")
DIRECTORY = Path("/run/pi84/ota-bridge")


class ManualOTA:
    def __init__(self, runtime, directory=DIRECTORY):
        self.runtime = Path(runtime)
        self.directory = Path(directory)
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.request = self.directory / "request.json"
        self.response = self.directory / "response.json"
        self.request.unlink(missing_ok=True)
        self.response.unlink(missing_ok=True)
        self.seen = None
        self.staged = None
        self.staged_at = 0

    def reply(self, token, state):
        ota.atomic_json(self.response, {"id": token, "state": state})

    def poll(self, probation=False):
        req = ota.read_json(self.request, {})
        if not isinstance(req, dict):
            return None
        token, action = req.get("id"), req.get("action")
        if not isinstance(token, str) or not re.fullmatch("[0-9a-f]{32}", token) or action not in ("check", "apply", "rollback"):
            return None
        if (token, action) == self.seen:
            return None
        self.seen = (token, action)
        if action == "apply":
            if (not probation and self.staged and self.staged[0] == token and
                    time.monotonic()-self.staged_at < 90):
                _,staged,expected,allow_cache = self.staged
                self.staged = None
                try:
                    if ota.inventory(staged,allow_cache=allow_cache)!=expected:
                        raise ValueError("Staged runtime changed after verification.")
                except (ValueError,OSError):
                    LOG.warning("Refused changed or unsafe staged runtime.")
                    self.reply(token,"error")
                    return None
                LOG.info("Calculator approved restart for signed release %s", ota.current_version(staged))
                return staged
            self.reply(token, "error")
            return None
        self.staged = None
        if probation:
            self.reply(token, "busy")
            return None
        if action=="rollback":
            target=rollback.candidate(self.runtime)
            if target is None:
                self.reply(token,"unavailable")
            else:
                try:
                    expected=ota.inventory(target,allow_cache=True)
                    subprocess.run([sys.executable,"-E","-B","-m","pi84","--self-test"],cwd=target,check=True,timeout=12,
                                   stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    if ota.inventory(target,allow_cache=True)!=expected:
                        raise ValueError("Rollback runtime changed during self-test.")
                except (OSError,ValueError,subprocess.SubprocessError):
                    self.reply(token,"unavailable")
                    return None
                self.staged=(token,target,expected,True)
                self.staged_at=time.monotonic()
                self.reply(token,"ready")
            return None
        try:
            trust=ota.load_trust(ota.CONFIG,ota.PUBLIC)
            if trust is None:
                LOG.info("Manual GitHub check: OTA signing not configured")
                self.reply(token,"disabled")
                return None
            if not ota.wifi_available(wait=1):
                self.reply(token, "offline")
                return None
            LOG.info("Calculator requested GitHub update check")
            new = ota.stage(*trust, self.runtime, ota.RELEASES, ota.FAILED)
            if new is None:
                failed=ota.read_json(ota.FAILED,{})
                blocked=(isinstance(failed,dict) and failed.get("version") and
                         ota.version_number(failed["version"])>ota.version_number(ota.current_version(self.runtime)))
                self.reply(token, "blocked" if blocked else "current")
            else:
                self.staged = (token, new, ota.inventory(new), False)
                self.staged_at = time.monotonic()
                self.reply(token, "ready")
        except Exception as exc:
            LOG.warning("Manual GitHub update check failed: %s", type(exc).__name__)
            self.reply(token, "error")
        return None
