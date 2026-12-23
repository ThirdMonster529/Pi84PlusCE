"""Stable systemd entry point, with short probation and rollback."""
import logging
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import ota
import rollback
from power_storage import require_persistent
from manual_ota import ManualOTA

LOG=logging.getLogger("pi84.boot")
stopping=False
child=None


def stopped(*_):
    global stopping
    stopping=True
    if child and child.poll() is None:
        child.terminate()


def run_backend(runtime, probation=False):
    global child
    start=time.monotonic()
    health=Path("/run/pi84/backend-health.json")
    health.unlink(missing_ok=True)
    bridge=ManualOTA(runtime)
    env=dict(os.environ,PI84_HEALTH_FILE=str(health),PI84_OTA_BRIDGE=str(bridge.directory),PI84_ROLLBACK_BRIDGE="1",PI84_OTA_POLICY=ota.POLICY)
    child=subprocess.Popen([sys.executable,"-E","-B","-m","pi84"],cwd=runtime,env=env)
    confirmed=False
    while child.poll() is None:
        if stopping:
            child.terminate()
            try:return child.wait(timeout=45),False,None
            except subprocess.TimeoutExpired:child.kill();return child.wait(),False,None
        if probation and not confirmed and time.monotonic()-start>=30:
            # A process surviving alone is insufficient; require its fresh init marker.
            marker=ota.read_json(health,{})
            if marker!={"pid":child.pid,"version":ota.current_version(runtime)}:
                LOG.warning("New backend did not report initialization.")
                child.terminate()
                try:child.wait(timeout=45)
                except subprocess.TimeoutExpired:child.kill();child.wait()
                return 1,False,None
            pending=ota.read_json(ota.PENDING,{})
            if isinstance(pending,dict) and pending.get("old") and pending.get("new"):
                if ota.version_number(pending["old"])<ota.version_number(pending["new"]):
                    try:rollback.remember(ota.RELEASES/pending["old"],ota.RELEASES/pending["new"])
                    except (OSError,ValueError):LOG.warning("Could not remember previous release for manual rollback.")
            ota.durable_unlink(ota.PENDING)
            confirmed=True
            LOG.info("New release survived startup probation.")
        staged=bridge.poll(probation and not confirmed)
        if staged and not stopping:
            # Backend has already received the calculator's restart acknowledgement.
            # Stop it before changing the runtime symlink.
            child.terminate()
            try:child.wait(timeout=45)
            except subprocess.TimeoutExpired:child.kill();child.wait()
            return 0,confirmed,staged
        time.sleep(.25)
    code=child.returncode
    return code,confirmed,None


def main():
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    signal.signal(signal.SIGTERM,stopped);signal.signal(signal.SIGINT,stopped)
    require_persistent()
    ota.recover_pending()
    old=ota.CURRENT.resolve()
    new=None
    try:
        new=ota.check_configured_update()
        if new and not stopping:
            ota.mark_pending(old,new)
            ota.activate(new)
            LOG.info("Activated release %s; retaining previous release.",ota.current_version(new))
    except Exception as exc:
        LOG.warning("OTA not applied (%s); using installed runtime.",type(exc).__name__)
        # If activation only partially succeeded, recover the pending state.
        ota.recover_pending()
        new=None
    if stopping:return 0
    while not stopping:
        code,confirmed,staged=run_backend(ota.CURRENT.resolve(),bool(new))
        if stopping:return 0
        if new and not confirmed:
            LOG.warning("New runtime stopped during probation; rolling back.")
            ota.recover_pending()
            new=None
            continue
        if staged:
            old=ota.CURRENT.resolve()
            try:
                # Never reduce a pre-existing rollback floor.
                if ota.version_number(ota.current_version(staged))<ota.version_number(ota.current_version(old)):
                    held=ota.failed_version(ota.FAILED)
                    floor=max((ota.current_version(old),held or ota.current_version(old)),key=ota.version_number)
                    ota.atomic_json(ota.FAILED,{"version":floor})
                    ota.durable_unlink(ota.STATE/"ota-retry.json")
                ota.mark_pending(old,staged)
                ota.activate(staged)
                new=staged
                LOG.info("Activated signed manual update %s; probation started.",ota.current_version(staged))
            except Exception:
                LOG.exception("Manual activation failed; recovering previous runtime.")
                ota.recover_pending()
                new=None
            continue
        return code if code>=0 else 1
    return 0

if __name__=="__main__":
    sys.exit(main())
