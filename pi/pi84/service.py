"""USB session and background job dispatcher."""
import logging
import os
import queue
import threading
import time

import serial
from serial.tools import list_ports

from . import protocol as p
from . import camera, groq, update_assets

LOG = logging.getLogger("pi84.usb")


class Session:
    def __init__(self, config, network):
        self.cfg = config
        self.network = network
        self.decoder = p.Decoder()
        self.out = queue.Queue(maxsize=128)
        self.control = queue.SimpleQueue()
        self.io_thread = None
        self.closed = threading.Event()
        self.lock = threading.RLock()
        self.active = None
        self.worker = None
        self.history = []
        self.image = None
        self.handshake = False

    def emit(self, kind, request=0, payload=b"", cancel=None):
        if isinstance(payload, str):
            payload = groq.ascii_text(payload).encode("ascii")
        packet = p.encode(kind, request, payload)
        if threading.current_thread() is self.io_thread:
            self.control.put(packet)
            return
        while not self.closed.is_set() and not (cancel and cancel.is_set()):
            try:
                self.out.put(packet, timeout=0.1)
                return
            except queue.Full:
                continue

    def finish(self, request, cancel, error=None, preview=False):
        # Make the session ready for the next request before delivering terminal frame.
        with self.lock:
            if self.active and self.active[0] == request:
                self.active = None
        if cancel.is_set():
            return
        if error:
            self.emit(p.ERROR, request, error)
        elif preview:
            self.emit(p.PREVIEW_END, request)
        else:
            self.emit(p.DONE, request)

    def do_job(self, frame, cancel):
        error, is_preview = None, False
        try:
            if frame.kind == p.UPDATE_CHECK:
                result = update_assets.get_update(frame.payload)
                if result is None or result == "WAIT":
                    with self.lock:
                        self.active=None
                    self.emit(p.UPDATE_NONE,frame.request,b"WAIT" if result=="WAIT" else b"",cancel)
                    return
                header, raw = result
                self.emit(p.UPDATE_BEGIN,frame.request,header,cancel)
                for start in range(0,len(raw),p.MAX_PAYLOAD-2):
                    if cancel.is_set():return
                    self.emit(p.UPDATE_DATA,frame.request,start.to_bytes(2,"little")+raw[start:start+p.MAX_PAYLOAD-2],cancel)
                with self.lock:
                    self.active=None
                self.emit(p.UPDATE_END,frame.request,cancel=cancel)
                return
            elif frame.kind == p.CAPTURE:
                jpeg, preview = camera.capture(self.cfg, cancel)
                if cancel.is_set():
                    return
                with self.lock:
                    self.image = jpeg
                self.emit(p.PREVIEW_BEGIN, frame.request, bytes([camera.WIDTH, camera.HEIGHT]), cancel)
                for start in range(0, len(preview), p.MAX_PAYLOAD - 2):
                    # Include offset so the calculator rejects missing/reordered chunks.
                    payload = start.to_bytes(2, "little") + preview[start:start+p.MAX_PAYLOAD-2]
                    self.emit(p.PREVIEW_DATA, frame.request, payload, cancel)
                is_preview = True
            else:
                prompt = frame.payload.decode("ascii", errors="replace").strip()
                image = self.image if frame.kind == p.IMAGE_CHAT else None
                if frame.kind == p.IMAGE_CHAT and image is None:
                    raise groq.APIError("No photo is available. Capture one again.")
                if not prompt and image is None:
                    raise groq.APIError("Type a message first.")
                if not self.network.ready():
                    raise groq.APIError("AI is offline. Check setup and network.")
                parts = []
                pending = ""
                last_flush = time.monotonic()
                def flush():
                    nonlocal pending, last_flush
                    for i in range(0, len(pending), p.MAX_PAYLOAD):
                        self.emit(p.CHUNK, frame.request, pending[i:i+p.MAX_PAYLOAD], cancel)
                    pending = ""
                    last_flush = time.monotonic()
                try:
                    for delta in groq.stream(self.cfg.get("api_key"), self.cfg.get("model"),
                                             list(self.history), prompt, image, cancel):
                        if cancel.is_set():
                            return
                        parts.append(delta)
                        pending += delta
                        # Batch tiny tokens to avoid overloading the 48 MHz calculator.
                        if len(pending) >= 96 or time.monotonic()-last_flush >= 0.08 or len(parts) == 1:
                            flush()
                finally:
                    if pending and not cancel.is_set():
                        flush()
                if not cancel.is_set():
                    user = ("[Photo] " if image else "") + (prompt or "Describe this photo.")
                    self.history += [{"role": "user", "content": user},
                                     {"role": "assistant", "content": "".join(parts)}]
                    # Each image is sent once; only its textual summary stays in history.
                    self.history[:] = self.history[-12:]
                    if image:
                        self.image = None
        except (ValueError,OSError) as exc:
            if frame.kind == p.UPDATE_CHECK:
                error="Calculator update unavailable or invalid."
            else:
                LOG.exception("Job error")
                error="Internal Pi error. Check the service log."
        except (groq.APIError, camera.CameraError) as exc:
            error = str(exc)
        except Exception:
            LOG.exception("Unexpected job failure")
            error = "Internal Pi error. Check the service log."
        finally:
            if cancel.is_set() and frame.kind == p.CAPTURE:
                self.image = None
            if frame.kind != p.UPDATE_CHECK or error or cancel.is_set():
                self.finish(frame.request, cancel, error, is_preview)

    def handle(self, frame):
        if frame.kind == p.HELLO and frame.request == 0:
            if frame.payload != b"PI84/1":
                return
            self.handshake = True
            self.emit(p.STATUS, payload=self.network.status())
            return
        if not self.handshake or not frame.request:
            return
        if frame.kind == p.CANCEL:
            with self.lock:
                if self.active and self.active[0] == frame.request:
                    self.active[1].set()
            return
        with self.lock:
            if self.active:
                self.emit(p.ERROR, frame.request, "Previous request is still finishing. Try again.")
                return
            if frame.kind == p.NEW_CHAT:
                self.history.clear()
                self.image = None
                self.emit(p.DONE, frame.request)
            elif frame.kind == p.SETUP:
                self.network.request_setup()
                self.emit(p.DONE, frame.request)
            elif frame.kind == p.DISCARD:
                self.image = None
                self.emit(p.DONE, frame.request)
            elif frame.kind in (p.CHAT, p.CAPTURE, p.IMAGE_CHAT, p.UPDATE_CHECK):
                cancel = threading.Event()
                self.active = (frame.request, cancel)
                self.worker = threading.Thread(target=self.do_job, args=(frame, cancel), daemon=True)
                self.worker.start()
            else:
                self.emit(p.ERROR, frame.request, "Unknown command.")

    def run(self, port, shutdown):
        self.io_thread = threading.current_thread()
        try:
            while not shutdown.is_set():
                # Control replies are separate so the I/O thread cannot block on its own queue.
                for _ in range(8):
                    try:
                        port.write(self.control.get_nowait())
                    except queue.Empty:
                        break
                for _ in range(16):
                    try:
                        packet = self.out.get_nowait()
                    except queue.Empty:
                        break
                    port.write(packet)
                data = port.read(min(4096, max(1, port.in_waiting)))
                for frame in self.decoder.feed(data):
                    self.handle(frame)
        finally:
            self.closed.set()
            with self.lock:
                if self.active:
                    self.active[1].set()
            if self.worker:
                self.worker.join(timeout=0.3)


def find_port(config):
    override = config.get("serial_port")
    if override:
        return override if os.path.exists(override) else None
    # CE srldrvce CDC descriptor, not the regular TI Connect device descriptor.
    for port in sorted(list_ports.comports(), key=lambda x: x.device):
        if port.vid == 0x16C0 and port.pid == 0x05E1 and (
            not port.product or "TI-84" in port.product or "TI-83" in port.product
        ):
            return port.device
    return None


def usb_loop(config, network, shutdown):
    while not shutdown.is_set():
        path = find_port(config)
        if path is None:
            shutdown.wait(0.8)
            continue
        try:
            with serial.Serial(path, 115200, timeout=0.035, write_timeout=2,
                               exclusive=True) as port:
                LOG.info("Calculator serial port opened")
                Session(config, network).run(port, shutdown)
        except (serial.SerialException, OSError):
            LOG.info("Serial disconnected or unavailable")
            shutdown.wait(0.5)
