"""Isolated, executable first-party Python apps with a narrow host broker.

The parent never executes downloaded source. Every event runs in a new
unprivileged transient service; the only cross-boundary data is bounded JSON.
"""
import base64
import json
import os
import secrets
import selectors
import subprocess
import sys
import tempfile
import time
from . import native_store as n, official_apps, app_setup, music_remote

STATE_LIMIT=16384
OUTPUT_LIMIT=32768
REQUEST_LIMIT=32768
RUNNER=r"""
import json, sys
header=sys.stdin.buffer.readline(32769)
if len(header)>32768 or not header.endswith(b'\n'): raise ValueError('request')
req=json.loads(header)
source=sys.stdin.buffer.read(20971521)
if len(source)>20971520: raise ValueError('source')
ns={'__name__':'pi84_native_app'}
exec(compile(source.decode('utf-8'), '<official-native-app>', 'exec'),ns)
result=ns['handle'](req)
data=json.dumps(result,ensure_ascii=True,allow_nan=False,separators=(',',':')).encode('ascii')
if len(data)>32768: raise ValueError('response')
sys.stdout.buffer.write(data)
"""

def command(unit):
    properties=(
        "DynamicUser=yes","NoNewPrivileges=yes","ProtectSystem=strict","ProtectHome=yes",
        "PrivateNetwork=yes","PrivateDevices=yes","PrivateTmp=yes","ProtectProc=invisible",
        "ProcSubset=pid","ProtectKernelTunables=yes","ProtectKernelModules=yes",
        "ProtectKernelLogs=yes","ProtectControlGroups=yes","ProtectClock=yes",
        "RestrictNamespaces=yes","RestrictSUIDSGID=yes","RestrictRealtime=yes",
        "LockPersonality=yes","CapabilityBoundingSet=","RestrictAddressFamilies=AF_UNIX",
        # A hard inaccessible mount on /run causes status 226/NAMESPACE on
        # Pi Zero W. A private read-only tmpfs hides host sockets while allowing
        # systemd to construct its service mount namespace.
        "InaccessiblePaths=-/var/lib/pi84 -/opt -/etc/NetworkManager -/var/lib/NetworkManager",
        "TemporaryFileSystem=/tmp:rw,nosuid,nodev,noexec,size=8M /var/tmp:rw,nosuid,nodev,noexec,size=8M /run:ro,nosuid,nodev,noexec,size=1M",
        "MemoryMax=96M","TasksMax=8","RuntimeMaxSec=8s","TimeoutStopSec=2s",
        "KillMode=control-group","UMask=0077","WorkingDirectory=/",
    )
    return ["/usr/bin/systemd-run","--quiet","--wait","--pipe","--collect","--unit="+unit,
            *["--property="+v for v in properties],
            "/usr/bin/python3","-I","-B","-c",RUNNER]

