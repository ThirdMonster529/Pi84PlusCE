"""Stable systemd entry point, with short probation and rollback."""
import logging
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import ota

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
    env=dict(os.environ,PI84_HEALTH_FILE=str(health))
    child=subprocess.Popen([sys.executable,"-m","pi84"],cwd=runtime,env=env)
    confirmed=False
    while child.poll() is None:
        if stopping:
            child.terminate()
            try:return child.wait(timeout=45),False
            except subprocess.TimeoutExpired:child.kill();return child.wait(),False
        if probation and not confirmed and time.monotonic()-start>=30:
            # A process surviving alone is insufficient; require its fresh init marker.
            marker=ota.read_json(health,{})
            if marker!={"pid":child.pid,"version":ota.current_version(runtime)}:
                LOG.warning("New backend did not report initialization.")
                child.terminate()
                try:child.wait(timeout=45)
                except subprocess.TimeoutExpired:child.kill();child.wait()
                return 1,False
            ota.PENDING.unlink(missing_ok=True)
            confirmed=True
            LOG.info("New release survived startup probation.")
        time.sleep(.25)
    code=child.returncode
    return code,confirmed


def main():
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    signal.signal(signal.SIGTERM,stopped);signal.signal(signal.SIGINT,stopped)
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
    code,confirmed=run_backend(ota.CURRENT.resolve(),bool(new))
    if stopping:return 0
    if new and not confirmed:
        LOG.warning("New runtime stopped during probation; rolling back.")
        ota.recover_pending()
        code,_=run_backend(old,False)
    return code if code>=0 else 1

if __name__=="__main__":
    sys.exit(main())
