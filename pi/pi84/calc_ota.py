"""Receiver-paced calculator OTA, with a durable Pi-side confirmation log."""
import json
import logging
import os
from .durability import replace_synced
import queue
import struct
import tempfile
import time
import threading
from pathlib import Path

from . import protocol as p

LOG = logging.getLogger("pi84.calc_ota")
ACK_BEGIN, ACK_CHUNK, ACK_VERIFIED, ACK_FAILED, ACK_RESTART = range(5)
ACK_TIMEOUT = 12
ACK_BEGIN_TIMEOUT = 30
ACK_VERIFY_TIMEOUT = 45
TRANSFER_TIMEOUT = 180
CHUNK_SIZE = 512
LEGACY_CHUNK_SIZE = 256
LEGACY_PAUSE = .025
REPORT = struct.Struct("<BIBBI")
RECEIPTS = ("none", "committing", "committed", "readback_failed",
            "program_archive_failed", "metadata_write_failed",
            "metadata_verify_failed", "launch_failed")


class TransferError(Exception):
    pass


def version_text(v):
    return ".".join(str((v >> n) & 255) for n in (16, 8, 0))


def valid_version(v):
    return 0 < v <= 0xffffff


def atomic_json(path, obj):
    path = Path(path)
    fd, name = tempfile.mkstemp(prefix=".pi84-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(obj, f, separators=(",", ":"))
            f.flush()
            os.fsync(f.fileno())
        replace_synced(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except (ValueError, OSError):
        return default


class Journal:
    """Records the last attempt; never equates sending bytes with installing."""
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()
        state = read_json(path, {})
        self.state = state if isinstance(state, dict) else {}

    def save(self):
        with self.lock:
            try:
                atomic_json(self.path, self.state)
            except OSError:
                LOG.exception("Could not persist calculator OTA status")

    def start(self, running, slot, target, size, acknowledged):
        with self.lock:
            self.state["attempt"] = dict(from_version=version_text(running), target=version_text(target),
                                         slot=slot, size=size, mode="ack" if acknowledged else "legacy",
                                         state="transferring", time=time.time())
            LOG.info("Sending calculator update %s -> %s, slot %s, %d bytes (%s)",
                     version_text(running), version_text(target), "AB"[slot], size,
                     "receiver-paced" if acknowledged else "legacy paced")
            self.save()

    def phase(self, state, detail=None):
        with self.lock:
            attempt = self.state.get("attempt")
            if not isinstance(attempt, dict):
                return
            attempt.update(state=state, time=time.time())
            if detail is not None:
                attempt["detail"] = detail
            else:
                attempt.pop("detail", None)
            LOG.info("Calculator OTA: %s%s", state, ": " + detail if detail else "")
            self.save()

    def running(self, slot, version, receipt=0, target_slot=0, target=0):
        with self.lock:
            current = dict(slot=slot, version=version_text(version))
            if receipt:
                current.update(receipt=RECEIPTS[receipt], receipt_slot=target_slot,
                               receipt_version=version_text(target))
            if current != self.state.get("running"):
                LOG.info("Calculator running %s, slot %s%s", current["version"], "AB"[slot],
                         ("; receipt: "+RECEIPTS[receipt]) if receipt else "")
                self.state["running"] = current
                self.save()
            attempt = self.state.get("attempt")
            if not isinstance(attempt, dict):
                return
            expected = attempt.get("target")
            expected_slot = attempt.get("slot")
            if current["version"] == expected and slot == expected_slot:
                if attempt.get("state") != "running_confirmed":
                    self.phase("running_confirmed", "New slot reported its running version.")
            elif receipt and version_text(target) == expected and target_slot == expected_slot:
                # A later intentional recovery launch should not rewrite a previously
                # confirmed success. The running version is still separately recorded.
                if attempt.get("state") == "running_confirmed":
                    return
                state = ("installed_not_running" if receipt == 2 else
                         "commit_unconfirmed" if receipt == 1 else RECEIPTS[receipt])
                if attempt.get("state") != state:
                    self.phase(state, "Calculator installation receipt.")
            elif attempt.get("state") in ("awaiting_install", "sent_unconfirmed"):
                # The old program may reconnect while a user is recovering or
                # manually reopening the app. This is not proof of a failed install.
                self.phase("not_confirmed", "Calculator reported a different running slot/version.")


def decode_report(raw):
    if len(raw) != REPORT.size:
        raise ValueError("Invalid calculator update report")
    slot, running, receipt, target_slot, target = REPORT.unpack(raw)
    if slot not in (0, 1) or not valid_version(running) or receipt >= len(RECEIPTS):
        raise ValueError("Invalid calculator version report")
    if (receipt and (target_slot not in (0, 1) or not valid_version(target))) or (not receipt and (target_slot or target)):
        raise ValueError("Invalid calculator update receipt")
    return slot, running, receipt, target_slot, target


def wait_ack(acks, phase, offset, cancel, closed, deadline, *, timeout=None, heartbeat=None):
    until = min(deadline, time.monotonic() + (ACK_TIMEOUT if timeout is None else timeout))
    next_heartbeat=time.monotonic()+2
    while not cancel.is_set() and not closed.is_set():
        now=time.monotonic()
        remain = until - now
        if heartbeat and now>=next_heartbeat and remain>0:
            heartbeat();next_heartbeat=now+2
        if remain <= 0:
            raise TransferError("Calculator acknowledgement timed out.")
        try:
            raw = acks.get(timeout=min(.15, remain))
        except queue.Empty:
            continue
        if raw and raw[0] == ACK_FAILED:
            detail = raw[1:113].decode("ascii", errors="replace")
            detail = "".join(c if 32 <= ord(c) <= 126 else "?" for c in detail)
            raise TransferError("Calculator refused update: " + detail)
        if raw == struct.pack("<BH", phase, offset):
            return
        # Unexpected acknowledgements are not interpreted as success.
        raise TransferError("Unexpected calculator acknowledgement.")
    raise TransferError("Update cancelled or USB disconnected.")


def send_program(session, frame, cancel, header, raw, modern):
    slot, target, size, _ = struct.unpack("<BIHI", header)
    running = struct.unpack_from("<I", frame.payload, 1)[0]
    journal = session.ota_journal
    journal.start(running, slot, target, size, modern)
    deadline = time.monotonic() + TRANSFER_TIMEOUT
    try:
        # Old receivers abort after 9 seconds without STATUS, even if they
        # are busy checking an archived slot or verifying the received CRC.
        def heartbeat():session.emit(p.STATUS,payload=session.network.status(),cancel=cancel)
        heartbeat()
        session.emit(p.UPDATE_BEGIN, frame.request, header, cancel)
        if modern:
            wait_ack(session.update_acks, ACK_BEGIN, 0, cancel, session.closed, deadline,timeout=ACK_BEGIN_TIMEOUT,heartbeat=heartbeat)
        else:
            cancel.wait(.15)  # old client needs time to create its TI variable
        chunk = CHUNK_SIZE if modern else LEGACY_CHUNK_SIZE
        next_log = 25
        for start in range(0, size, chunk):
            if cancel.is_set() or session.closed.is_set():
                raise TransferError("Update cancelled or USB disconnected.")
            part = raw[start:start+chunk]
            end = start + len(part)
            session.emit(p.UPDATE_DATA, frame.request, struct.pack("<H", start)+part, cancel)
            if modern:
                wait_ack(session.update_acks, ACK_CHUNK, end, cancel, session.closed, deadline)
            else:
                cancel.wait(LEGACY_PAUSE)
            pct = end * 100 // size
            if pct >= next_log:
                LOG.info("Calculator OTA %d%% (%d/%d bytes%s)", pct, end, size,
                         " acknowledged" if modern else " queued")
                next_log += 25
        if cancel.is_set() or session.closed.is_set():
            raise TransferError("Transfer interrupted before verification.")
        heartbeat()
        session.emit(p.UPDATE_PROGRESS,frame.request,b"Verifying complete program checksum...",cancel)
        session.emit(p.UPDATE_END, frame.request, cancel=cancel)
        heartbeat()
        if modern:
            wait_ack(session.update_acks, ACK_VERIFIED, size, cancel, session.closed, deadline,timeout=ACK_VERIFY_TIMEOUT,heartbeat=heartbeat)
            journal.phase("awaiting_install", "Calculator verified length, CRC and readback; waiting for archive/launch.")
            session.emit(p.UPDATE_READY, frame.request, cancel=cancel)
        else:
            journal.phase("sent_unconfirmed", "Legacy calculator; waiting for next running-version report.")
    except TransferError as exc:
        journal.phase("transfer_failed", str(exc))
        raise
    except Exception:
        journal.phase("transfer_failed", "Pi-side transfer error.")
        raise
