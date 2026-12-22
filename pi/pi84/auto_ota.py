"""Background signed-update scheduling. Stable bootstrap remains the trust root."""
import contextlib
import logging
import os
import secrets
import threading
import time
from . import calc_ota, protocol as p, remote_update, system_info

LOG = logging.getLogger("pi84.auto_ota")
INTERVAL = 15 * 60
RETRY = 60
# The existing bootstrap expires a staged apply ticket after 90 seconds.
TICKET_LIFE = 60
CHALLENGE_LIFE = 4
QUERY_INTERVAL = 5
DISCONNECTED_IDLE = 15
# Outlast the stable bootstrap's full 90-second ticket validity even
# if activation is delayed; never admit fresh work with a live apply ticket.
RESTART_DEADLINE = 100
MIN_IDLE_VERSION = 0x406


class AutomaticOTA:
    """One scheduler per USB supervisor; never writes the active runtime symlink.

    All bridge operations share a lease. Checks execute on a worker, not the USB
    I/O thread. Only the USB supervisor can authorize an automatic apply; it
    requires a fresh matching reservation from the calculator or a long enough
    disconnected interval. Old calculator clients fail closed.
    """
    def __init__(self, cfg, network, shutdown, *, clock=time.monotonic, enabled=None):
        self.cfg, self.network, self.shutdown = cfg, network, shutdown
        self.clock = clock
        self.enabled = bool(os.environ.get("PI84_OTA_BRIDGE")) if enabled is None else enabled
        self.lock = threading.Lock()
        self.manual_waiting = threading.Event()
        self.worker = None
        self.next_check = 0
        self.online = False
        self.ticket = None
        self.ticket_at = 0
        self.wait_idle = False
        self.challenge = None
        self.next_query = 0
        self.no_serial_since = None
        self.retired = []
        self.restarting = False
        self.restart_deadline = 0
        self.state = None
        self.last_check = None
        self.status_path = cfg.path.parent / "automatic-ota.json"
        self.pending_path = cfg.path.parent / "ota-pending.json"
        self.journal_path = cfg.path.parent / "calculator-ota.json"
        self.status("waiting_wifi" if self.enabled else "bootstrap_required")

    def status(self, state, detail=""):
        if (state, detail) == self.state:
            return
        self.state = (state, detail)
        LOG.info("Automatic OTA: %s%s", state, ": "+detail if detail else "")
        try:
            calc_ota.atomic_json(self.status_path, {"state":state, "detail":detail,
                "last_check":self.last_check, "interval_seconds":INTERVAL,
                "retry_seconds":RETRY, "updated_at":time.time()})
        except OSError:
            LOG.warning("Could not save automatic OTA status")

    def activity(self):
        """Advisory status; zero means no known write/activation in progress.
        It is NOT proof that the device is safe to electrically disconnect.
        """
        if self.restarting or self.pending_path.exists():
            return 2
        if remote_update.outstanding() or (self.state and self.state[0] in ("checking", "manual_check")):
            return 1
        return 0

    @contextlib.contextmanager
    def power_guard(self):
        # Share the staging/apply lease. A software power request must not
        # interrupt writing the staged runtime or race activation.
        if not self.lock.acquire(blocking=False):
            raise system_info.PowerError("Update in progress. Do not power off.")
        try:
            if self.restarting or self.pending_path.exists() or self.manual_waiting.is_set() or remote_update.outstanding():
                raise system_info.PowerError("Update in progress. Do not power off.")
            yield
        finally:
            self.lock.release()

    def available(self):
        return self.network.ota_available() and not self.pending_path.exists() and not self.shutdown.is_set()

    def retire(self, session):
        # A disconnected request can still be unwinding its provider call or
        # finishing a database write. Never restart until it has really exited.
        self.retired = [s for s in self.retired if s.worker and s.worker.is_alive()]
        if session.worker and session.worker.is_alive():
            self.retired.append(session)

    def restart_safe(self):
        self.retired = [s for s in self.retired if s.worker and s.worker.is_alive()]
        return not self.retired and self.available() and self.network.ota_restart_safe() and not system_info.power_pending()

    def linked_idle(self, session, drained=True):
        # Worker may have cleared active before enqueueing its final packet.
        return (session.handshake and session.reported_slot is not None
                and session.reported_slot[1] >= MIN_IDLE_VERSION
                and session.active is None and (session.worker is None or not session.worker.is_alive())
                and session.image is None and session.live is None and getattr(session,'ssh',None) is None
                and (not drained or (session.out.empty() and session.control.empty()))
                and self.clock() >= session.restart_until and not session.closed.is_set())

    def disconnected_idle(self, now):
        if self.no_serial_since is None or now-self.no_serial_since < DISCONNECTED_IDLE:
            return False
        # Avoid the short CDC gap while the standalone updater is committing.
        journal = calc_ota.read_json(self.journal_path, {})
        attempt = journal.get("attempt", {}) if isinstance(journal,dict) else {}
        if isinstance(attempt,dict) and attempt.get("state") in ("transferring","awaiting_install","sent_unconfirmed"):
            at = attempt.get("time")
            if isinstance(at,(int,float)) and time.time()-at < 90:
                return False
        return True

    @contextlib.contextmanager
    def manual(self, cancel, progress):
        """Manual Check/Rollback gets exclusive ownership through apply/ACK."""
        self.manual_waiting.set()
        acquired = False
        next_progress = 0
        try:
            while not cancel.is_set() and not self.shutdown.is_set():
                if self.lock.acquire(timeout=.2):
                    acquired = True
                    break
                if self.clock() >= next_progress:
                    progress()
                    next_progress = self.clock()+4
                if cancel.wait(.2):
                    break
            if not acquired:
                raise calc_ota.TransferError("Update request cancelled.")
            if self.restarting or system_info.power_pending():
                raise calc_ota.TransferError("Pi restarting or shutting down. Please wait.")
            # A new bridge check invalidates the prior staged token.
            self.ticket = self.challenge = None
            self.wait_idle = False
            self.status("manual_check")
            yield
        finally:
            if acquired:
                self.next_check = self.clock()+RETRY
                if not self.restarting:
                    self.status("scheduled", "Manual request finished")
                self.lock.release()
            self.manual_waiting.clear()

    def manual_restart(self):
        # Called only inside the manual lease, after the matching restart ACK.
        self.restarting = True
        self.restart_deadline = self.clock()+RESTART_DEADLINE
        self.status("restarting", "Manual update or rollback")

    def _check(self):
        with self.lock:
            if self.restarting or self.manual_waiting.is_set() or system_info.power_pending() or not self.available():
                return
            self.last_check = time.time()
            self.status("checking", "Checking signed GitHub release")
            try:
                state, ticket = remote_update.check(self.shutdown, lambda:None)
            except Exception as exc:
                LOG.warning("Automatic GitHub check failed: %s",type(exc).__name__)
                state,ticket = "error",None
            now = self.clock()
            self.next_check = now + (INTERVAL if state in ("ready","current","blocked","disabled","bootstrap_required") else RETRY)
            if state == "ready" and ticket:
                self.ticket, self.ticket_at = ticket, now
                self.wait_idle = False
                self.status("waiting_idle","Verified signed release; waiting for a safe restart")
            else:
                self.ticket = None
                self.status(state, "Next check scheduled" if state in ("current","blocked","disabled") else "Will retry")

    def _apply(self, session):
        """Under bridge lease, after the final safety check, hand off once."""
        try:
            remote_update.apply(self.ticket)
        except OSError:
            self.ticket = self.challenge = None
            self.wait_idle = False
            self.next_check = self.clock()+RETRY
            self.status("error","Could not request activation; will retry")
            return False
        self.ticket = self.challenge = None
        self.restarting = True
        self.restart_deadline = self.clock()+RESTART_DEADLINE
        if session is not None:
            # Refuse new jobs even if the bootstrap takes time to stop the backend.
            session.restart_until = self.restart_deadline
        self.status("restarting","Signed release activation requested")
        return True

    def acknowledge(self, session, raw):
        # Called in the session I/O thread. Never accept stale or unsolicited
        # responses, including an ACK from a preceding session.
        if not self.lock.acquire(blocking=False):
            return
        try:
            now = self.clock()
            challenge = self.challenge
            if (not challenge or challenge[0] is not session or challenge[1] != raw
                    or now >= challenge[2] or not self.restart_safe()
                    or not self.linked_idle(session,drained=False) or self.manual_waiting.is_set()
                    or self.restarting):
                return
            self.challenge = None
            if raw[0] == 0 and self.wait_idle:
                # Staging ticket expired while busy. Renew only after idle.
                self.wait_idle = False
                self.next_check = now
            elif (raw[0] == 1 and self.ticket and now-self.ticket_at < TICKET_LIFE):
                self._apply(session)
        finally:
            self.lock.release()

    def tick(self, session=None):
        """Nonblocking; called by the USB supervisor after processing input."""
        if not self.enabled or self.shutdown.is_set():
            return False
        now = self.clock()
        if session is None:
            if self.no_serial_since is None:
                self.no_serial_since = now
        else:
            self.no_serial_since = None
        if self.restarting and now < self.restart_deadline:
            return True
        if not self.lock.acquire(blocking=False):
            return False
        try:
            if self.restarting:
                self.restarting = False
                self.next_check = now+RETRY
                self.status("error","Restart did not complete; will retry")
            online = self.network.ota_available()
            if online and not self.online:
                if self.ticket:self.status("waiting_idle","Verified signed release; waiting for a safe restart")
                else:self.next_check = now
            self.online = online
            if not self.available():
                if not online:
                    self.status("waiting_wifi")
                elif self.pending_path.exists():
                    self.status("waiting_probation")
                return False
            if self.manual_waiting.is_set() or system_info.power_pending():
                return False
            if self.ticket and now-self.ticket_at >= TICKET_LIFE:
                self.ticket = self.challenge = None
                self.wait_idle = True
                self.status("waiting_idle","Staged ticket expired; will renew when idle")
            if self.challenge and (self.challenge[0] is not session or now >= self.challenge[2]):
                self.challenge = None
            # Initial check is independent of calculator activity. After a
            # staged ticket expires, renew at the normal interval or on fresh idle.
            if not self.ticket and now >= self.next_check:
                if not self.worker or not self.worker.is_alive():
                    self.wait_idle=False
                    self.worker = threading.Thread(target=self._check,name="automatic-ota",daemon=True)
                    self.worker.start()
                return False
            if not (self.ticket or self.wait_idle) or not self.restart_safe():
                return False
            if session is None:
                if self.disconnected_idle(now):
                    if self.ticket:
                        return self._apply(None)
                    self.wait_idle = False
                    self.next_check = now
                return False
            if self.linked_idle(session) and not self.challenge and now >= self.next_query:
                raw = bytes((1 if self.ticket else 0,)) + secrets.token_bytes(4)
                self.challenge = (session, raw, now+CHALLENGE_LIFE)
                self.next_query = now+QUERY_INTERVAL
                session.emit(p.RESTART_QUERY,payload=raw)
            return False
        finally:
            self.lock.release()