def isolated(code,request):
    raw=n.canonical(request)
    if len(raw)>REQUEST_LIMIT or len(code)>n.MAX_PACKAGE:raise ValueError("Native request too large")
    unit="pi84-native-"+secrets.token_hex(8)+".service"
    # Stdin is an anonymous file: no source on command line, no host file paths
    # accessible to app. Bound stdout before buffering; kill entire unit on error.
    proc=None
    try:
        with tempfile.TemporaryFile() as f:
            f.write(raw+b"\n");f.write(code);f.seek(0)
            proc=subprocess.Popen(command(unit),stdin=f,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
            output=bytearray();deadline=time.monotonic()+12
            with selectors.DefaultSelector() as select:
                select.register(proc.stdout,selectors.EVENT_READ)
                while True:
                    remaining=deadline-time.monotonic()
                    if remaining<=0 or not select.select(remaining):raise TimeoutError("Native worker timed out")
                    chunk=os.read(proc.stdout.fileno(),4096)
                    if not chunk:break
                    output.extend(chunk)
                    if len(output)>OUTPUT_LIMIT:raise ValueError("Native app output too large")
            if proc.wait(timeout=max(.1,deadline-time.monotonic())):raise ValueError("Native sandbox failed")
            return n.parse(output)
    except (OSError,ValueError,subprocess.SubprocessError):
        if proc is not None:
            try:subprocess.run(["/usr/bin/systemctl","stop",unit],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=4)
            except (OSError,subprocess.SubprocessError):pass
            if proc.poll() is None:proc.kill()
            proc.wait(timeout=2)
        raise ValueError("Native app unavailable or exceeded sandbox limits") from None
    finally:
        if proc is not None and proc.stdout is not None:proc.stdout.close()

def clean_track(t):
    # No MAC, DBus path, or phone identification crosses into the native app.
    return {k:t.get(k) for k in ("title","artist","album","status","position","duration")}

def media(root,op):
    try:
        cfg=app_setup.read(root,"phone")
        if not cfg or not music_remote.MAC.fullmatch(cfg.get("address","")):
            return {"error":"Select a paired phone in Bluetooth settings.","clear":True}
        address=cfg["address"]
        if op=="artwork":
            t=music_remote.operate(address,"refresh")
            art=music_remote.artwork(t)
            fresh=music_remote.operate(address,"refresh")
            result={"track":clean_track(fresh)}
            if (t.get("artist"),t.get("album"))==(fresh.get("artist"),fresh.get("album")):
                result["art"]=base64.b64encode(art).decode("ascii")
            else:result["warning"]="Track changed; request artwork again."
            return result
        if op!="refresh":music_remote.operate(address,op)
        return {"track":clean_track(music_remote.operate(address,"refresh"))}
    except music_remote.MusicError as exc:
        return {"error":str(exc),"clear":op in ("refresh","connect")}
    except (OSError,ValueError,TypeError):
        return {"error":"Paired phone media unavailable. Check Bluetooth settings.","clear":op in ("refresh","connect")}

def validate_view(v):
    if type(v) is not dict or not {"title","body","buttons"}<=set(v) or set(v)-{"title","body","buttons","entry","nested","media","poll","art"}:
        raise ValueError("Invalid native screen")
    for key,length in (("title",40),("body",440)):
        if type(v[key]) is not str or len(v[key])>length or any(ord(x)<32 and x!="\n" for x in v[key]):
            raise ValueError("Invalid native screen text")
    buttons=v["buttons"]
    if type(buttons) is not list or len(buttons)>8:raise ValueError("Invalid native buttons")
    for b in buttons:
        if type(b) is not str or not 1<=len(b)<=40 or any(ord(x)<32 for x in b):raise ValueError("Invalid native button")
    for k in ("entry","nested","media","poll"):
        if k in v and type(v[k]) is not bool:raise ValueError("Invalid native flag")
    if v.get("poll") and not v.get("media") or v.get("media") and v.get("nested"):raise ValueError("Invalid native screen mode")
    art=None
    if "art" in v:
        if not v.get("media") or type(v["art"]) is not str or len(v["art"])!=5464:raise ValueError("Invalid native artwork")
        art=base64.b64decode(v["art"],validate=True)
        if len(art)!=4096 or any(x<16 or x>231 for x in art):raise ValueError("Invalid native artwork")
    return v,art

class NativeApp(official_apps.Official):
    def __init__(self,row,root,repo,code):
        self.id=row["id"];self.name=row["name"];self.root=root;self.repo=repo
        self.code=code;self.permissions=set(row["permissions"])
        self.pending=self.confirm=self.result=self.list_kind=None
        self.state={};self.art=None;self.art_sent=None;self.screen={}
        self._event("open")
    @property
    def nested(self):return bool(self.screen.get("nested"))
    @property
    def now_playing(self):return bool(self.screen.get("media"))
    @property
    def can_poll(self):return self.now_playing and bool(self.screen.get("poll"))
    def view(self):
        v=self.screen
        return (v["title"],v["body"],v["buttons"],v.get("entry",False))
    def select(self,i):
        if not 0<=i<len(self.screen["buttons"]):raise ValueError("Invalid native choice")
        self._event("select",index=i)
    def input(self,value):
        if not self.screen.get("entry") or len(value)>180:raise ValueError("Invalid native input")
        self._event("input",text=value)
    def back(self):
        self._event("back");return True
    def refresh(self):
        if self.can_poll:self._event("poll")
    def _broker(self,op,origin):
        if type(op) is not str:raise ValueError("Invalid broker call")
        if op.startswith("media.") and "paired-phone-media" in self.permissions:
            action=op[6:]
            if action=="refresh":return media(self.root,action)
            if origin!="select":raise ValueError("Media actions require a selection")
            if action in ("play","pause","next","previous","connect"):return media(self.root,action)
            if action=="artwork" and "optional-artwork" in self.permissions and self.nested:
                return media(self.root,action)
        raise ValueError("Native capability not allowed")
    def _event(self,event,**args):
        try:
            request={"event":event,"state":self.state,**args}
            response=isolated(self.code,request)
            # At most one broker operation per user event, never replay a command.
            if type(response) is dict and set(response)=={"state","call"}:
                state=response["state"]
                if type(state) is not dict or len(n.canonical(state))>STATE_LIMIT:raise ValueError("Native state too large")
                result=self._broker(response["call"],event)
                response=isolated(self.code,{"event":"result","state":state,"result":result})
            if type(response) is not dict or set(response)!={"state","view"}:raise ValueError("Invalid native response")
            state=response["state"]
            if type(state) is not dict or len(n.canonical(state))>STATE_LIMIT:raise ValueError("Native state too large")
            view,art=validate_view(response["view"])
            self.state=state;self.screen=view;self.art=art
        except Exception:
            # No untrusted exception text, fallback to unsandboxed execution,
            # or automatic retry after an operation which may have succeeded.
            self.screen={"title":self.name,"body":"Native app could not complete the request. Reopen it; check Pi84 setup.","buttons":[]}
            self.art=None
