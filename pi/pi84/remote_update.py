"""Runtime side of the root-owned bootstrap's on-demand signed update bridge."""
import os
import time
import uuid
from pathlib import Path

from .calc_ota import atomic_json, read_json, TransferError

def outstanding():
    """A cancelled/timed-out wait may leave the stable bootstrap writing."""
    value=os.environ.get("PI84_OTA_BRIDGE")
    if not value:return False
    folder=Path(value)
    req=read_json(folder/"request.json",{})
    resp=read_json(folder/"response.json",{})
    return (isinstance(req,dict) and req.get("action") in ("check","rollback")
            and bool(req.get("id")) and (not isinstance(resp,dict) or resp.get("id")!=req["id"]))


def check(cancel, progress, directory=None, action="check"):
    # A runtime received by an older bootstrap must never attempt to activate
    # itself. The local installer upgrades the stable bootstrap once.
    if directory is None:
        value = os.environ.get("PI84_OTA_BRIDGE")
        if not value:
            return "bootstrap_required", None
        directory = Path(value)
    else:
        directory = Path(directory)
    if action not in ("check","rollback"):raise ValueError("Invalid update action.")
    if action=="rollback" and os.environ.get("PI84_ROLLBACK_BRIDGE")!="1":return "bootstrap_required",None
    token = uuid.uuid4().hex
    request = directory / "request.json"
    response = directory / "response.json"
    atomic_json(request, {"id": token, "action": action})
    deadline = time.monotonic() + 65
    next_progress = 0
    while not cancel.is_set() and time.monotonic() < deadline:
        result = read_json(response, {})
        if isinstance(result, dict) and result.get("id") == token:
            state = result.get("state")
            if state in ("ready", "current", "disabled", "offline", "error", "busy", "blocked", "unavailable"):
                return state, (directory, token) if state == "ready" else None
        now = time.monotonic()
        if now >= next_progress:
            progress()
            next_progress = now + 4
        cancel.wait(.2)
    raise TransferError("GitHub check cancelled or timed out.")


def apply(ticket):
    directory, token = ticket
    atomic_json(directory / "request.json", {"id": token, "action": "apply"})
