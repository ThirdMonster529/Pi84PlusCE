"""USB session and background job dispatcher."""
import logging
import contextlib
import os
import queue
import threading
import time
import struct
import subprocess
import sqlite3
from pathlib import Path

import serial
from serial.tools import list_ports

from . import appearance, auto_ota, recovery
from . import protocol as p
from . import camera, groq, update_assets, preferences, calc_ota, remote_update, system_info, providers, tools_panel, terminal as ssh_terminal
from . import __version__
from .release_format import version_number
from .history import History, LIST_SIZE

LOG = logging.getLogger("pi84.usb")


class Session:
    def __init__(self, config, network, automatic=None):
        self.automatic = automatic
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
        self.store = None
        self.chat = None
        self.live = None
        self.live_at = 0
        self.ssh = None
        self.modern = False
        self.ota_journal = calc_ota.Journal(config.path.parent / "calculator-ota.json")
        self.update_acks = queue.Queue(maxsize=8)
        self.update_request = None
        self.restart_until = 0
        self.reported_slot = None
        self.update_activity_sent = None
        self.next_activity_check = 0

    def notify_update_activity(self):
        # Old calculator programs use the existing protocol unchanged.
        if not self.automatic or not self.reported_slot or self.reported_slot[1] < 0x408:
            return
        now = time.monotonic()
        if now < self.next_activity_check:
            return
        self.next_activity_check = now + .5
        activity = self.automatic.activity()
        if activity != self.update_activity_sent:
            self.emit(p.UPDATE_ACTIVITY, payload=bytes((activity,)))
            self.update_activity_sent = activity

    def ensure_history(self):
        if self.store is None:
            self.store = History(self.cfg.path.parent / "conversations.sqlite3")
        if self.chat is None:
            self.chat = self.store.current()
        self.modern = True

    def close_live(self):
        if self.live is not None:
            self.live.close()
            self.live = None

    def close_terminal(self):
        if self.ssh is not None:
            self.ssh.close()
            self.ssh=None

    def prefs(self, request=0):
        self.emit(p.PREF_STATE, request, preferences.encode(self.cfg))
        self.emit(p.PROVIDER_STATE,request,providers.preference_state(self.cfg))

    def usage(self, request=0, cancel=None):
        if self.store is None:
            return
        minute, day, last, retry = self.store.usage(providers.profile(self.cfg).usage_key)
        numbers = (*minute[:2], *day[:2], *last[:2])
        self.emit(p.USAGE_STATE, request, struct.pack("<6IBI", *(min(0xffffffff, n) for n in numbers),
                                                      (1 if last[2] else 0) | (2 if minute[2] and day[2] else 0),retry),cancel)
        self.emit(p.QUOTA_STATE,request,struct.pack("<5I",*(0xffffffff if n is None else min(n,0xfffffffe)
                  for n in self.store.quota(providers.profile(self.cfg).usage_key))),cancel)

    def send_page(self, request, page, cancel):
        rows, more = self.store.page(self.chat, page)
        self.emit(p.PAGE_BEGIN, request, struct.pack("<IHB", self.chat,page,more),cancel)
        self.emit(p.CHAT_TITLE,request,self.store.title(self.chat),cancel)
        for mid,role,photo,body in rows:
            self.emit(p.MESSAGE_BEGIN, request, struct.pack("<IBB",mid,role,photo),cancel)
            for start in range(0,len(body),p.MAX_PAYLOAD):
                self.emit(p.MESSAGE_DATA,request,body[start:start+p.MAX_PAYLOAD],cancel)
            self.emit(p.MESSAGE_END,request,cancel=cancel)

    def send_preview(self, request, preview, cancel, fast=False):
        w,h=(camera.FAST_WIDTH,camera.FAST_HEIGHT) if fast else (camera.WIDTH,camera.HEIGHT)
        if len(preview)!=w*h:
            raise camera.CameraError("Invalid preview size.")
        self.emit(p.PREVIEW_BEGIN,request,bytes([w,h]),cancel)
        for start in range(0,len(preview),p.MAX_PAYLOAD-2):
            self.emit(p.PREVIEW_DATA,request,start.to_bytes(2,"little")+preview[start:start+p.MAX_PAYLOAD-2],cancel)

    def management(self, frame, cancel):
        kind, raw, req = frame.kind, frame.payload, frame.request
        self.ensure_history()
        if kind == p.PREF_SET:
            if len(raw)==5 and raw[0]==2 and preferences.encode(self.cfg)[0]==2:
                settings=preferences.decode(bytes([0,max(1,raw[1])])+raw[2:])
                settings.pop("model")
            else:
                settings = preferences.decode(raw)
                if self.image is not None and settings["model"] != preferences.QWEN:
                    raise groq.APIError("Discard attached photo before switching models.")
                settings["provider"]="groq"
            self.close_live()
            self.cfg.update(**settings)
            notify=getattr(self.network,"settings_changed",None)
            if notify:notify()
            self.prefs(req)
            self.usage(req)
        elif kind in (p.CHAT_LIST, p.CHAT_MOVE):
            if kind == p.CHAT_MOVE:
                if len(raw)!=9 or raw[8] not in (0,1):
                    raise ValueError("Invalid conversation move.")
                chat,index,commit=struct.unpack("<IIB",raw)
                rows,more=self.store.move(chat,index,bool(commit))
                page=index//LIST_SIZE
            else:
                if len(raw)!=2: raise ValueError("Invalid page.")
                page=struct.unpack("<H",raw)[0]
                rows,more=self.store.list(page)
            self.emit(p.LIST_BEGIN,req,struct.pack("<HB",page,more),cancel)
            for chat,title,count in rows:
                self.emit(p.LIST_ROW,req,struct.pack("<II",chat,count)+groq.ascii_text(title).encode("ascii"),cancel)
        elif kind in (p.CHAT_CURRENT,p.CHAT_OPEN,p.CHAT_PAGE,p.NEW_CHAT):
            page=0
            if kind == p.CHAT_OPEN:
                if len(raw)!=4: raise ValueError("Invalid conversation ID.")
                chat=struct.unpack("<I",raw)[0]
                self.store.select(chat)
                self.chat=chat
            elif kind == p.NEW_CHAT:
                self.chat=self.store.new()
            elif kind == p.CHAT_PAGE:
                if len(raw)!=2: raise ValueError("Invalid page.")
                page=struct.unpack("<H",raw)[0]
            elif raw:
                raise ValueError("Unexpected payload.")
            self.image=None
            self.close_live()
            self.send_page(req,page,cancel)
            self.usage(req)
        elif kind in (p.CHAT_RENAME,p.CHAT_DELETE):
            if len(raw)<4: raise ValueError("Invalid conversation ID.")
            chat=struct.unpack_from("<I",raw)[0]
            if kind == p.CHAT_RENAME:
                self.store.rename(chat,raw[4:].decode("ascii","replace"))
            else:
                if len(raw)!=4: raise ValueError("Invalid delete.")
                self.store.delete(chat)
                if self.chat==chat:
                    self.chat=self.store.current()
            self.image=None
        elif kind == p.USAGE_GET:
            self.usage(req)
        else:
            raise ValueError("Invalid management command.")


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

    def do_update(self, frame, cancel):
        """Legacy clients are supported, but only negotiated clients ACK each write."""
        req=frame.request
        try:
            single = len(frame.payload)>=6 and frame.payload[5] in (17,19,29,33,35)
            if single:
                if update_assets.PENDING.exists():
                    self.emit(p.UPDATE_NONE,req,b"WAIT",cancel);return
                result = recovery.offer(frame.payload,Path(__file__).resolve().parents[1])
                if isinstance(result,bytes):
                    self.emit(p.UPDATE_NONE,req,result,cancel);return
            else:
                result = update_assets.get_update(frame.payload)
                # Legacy receivers cannot handle a larger image. Old programs
                # stay usable while the owner installs the new updater.
                if result and result!="WAIT" and (version_number(__version__)>=0x600 or len(result[1])>48000):
                    # Old automatic probes must not misinterpret migration
                    # guidance as an update offer. Explicit updater requests
                    # receive the user-facing one-time installation message.
                    flags=frame.payload[5] if len(frame.payload)==6 else 1
                    reported=struct.unpack_from("<BI",frame.payload)
                    detail=b"" if flags&4 or (not flags&2 and self.reported_slot==reported) else b"Install new P84UPD for v0.6.0."
                    self.emit(p.UPDATE_NONE,req,detail,cancel);return
            slot, running = struct.unpack_from("<BI",frame.payload)
            modern = len(frame.payload)>=6
            manual = modern and bool(frame.payload[5]&2) and frame.payload[5]!=35
            probe = modern and bool(frame.payload[5]&4)
            if not modern:
                self.ota_journal.running(slot,running)
            LOG.info("Calculator update check: slot %s, running %s, Pi %s%s",
                     "AB"[slot],calc_ota.version_text(running),__version__," (manual)" if manual else "")
            if result == "WAIT":
                self.emit(p.UPDATE_NONE,req,b"WAIT",cancel)
            elif probe:
                # Only the new consent-capable probe gets an offer. Older
                # 0.4.2/0.4.3 chat apps auto-launch on UPDATER; return an empty
                # response instead so they stay usable as rollback slots.
                offer=b"OFFER"+result[0][1:5] if result is not None and frame.payload[5] in (13,29) else b""
                self.emit(p.UPDATE_NONE,req,offer,cancel)
            elif (not manual and modern and running<0x402 and
                  self.reported_slot==(slot,running)):
                # Pre-standalone chat versions that report their running slot
                # also auto-transfer. Suppress those automatic requests, but
                # still support a dedicated helper (which sends no report)
                # and all explicit/manual requests.
                self.emit(p.UPDATE_NONE,req,b"",cancel)
            elif manual and update_assets.PENDING.exists():
                self.emit(p.UPDATE_NONE,req,b"WAIT",cancel)
            elif manual:
                progress=lambda:self.emit(p.UPDATE_PROGRESS,req,b"Checking signed GitHub release...",cancel)
                lease=self.automatic.manual(cancel,progress) if self.automatic else contextlib.nullcontext()
                with lease:
                    state,ticket=remote_update.check(cancel,progress)
                    if state=="ready":
                        self.emit(p.UPDATE_PROGRESS,req,b"Pi update verified. Restarting...",cancel)
                        self.emit(p.UPDATE_NONE,req,b"RESTART",cancel)
                        calc_ota.wait_ack(self.update_acks,calc_ota.ACK_RESTART,0,cancel,self.closed,time.monotonic()+15)
                        remote_update.apply(ticket)
                        self.restart_until=time.monotonic()+70
                        if self.automatic:self.automatic.manual_restart()
                        return
                if result is not None:
                    # Manual checks may skip intermediate calculator releases;
                    # if no newer Pi release can be applied, use local signed assets.
                    header,raw=result
                    calc_ota.send_program(self,frame,cancel,header,raw,modern)
                else:
                    messages={"bootstrap_required":"Install new Pi bootstrap first.",
                              "current":"Pi and calculator are up to date.",
                              "disabled":"GitHub OTA not configured. Local app current.",
                              "offline":"No Wi-Fi for GitHub check.",
                              "error":"GitHub check failed. See Pi log.",
                              "busy":"Pi startup verification in progress.",
                              "blocked":"Last release failed probation. Publish a newer signed release."}
                    self.emit(p.UPDATE_NONE,req,messages[state],cancel)
            elif result is not None:
                header,raw=result
                calc_ota.send_program(self,frame,cancel,header,raw,modern)
            else:
                self.emit(p.UPDATE_NONE,req,b"",cancel)
        except calc_ota.TransferError as exc:
            LOG.warning("Calculator OTA stopped: %s",exc)
            if not cancel.is_set() and not self.closed.is_set():
                self.emit(p.ERROR,req,str(exc),cancel)
        except (ValueError,OSError,KeyError):
            LOG.exception("Calculator OTA unavailable")
            self.emit(p.ERROR,req,"Calculator update unavailable or invalid. See Pi log.",cancel)
        except Exception:
            LOG.exception("Unexpected calculator OTA failure")
            self.emit(p.ERROR,req,"Update failed. See Pi log.",cancel)
        finally:
            with self.lock:
                if self.active and self.active[0]==req:
                    self.active=None
                self.update_request=None

    def do_rollback(self, frame, cancel):
        req=frame.request
        try:
            if frame.payload:raise ValueError("Invalid rollback request.")
            progress=lambda:self.emit(p.UPDATE_PROGRESS,req,"Checking retained runtime...",cancel)
            lease=self.automatic.manual(cancel,progress) if self.automatic else contextlib.nullcontext()
            with lease:
                state,ticket=remote_update.check(cancel,progress,action="rollback")
                if state!="ready":
                    messages={"bootstrap_required":"Install v0.4.0 bootstrap once via SSH first.",
                              "unavailable":"No retained previous verified runtime.",
                              "busy":"Wait for update probation to finish."}
                    self.emit(p.UPDATE_NONE,req,messages.get(state,"Rollback unavailable."),cancel)
                    return
                self.emit(p.UPDATE_PROGRESS,req,"Previous runtime ready. Restarting...",cancel)
                self.emit(p.UPDATE_NONE,req,b"RESTART",cancel)
                calc_ota.wait_ack(self.update_acks,calc_ota.ACK_RESTART,0,cancel,self.closed,time.monotonic()+15)
                remote_update.apply(ticket)
                self.restart_until=time.monotonic()+70
                if self.automatic:self.automatic.manual_restart()
        except (ValueError,calc_ota.TransferError,OSError):
            self.emit(p.ERROR,req,"Rollback unavailable or cancelled.",cancel)
        finally:
            with self.lock:
                if self.active and self.active[0]==req:self.active=None
                self.update_request=None

    def do_job(self, frame, cancel):
        if frame.kind == p.ROLLBACK:
            self.do_rollback(frame,cancel)
            return
        if frame.kind == p.UPDATE_CHECK:
            self.do_update(frame,cancel)
            return
        error, is_preview = None, False
        terminal = None
        try:
            if frame.kind!=p.TERMINAL:self.close_terminal()
            if frame.kind in (p.PREF_SET,p.CHAT_LIST,p.CHAT_OPEN,p.CHAT_PAGE,p.CHAT_RENAME,p.CHAT_DELETE,p.CHAT_CURRENT,p.USAGE_GET,p.CHAT_MOVE) or (frame.kind==p.NEW_CHAT and self.modern):
                self.management(frame,cancel)
            elif frame.kind in (p.LOOK_GET, p.LOOK_SET):
                if frame.kind == p.LOOK_GET:
                    if frame.payload:
                        raise ValueError("Invalid appearance request.")
                    raw = appearance.load(self.cfg.path.parent, required=True)
                    self.emit(p.LOOK_STATE,frame.request,raw,cancel)
                else:
                    appearance.save(self.cfg.path.parent,frame.payload)
            elif frame.kind in (p.TOOL_LIST,p.TOOL_ACTION):
                self.ensure_history()
                if frame.kind==p.TOOL_LIST:tools_panel.panel(self,frame,cancel)
                else:is_preview=tools_panel.action(self,frame,cancel)
            elif frame.kind == p.SYSTEM_GET:
                if frame.payload not in (b"",b"\x01"):
                    raise ValueError("Invalid system information request.")
                data = system_info.snapshot(cancel)
                if data is not None:
                    self.emit(p.SYSTEM_STATE,frame.request,data,cancel)
                    if frame.payload:self.emit(p.SYSTEM_EXTRA,frame.request,system_info.extended(self.cfg.get("wlan")),cancel)
            elif frame.kind == p.TERMINAL:
                if not frame.payload:raise ValueError("Terminal action missing.")
                action,raw=frame.payload[0],frame.payload[1:]
                expected=None
                if action==5:  # v0.5.1: checked line submission
                    if not raw or raw[0]&~7:raise ValueError("Terminal input flags.")
                    expected,raw=raw[0],raw[1:]
                    action=1
                if action not in range(5) or (action!=1 and raw):raise ValueError("Terminal action.")
                if action==0:
                    self.close_terminal()
                    self.close_live()
                    self.ssh=ssh_terminal.Terminal(self.cfg.path.parent)
                if action==3:self.close_terminal()
                if self.ssh:
                    output=self.ssh.exchange(action,raw,cancel,expected=expected)
                    if not output[0]:self.close_terminal()
                else:output=bytes((0,ssh_terminal.SECRET))+b"SSH session closed."
                if self.reported_slot and self.reported_slot[1]>=0x501:
                    self.emit(p.TERMINAL_STATE,frame.request,output,cancel)
                else:  # v0.5.0 clients retain their original one-byte header.
                    self.emit(p.TERMINAL_TEXT,frame.request,output[:1]+output[2:],cancel)
            elif frame.kind == p.POWER:
                self.close_live()
                with self.automatic.power_guard() if self.automatic else contextlib.nullcontext():
                    system_info.schedule_power(frame.payload, self.cfg.path.parent, cancel)
            elif frame.kind == p.LIVE_STOP:
                self.close_live()
                self.image=None
            elif frame.kind == p.LIVE_FRAME:
                raw=frame.payload
                fast=zoom=False
                if raw in (b"",b"\x01"):
                    standalone=bool(raw)
                elif (len(raw)==3 and self.reported_slot and self.reported_slot[1]>=0x502
                      and all(x in (0,1) for x in raw)):
                    standalone,fast,zoom=map(bool,raw)
                else:
                    raise ValueError("Invalid viewfinder request.")
                if not standalone and not providers.profile(self.cfg).vision:
                    raise groq.APIError("Choose a vision model to use the camera.")
                if self.live is None:
                    self.live=camera.LiveCamera(self.cfg)
                preview=self.live.frame(cancel,fast,zoom) if len(raw)==3 else self.live.frame(cancel)
                self.live_at=time.monotonic()
                self.send_preview(frame.request,preview,cancel,fast=fast)
                terminal=p.LIVE_END
            elif frame.kind == p.SAVED_PHOTO:
                self.ensure_history()
                if len(frame.payload)!=4:raise ValueError("Invalid photo ID.")
                jpeg=self.store.photo(self.chat,struct.unpack("<I",frame.payload)[0])
                if jpeg is None:raise groq.APIError("Saved photo not found.")
                self.send_preview(frame.request,camera.preview(jpeg),cancel)
                is_preview=True
            elif frame.kind == p.CAPTURE:
                if frame.payload not in (b"",b"\x01"):raise ValueError("Invalid capture request.")
                if not frame.payload and ((self.modern and not providers.profile(self.cfg).vision) or (not self.modern and self.cfg.get("model")==preferences.GPT)):
                    raise groq.APIError("Choose a vision model to use the camera.")
                self.close_live()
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
                self.close_live()
                before=None
                payload=frame.payload
                image=self.image if frame.kind==p.IMAGE_CHAT else None
                if frame.kind==p.EDIT_CHAT:
                    self.ensure_history()
                    if len(payload)<4: raise ValueError("Invalid edit.")
                    before=struct.unpack_from("<I",payload)[0]
                    _,image=self.store.editable(self.chat,before)
                    payload=payload[4:]
                prompt=payload.decode("ascii",errors="replace").strip()
                if image is not None and ((self.modern and not providers.profile(self.cfg).vision) or (not self.modern and self.cfg.get("model")==preferences.GPT)):
                    raise groq.APIError("This photo requires a vision model. Switch models first.")
                if frame.kind == p.IMAGE_CHAT and image is None:
                    raise groq.APIError("No photo is available. Capture one again.")
                if not prompt and image is None:
                    raise groq.APIError("Type a message first.")
                if not self.network.ready():
                    raise groq.APIError("AI is offline. Check setup and network.")
                # Pin provider and config to this request; dashboard changes apply next turn.
                with self.cfg.lock:
                    settings=preferences.read(self.cfg)
                    profile=providers.profile(self.cfg)
                    cfg_values=self.cfg.snapshot()
                settings["instructions"]=str(cfg_values.get("instructions",""))[:480]
                model=profile.usage_key
                if self.modern:
                    context=(self.store.smart_context(self.chat,before,cfg_values.get("context_chars",4500))
                             if cfg_values.get("smart_context",True) else self.store.context(self.chat,before))
                else:context=list(self.history)
                if self.modern:
                    retry=self.store.usage(model)[3]
                    if retry:
                        raise groq.APIError(f"Rate limit: retry in {retry}s.")
                parts = []
                usage={}
                attempted=False
                pending = ""
                last_flush = time.monotonic()
                def flush():
                    nonlocal pending, last_flush
                    for i in range(0, len(pending), p.MAX_PAYLOAD):
                        self.emit(p.CHUNK, frame.request, pending[i:i+p.MAX_PAYLOAD], cancel)
                    pending = ""
                    last_flush = time.monotonic()
                try:
                    attempted=True
                    if self.modern:stream=providers.stream(profile,context,prompt,image,cancel,settings,usage)
                    else:stream=groq.stream(profile.key,profile.model,context,prompt,image,cancel)
                    for delta in stream:
                        if cancel.is_set():
                            return
                        parts.append(delta)
                        pending += delta
                        # Batch tiny tokens to avoid overloading the 48 MHz calculator.
                        if len(pending) >= 96 or time.monotonic()-last_flush >= 0.08 or len(parts) == 1:
                            flush()
                except groq.APIError as exc:
                    if self.modern and exc.retry:
                        self.store.retry(model,exc.retry)
                    raise
                finally:
                    if self.modern and attempted:
                        self.store.record(model,usage.get("input",groq.estimated_tokens(context,prompt,image,settings["instructions"])),
                                          usage.get("output",(sum(map(len,parts))+3)//4),usage.get("exact",False))
                        if usage.get("quota") is not None:self.store.record_quota(model,usage["quota"])
                        self.usage(frame.request,cancel)
                    if pending and not cancel.is_set():
                        flush()
                if not cancel.is_set():
                    user = ("[Photo] " if image else "") + (prompt or "Describe this photo.")
                    if self.modern:
                        self.chat=self.store.append(self.chat,prompt,"".join(parts),image,before,cfg_values.get("auto_titles",True))
                    self.history += [{"role": "user", "content": user},
                                     {"role": "assistant", "content": "".join(parts)}]
                    # Each image is sent once; only its textual summary stays in history.
                    self.history[:] = self.history[-12:]
                    if image:
                        self.image = None
        except ValueError as exc:
            error = ("App or tool request rejected. Refresh the screen and check Help & Setup." if frame.kind in (p.TOOL_LIST,p.TOOL_ACTION) else "Invalid calculator request or conversation.") if frame.kind!=p.UPDATE_CHECK else "Calculator update unavailable or invalid."
        except (OSError,sqlite3.Error) as exc:
            if frame.kind == p.UPDATE_CHECK:
                error="Calculator update unavailable or invalid."
            else:
                LOG.exception("Job error")
                error="Internal Pi error. Check the service log."
        except (groq.APIError, camera.CameraError, system_info.PowerError) as exc:
            error = str(exc)
        except Exception:
            LOG.exception("Unexpected job failure")
            error = "Internal Pi error. Check the service log."
        finally:
            if frame.kind==p.TERMINAL and (error or cancel.is_set() or self.closed.is_set()):self.close_terminal()
            if (frame.kind in (p.CAPTURE,p.LIVE_FRAME) and (cancel.is_set() or error)) or self.closed.is_set():
                self.close_live()
                self.image=None
            if terminal and not error and not cancel.is_set():
                with self.lock:
                    self.active=None
                self.emit(terminal,frame.request,cancel=cancel)
                return
            if frame.kind != p.UPDATE_CHECK or error or cancel.is_set():
                self.finish(frame.request, cancel, error, is_preview)

    def handle(self, frame):
        if frame.kind == p.HELLO and frame.request == 0:
            if frame.payload != b"PI84/1":
                return
            self.handshake = True
            self.emit(p.STATUS, payload=self.network.status())
            self.prefs()
            self.emit(p.UPDATE_CAPS,payload=b"\x01")
            self.emit(p.FEATURES,payload=b"\xff" if self.reported_slot and self.reported_slot[1]>=0x500 else b"\x7f")
            if self.reported_slot and self.reported_slot[1]>=0x502:self.emit(p.CAMERA_CAPS,payload=b"\x01")
            self.update_activity_sent = None
            self.next_activity_check = 0
            self.notify_update_activity()
            return
        if not self.handshake:
            return
        if frame.kind==p.RESTART_IDLE and frame.request==0:
            if self.automatic:self.automatic.acknowledge(self,frame.payload)
            return
        if frame.kind==p.UPDATE_REPORT and frame.request==0:
            try:
                report=calc_ota.decode_report(frame.payload)
                self.ota_journal.running(*report)
                self.reported_slot=report[:2]
                self.emit(p.UPDATE_REPORT_OK)
                if report[1]>=0x500:self.emit(p.FEATURES,payload=b"\xff")
                if report[1]>=0x502:self.emit(p.CAMERA_CAPS,payload=b"\x01")
                self.next_activity_check = 0
                self.notify_update_activity()
            except ValueError:
                LOG.warning("Invalid calculator update report ignored")
            return
        if not frame.request:
            return
        if frame.kind==p.UPDATE_ACK:
            with self.lock:
                if self.update_request==frame.request and self.active and self.active[0]==frame.request:
                    try:self.update_acks.put_nowait(frame.payload)
                    except queue.Full:self.active[1].set()
            return
        if frame.kind == p.CANCEL:
            with self.lock:
                if self.active and self.active[0] == frame.request:
                    self.active[1].set()
            return
        with self.lock:
            if time.monotonic()<self.restart_until or (self.automatic and self.automatic.restarting and time.monotonic()<self.automatic.restart_deadline):
                if frame.kind==p.UPDATE_CHECK:
                    self.emit(p.UPDATE_NONE,frame.request,b"WAIT")
                else:
                    self.emit(p.ERROR,frame.request,"Pi update restarting. Please wait.")
                return
            if system_info.power_pending():
                self.emit(p.ERROR, frame.request, "Pi power action already scheduled.")
                return
            if self.active:
                self.emit(p.ERROR, frame.request, "Previous request is still finishing. Try again.")
                return
            if self.ssh is not None and frame.kind!=p.TERMINAL:
                self.emit(p.ERROR,frame.request,"Close SSH terminal first.")
                return
            if frame.kind == p.NEW_CHAT and not self.modern:
                self.history.clear()
                self.image = None
                self.emit(p.DONE, frame.request)
            elif frame.kind == p.SETUP:
                self.network.request_setup()
                self.emit(p.DONE, frame.request)
            elif frame.kind == p.DISCARD:
                self.image = None
                self.emit(p.DONE, frame.request)
            elif frame.kind in (p.CHAT, p.CAPTURE, p.IMAGE_CHAT, p.UPDATE_CHECK,
                                p.PREF_SET,p.CHAT_LIST,p.CHAT_OPEN,p.CHAT_PAGE,p.CHAT_RENAME,
                                p.CHAT_DELETE,p.EDIT_CHAT,p.LIVE_FRAME,p.LIVE_STOP,p.CHAT_CURRENT,p.USAGE_GET,p.NEW_CHAT,p.SAVED_PHOTO,p.CHAT_MOVE,p.SYSTEM_GET,p.POWER,p.TOOL_LIST,p.TOOL_ACTION,p.ROLLBACK,p.LOOK_GET,p.LOOK_SET,p.TERMINAL):
                cancel = threading.Event()
                self.active = (frame.request, cancel)
                if frame.kind in (p.UPDATE_CHECK,p.ROLLBACK):
                    self.update_acks=queue.Queue(maxsize=8)
                    self.update_request=frame.request
                self.worker = threading.Thread(target=self.do_job, args=(frame, cancel), daemon=True)
                self.worker.start()
            else:
                self.emit(p.ERROR, frame.request, "Unknown command.")

    def run(self, port, shutdown):
        self.io_thread = threading.current_thread()
        try:
            while not shutdown.is_set():
                if self.ssh is not None and self.active is None and time.monotonic()-self.ssh.last_input>300:self.close_terminal()
                if self.live is not None and self.active is None and time.monotonic()-self.live_at>5:
                    self.close_live()
                # Control replies are separate so the I/O thread cannot block on its own queue.
                for _ in range(8):
                    try:
                        packet=self.control.get_nowait()
                        if port.write(packet)!=len(packet):raise OSError("Short USB write")
                    except queue.Empty:
                        break
                for _ in range(16):
                    try:
                        packet = self.out.get_nowait()
                    except queue.Empty:
                        break
                    if port.write(packet)!=len(packet):raise OSError("Short USB write")
                data = port.read(min(4096, max(1, port.in_waiting)))
                for frame in self.decoder.feed(data):
                    self.handle(frame)
                if self.automatic:
                    self.automatic.tick(self)
                    self.notify_update_activity()
        finally:
            self.closed.set()
            with self.lock:
                if self.active:
                    self.active[1].set()
            if self.worker:
                self.worker.join(timeout=0.3)
            if not self.worker or not self.worker.is_alive():
                self.close_live()
                self.close_terminal()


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
    native_seen=None
    native_candidate=None
    native_since=0
    from . import native_usb
    from pathlib import Path
    automatic=auto_ota.AutomaticOTA(config,network,shutdown)
    while not shutdown.is_set():
        path = find_port(config)
        if path is None:
            if automatic.tick():
                shutdown.wait(.5)
                continue
            if config.get("native_usb"):
                device=native_usb.native_device()
                if device is None:
                    native_seen=native_candidate=None
                elif device!=native_candidate:
                    native_candidate=device
                    native_since=time.monotonic()
                elif device!=native_seen and time.monotonic()-native_since>=3 and not update_assets.PENDING.exists():
                    journal=calc_ota.read_json(config.path.parent/"calculator-ota.json",{})
                    attempt=journal.get("attempt",{}) if isinstance(journal,dict) else {}
                    if isinstance(attempt,dict) and attempt.get("state") in ("transferring","awaiting_install","sent_unconfirmed") and isinstance(attempt.get("time"),(int,float)) and time.time()-attempt["time"]<90:
                        shutdown.wait(.8)
                        continue
                    native_seen=device
                    try:
                        native_usb.automatic(config,Path(__file__).resolve().parents[1])
                    except (RuntimeError,OSError,ValueError,subprocess.SubprocessError):
                        LOG.warning("Native USB sync stopped. Review with manual probe.")
            shutdown.wait(0.8)
            continue
        native_seen=native_candidate=None
        automatic.no_serial_since=None
        try:
            with serial.Serial(path, 115200, timeout=0.012, write_timeout=2,
                               exclusive=True) as port:
                LOG.info("Calculator serial port opened")
                session=Session(config, network, automatic)
                try:session.run(port, shutdown)
                finally:automatic.retire(session)
        except (serial.SerialException, OSError) as exc:
            LOG.info("Serial disconnected or unavailable: %s",type(exc).__name__)
            shutdown.wait(0.5)
