"""First-party app handlers supplied by the signed firmware, never app packages."""
import json
import re
import subprocess
import sys
import time
import tempfile
from pathlib import Path
from . import sdk2, app_broker, app_setup, mail_client, music_remote
from .phone_format import number, bmessage

ICONS={
 "weather":["00055000","05055050","00555500","55555555","00222200","02222220","22222222","00000000"],
 "messages":["03333330","36666663","36666663","36666663","36666663","03333330","03000000","00000000"],
 "contacts":["04444440","46666664","46644664","46644664","46666664","46444464","46666664","04444440"],
 "email":["03333330","36666663","33666633","36366363","36633663","36666663","03333330","00000000"],
 "chess":["00066000","00666600","06666000","06660000","00666000","00066000","06666660","66666666"],
 "music":["00033000","00033330","00033030","00033000","00333000","03333000","03330000","00000000"],
 "home":["00055000","00555500","05555550","55555555","05666650","05633650","05633650","05555550"],
}
ITEMS=tuple({"id":"official-"+id,"name":name,"version":1,"description":desc,"author":"Pi84","sdk":2,
             "icon":ICONS[id],"publisher":"pi84-official","allocation":sdk2.DEFAULT_BYTES,"permissions":perms,
             "source":"official","size":0,"original_id":"official-"+id}
            for id,name,desc,perms in (
                ("weather","Weather","Current conditions and forecast by city.",["weather"]),
                ("messages","Messages","Read recent phone messages and send texts over Bluetooth.",["paired-phone"]),
                ("contacts","Contacts","Browse your paired phone's contacts.",["paired-phone"]),
                ("email","Email","Read, compose and reply using configured mail.",["owner-email"]),
                ("chess","Online Chess","View and play ongoing Lichess games.",["owner-lichess"]),
                ("home","Smart Home","View and control configured Home Assistant switches.",["owner-home"]),
                ("music","Music Remote","Control paired phone music; optional online album art.",["paired-phone-media","optional-artwork"])))

def plain(x):
    return str(x).encode("ascii","replace").decode().replace("\r"," ").replace("\x00","")[:3000]

class AppError(ValueError):
    """Only authored user-facing errors; do not expose provider exceptions."""

def configured(root,name):
    try:value=app_setup.read(root,name)
    except (ValueError,OSError):raise AppError("Saved setup is invalid. Open Local dashboard and configure again.") from None
    if not value:
        raise AppError("Select a paired phone in Bluetooth settings." if name=="phone" else "Set up this app in Local dashboard > Official apps.")
    return value

def phone(root,op,**args):
    # Separate D-Bus session; input via stdin, not command line/logs. No implicit retry.
    if op!="devices":
        args["phone"]=configured(root,"phone")["address"]
    request=json.dumps({"operation":op,**args}).encode()
    import os
    env={k:v for k,v in os.environ.items() if k not in ("DBUS_SESSION_BUS_ADDRESS","PYTHONPATH","PYTHONHOME")}
    # CWD is the signed runtime (not a directory writable by apps).
    runtime=Path(__file__).resolve().parents[1]
    try:
        # ProtectHome is enabled for pi84.service; obexd needs a writable home/cache.
        # Never share it with other apps or preserve phone message contents there.
        with tempfile.TemporaryDirectory(prefix="pi84-obex-") as home:
            env.update(HOME=home,XDG_CACHE_HOME=home,XDG_CONFIG_HOME=home,XDG_DATA_HOME=home,TMPDIR="/tmp")
            p=subprocess.run(["/usr/bin/dbus-run-session","--",sys.executable,"-E","-B","-m","pi84.phone_helper"],cwd=runtime,input=request,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=48,env=env)
    except (OSError,subprocess.TimeoutExpired):raise AppError("Bluetooth unavailable or timed out. Check phone before retrying.") from None
    if p.returncode or len(p.stdout)>64000:raise AppError("Bluetooth operation failed. Check phone settings.")
    try:value=json.loads(p.stdout)
    except ValueError:raise AppError("Bluetooth response unavailable. Check your phone.") from None
    if "error" in value:raise AppError({"not-paired":"Selected phone is not paired. Open Bluetooth settings.","dependencies":"Install Bluetooth support (see Help).","failed":"Phone operation failed or result unknown. Check permissions and the phone."}.get(value["error"],"Bluetooth unavailable. Check permissions and the phone."))
    return value["result"]

def https_json(url,headers=None,method="GET",params=None):
    import requests
    with requests.Session() as s:
        s.trust_env=False
        with s.request(method,url,headers=headers,params=params,allow_redirects=False,stream=True,timeout=(3,6)) as r:
            if r.status_code==429:raise ValueError("Rate limited; wait at least a minute.")
            if not 200<=r.status_code<300:raise ValueError("Online request rejected. Verify setup and account.")
            raw=bytearray();start=time.monotonic()
            for part in r.iter_content(8192):
                raw.extend(part)
                if len(raw)>512000 or time.monotonic()-start>15:raise ValueError("Response too large")
            return json.loads(raw) if raw else {}

def home_request(root,entity=None,action=None):
    from urllib.parse import urlsplit
    c=configured(root,"home");u=urlsplit(c["url"])
    if u.scheme!="https" or not u.hostname or u.username or u.password or u.query or u.fragment or u.path not in ("","/"):raise ValueError("Use a trusted HTTPS Home Assistant origin")
    h={"Authorization":"Bearer "+c["token"]};base=c["url"].rstrip("/")
    allowed=c["entities"]
    if type(allowed) is not list or len(allowed)>20 or any(not re.fullmatch(r"(?:switch|light)\.[a-z0-9_]+",x) for x in allowed):raise ValueError("Invalid permitted entities")
    if action:
        if entity not in allowed or action not in ("turn_on","turn_off"):raise ValueError("Invalid device action")
        import requests
        with requests.Session() as s:
            s.trust_env=False
            r=s.post(base+"/api/services/"+entity.split(".")[0]+"/"+action,headers=h,json={"entity_id":entity},allow_redirects=False,timeout=(3,6),stream=True)
            try:
                if not 200<=r.status_code<300:raise ValueError("Home Assistant rejected action")
            finally:r.close()
        return "Request accepted; refresh to confirm state."
    states=https_json(base+"/api/states",h);lookup={x.get("entity_id"):x.get("state") for x in states if isinstance(x,dict)}
    return "\n".join(entity+": "+plain(lookup.get(entity,"unknown")) for entity in allowed)

def chess(root,op,game=None,move=None):
    c=configured(root,"chess");h={"Authorization":"Bearer "+c["token"]}
    if op=="games":
        games=https_json("https://lichess.org/api/account/playing",h).get("nowPlaying",[])[:20]
        return [{k:g.get(k) for k in ("gameId","fen","color","isMyTurn","opponent","lastMove")} for g in games]
    if not re.fullmatch("[A-Za-z0-9]{8}",game or "") or not re.fullmatch("[a-h][1-8][a-h][1-8][qrbn]?",move or ""):raise ValueError("Enter a UCI move such as e2e4")
    # Official Board API. The server checks turn, legality and account identity.
    return https_json("https://lichess.org/api/board/game/"+game+"/move/"+move,h,method="POST")

class Official:
    def __init__(self,row,root,repo):
        self.id=row["id"].removeprefix("official-");self.name=row["name"];self.root=Path(root);self.repo=repo
        self.pending=None;self.confirm=None;self.result=None;self.offset=0;self.recipient=None;self.choices=[];self.contact_offset=0;self.games=[];self.list_kind=None;self.list_rows=[];self.list_page=0;self.detail_row=None;self.compose={};self.native=True
    def view(self):
        if self.pending:return ("Enter "+self.pending,"Game ID and UCI move, e.g. abc12345 e2e4" if self.pending=="Play a move" else "",[],True)
        if self.confirm:return ("Confirm action",self.confirm[0],["Confirm","Cancel"],False)
        if self.list_kind:
            start=self.list_page*4
            rows=self.list_rows[start:start+4]
            buttons=[plain(r.get("label") or r.get("name") or r.get("subject") or r.get("sender") or "Entry")[:32] for r in rows]
            if self.list_page:buttons.append("Previous page")
            if start+4<len(self.list_rows):buttons.append("Next page")
            if not buttons:buttons=["Back"]
            return (self.name,"Select an entry. CLEAR returns to the menu.",buttons,False)
        if self.result is not None:
            buttons=["Back"]
            if self.detail_row and self.id in ("messages","email","contacts"):buttons.append("Reply" if self.id!="contacts" else "Text this contact")
            if self.offset+220<len(self.result):buttons.append("Next page")
            if self.offset:buttons.append("Previous page")
            return (self.name,self.result[self.offset:self.offset+220],buttons,False)
        opts={"weather":["Search city"],"messages":["Recent inbox","Read inbox entry","New message","Submitted texts"],"contacts":["Phone contacts","Read contact"],"email":["Inbox","Compose","Read by UID"],"home":["Refresh devices","Turn on","Turn off"],"chess":["Ongoing games","Play a move"],"bluetooth":["Paired phones","Select phone"]}
        hints={"messages":"Bluetooth messages via your paired phone.","contacts":"View contacts from your paired phone.","email":"Mail account setup is in Local dashboard.","bluetooth":"Select an already paired phone. Help explains pairing."}
        return (self.name,hints.get(self.id,"Official app. Open Help & Setup for instructions."),opts[self.id]+["Help & Setup"],False)
    def select(self,i):
        buttons=self.view()[2]
        if not 0<=i<len(buttons):raise ValueError("Invalid choice")
        choice=buttons[i]
        if self.confirm:
            _,op,args=self.confirm;self.confirm=None
            if choice=="Cancel":return
            if op=="send":
                try:phone(self.root,"send",to=args[0],text=args[1])
                except Exception:raise AppError("Send result unknown. Check your phone before retrying.") from None
                # Record only accepted submissions; cannot assert delivery.
                try:
                    with sdk2.storage_lock(self.root):
                        path,state=self.repo.state("official-messages")
                        history=state.get("sent",[])[-49:]
                        history.append({"to":args[0],"text":args[1]})
                        sdk2.atomic(path,json.dumps({"sent":history}).encode())
                    self.result="Submitted to phone. Delivery is not confirmed."
                except (OSError,ValueError):self.result="Submitted to phone; history could not be saved. Do not retry."
            elif op=="mail":self.result=mail_client.send(self.root,*args)
            elif op=="home":self.result=home_request(self.root,*args)
            elif op=="move":chess(self.root,"move",*args);self.result="Move accepted by Lichess. Refresh game."
            return
        if self.list_kind:
            count=len(self.list_rows[self.list_page*4:self.list_page*4+4])
            if i>=count:
                if not count:self.list_kind=None;return
                if self.list_page and i==count:self.list_page-=1;return
                self.list_page+=1;return
            entry=self.list_rows[self.list_page*4+i];kind=self.list_kind;self.list_kind=None
            if kind=="phone":
                app_setup.save(self.root,"phone",{"address":entry["address"]});self.result="Phone selected. Enable Show Notifications and Sync Contacts."
            elif kind=="inbox":
                r=phone(self.root,"read_handle",handle=entry["handle"]);self.detail_row=r;self.result=r["sender"]+"\n"+r["text"]
            elif kind=="contacts":
                r=phone(self.root,"contact_handle",offset=self.contact_offset,handle=entry["handle"]);self.detail_row=r;self.result=r["name"]+"\n"+"\n".join(r["numbers"])
            elif kind=="email":
                r=mail_client.inbox(self.root,entry["uid"]);self.detail_row=r;self.result=r["subject"]+"\n"+r["sender"]+"\n"+r["body"]
            self.offset=0;return
        if self.result is not None:
            if choice=="Back":self.result=None;self.detail_row=None;self.offset=0
            elif choice=="Reply":
                detail=self.detail_row;self.result=None;self.detail_row=None
                if self.id=="email":
                    self.compose={"to":mail_client._address(detail["sender"]),"subject":("Re: "+detail["subject"])[:120]};self.pending="email body"
                else:self.recipient=number(detail["sender"]);self.pending="message (160 chars)"
            elif choice=="Text this contact":
                detail=self.detail_row;self.result=None;self.detail_row=None
                if not detail["numbers"]:raise AppError("No phone number available.")
                self.recipient=number(detail["numbers"][0]);self.pending="message (160 chars)"
            else:self.offset+=220 if choice=="Next page" else -220
            return
        if choice=="Help & Setup":self.result=app_setup.GUIDES[self.id][1];self.offset=0;return
        if choice in ("Search city","Search articles","Turn on","Turn off","Select phone","Play a move"):self.pending=choice
        elif choice=="Recent inbox":
            self.list_rows=phone(self.root,"inbox_rows");self.list_kind="inbox";self.list_page=0
        elif choice=="Read inbox entry":self.pending="inbox number (latest list)"
        elif choice=="Read contact":self.pending="contact page and row"
        elif choice=="New message":self.pending="phone number"
        elif choice=="Submitted texts":
            self.result="\n\n".join(x["to"]+": "+x["text"] for x in self.repo.state("official-messages")[1].get("sent",[])[-10:][::-1]) or "No submitted messages."
        elif choice=="Phone contacts":self.pending="contact page (1, 2, ...)"
        elif choice=="Inbox":
            self.list_rows=mail_client.inbox(self.root);self.list_kind="email";self.list_page=0
        elif choice=="Compose":configured(self.root,"email");self.compose={};self.pending="recipient email"
        elif choice=="Read by UID":self.pending="email UID"
        elif choice=="Refresh devices":self.result=home_request(self.root)
        elif choice=="Ongoing games":
            games=chess(self.root,"games")
            self.result="\n\n".join(str(g["gameId"])+" "+plain((g.get("opponent") or {}).get("username",""))+"\n"+plain(g.get("fen","")) for g in games) or "No ongoing games. Start a game on Lichess first."
        elif choice=="Paired phones":
            self.list_rows=phone(self.root,"devices");self.list_kind="phone";self.list_page=0
            if not self.list_rows:self.list_kind=None;self.result="No paired phone. Pair using bluetoothctl; see Help."
    def input(self,text):
        op=self.pending;self.pending=None
        if not op:raise ValueError("No input requested")
        if not isinstance(text,str) or not 1<=len(text)<=480 or any(not 32<=ord(c)<=126 for c in text):raise AppError("Enter valid text (up to 480 characters).")
        if op in ("Search city","Search articles"):self.result=app_broker.query("weather" if self.id=="weather" else "wikipedia",text)
        elif op=="phone number":self.recipient=number(text);self.pending="message (160 chars)"
        elif op=="message (160 chars)":
            bmessage(self.recipient,text);self.confirm=("To "+self.recipient+"\n"+text+"\nSubmit to phone?","send",(self.recipient,text))
        elif op=="inbox number (latest list)":
            if not text.isdigit() or not 1<=int(text)<=10:raise AppError("Enter an entry number from the latest inbox")
            self.result=phone(self.root,"read",index=int(text))
        elif op=="contact page and row":
            parts=text.split()
            if len(parts)!=2 or not all(x.isdigit() for x in parts) or not 1<=int(parts[0])<=100 or not 1<=int(parts[1])<=10:raise AppError("Enter page and row, e.g. 2 3")
            self.result=phone(self.root,"contact",offset=(int(parts[0])-1)*10,index=int(parts[1]))
        elif op=="contact page (1, 2, ...)":
            if not text.isdigit() or not 1<=int(text)<=100:raise AppError("Enter a page number 1-100")
            self.contact_offset=(int(text)-1)*10;self.list_rows=phone(self.root,"contact_rows",offset=self.contact_offset);self.list_kind="contacts";self.list_page=0
        elif op=="email UID":
            r=mail_client.inbox(self.root,text);self.detail_row=r;self.result=r["subject"]+"\n"+r["sender"]+"\n"+r["body"]
        elif op=="recipient email":self.compose={"to":mail_client._address(text)};self.pending="email subject"
        elif op=="email subject":
            if len(text)>120:raise AppError("Subject must be 120 characters or less.")
            self.compose["subject"]=text;self.pending="email body"
        elif op=="email body":
            args=(self.compose["to"],self.compose["subject"],text);self.compose={}
            self.confirm=("To "+args[0]+"\n"+args[1]+"\n"+text,"mail",args)
        elif op=="Select phone":
            devices=phone(self.root,"devices");match=next((x for x in devices if x["address"].lower()==text.lower()),None)
            if not match:raise AppError("Choose a paired phone address")
            app_setup.save(self.root,"phone",{"address":match["address"]})
            self.result="Phone selected. Enable Show Notifications and Sync Contacts on iPhone."
        elif op in ("Turn on","Turn off"):
            if text not in configured(self.root,"home")["entities"]:raise AppError("Entity is not in your allowed list")
            self.confirm=(op+" "+text+"?","home",(text,"turn_on" if op=="Turn on" else "turn_off"))
        elif op=="Play a move":
            parts=text.split()
            if len(parts)!=2 or not re.fullmatch("[A-Za-z0-9]{8}",parts[0]) or not re.fullmatch("[a-h][1-8][a-h][1-8][qrbn]?",parts[1]):raise AppError("Enter game ID and UCI move, e.g. abc12345 e2e4")
            self.confirm=("Play "+parts[1]+" in "+parts[0]+"?","move",tuple(parts))
        self.offset=0

    def back(self):
        if self.pending or self.confirm or self.result is not None or self.list_kind:
            self.pending=self.confirm=self.result=self.list_kind=self.detail_row=None
            self.offset=0;self.list_rows=[];self.compose={};return True
        return False


class MusicRemote(Official):
    """Trusted native handler; installs via Verified apps, not a downloaded SDK."""
    def __init__(self,row,root,repo,supports_art=False):
        super().__init__(row,root,repo)
        self.supports_art=supports_art
        self.track={}
        self.warning=""
        self.art=None
        self.art_key=None
        self.art_sent=None
        self.refresh()

    @property
    def now_playing(self):
        return self.result is None and self.confirm is None

    @property
    def can_poll(self):
        return self.now_playing and bool(self.track) and not self.warning

    def _operation(self,action):
        address=configured(self.root,"phone").get("address")
        if not isinstance(address,str) or not music_remote.MAC.fullmatch(address):
            raise AppError("Select a paired phone in Bluetooth settings.")
        return music_remote.operate(address,action)

    def refresh(self):
        try:
            track=self._operation("refresh")
            previous=self.art_key
            self.track=track
            if previous!=(track.get("artist"),track.get("album")):
                self.art=self.art_key=None
            self.warning=""
        except (AppError,music_remote.MusicError) as exc:
            self.track={}
            self.art=self.art_key=None
            self.warning=str(exc)

    @staticmethod
    def _clock(value):
        if value is None:return "--:--"
        sec=value//1000
        return "%d:%02d"%(sec//60,sec%60)

    def view(self):
        if self.confirm:
            return ("Artwork lookup","Send album and artist to MusicBrainz / Cover Art Archive? Artwork may differ from the playing edition.",["Allow lookup","Cancel"],False)
        if self.result is not None:
            return ("Music Remote help",self.result[self.offset:self.offset+220],
                    ["Back"]+(["Next page"] if self.offset+220<len(self.result) else [])+
                    (["Previous page"] if self.offset else []),False)
        if not self.track:
            return (self.name,self.warning or "Start music on your paired phone.",
                    ["Refresh","Connect media","Help & Setup"],False)
        t=self.track
        body=(t.get("title") or "No track title")+"\n"+(t.get("artist") or "Unknown artist")
        if t.get("album"):body+="\n"+t["album"]
        body+="\n"+self._clock(t.get("position"))+" / "+self._clock(t.get("duration"))+" | "+t["status"]
        if self.warning:body=self.warning+"\n"+body
        options=["Pause" if t["status"]=="playing" else "Play","Previous","Next","Refresh"]
        if t["status"]=="unknown":options.insert(1,"Pause")
        elif self.supports_art and t.get("artist") and t.get("album"):
            options.append("Get cover art" if self.art is None else "Reload cover art")
        options.append("Help & Setup")
        return (self.name,body,options,False)

    def select(self,i):
        options=self.view()[2]
        if not 0<=i<len(options):raise ValueError("Invalid choice")
        choice=options[i]
        if self.confirm:
            self.confirm=None
            if choice=="Cancel":return
            try:
                # Refresh before lookup; do not show artwork for an old track.
                self.refresh()
                if not self.track:return
                key=(self.track.get("artist"),self.track.get("album"))
                picture=music_remote.artwork(self.track)
                self.refresh()
                if key==(self.track.get("artist"),self.track.get("album")):
                    self.art=picture;self.art_key=key
                else:self.warning="Track changed; request artwork again."
            except music_remote.MusicError as exc:self.warning=str(exc)
            return
        if self.result is not None:
            if choice=="Back":self.result=None;self.offset=0
            else:self.offset+=220 if choice=="Next page" else -220
            return
        if choice=="Help & Setup":
            self.result=app_setup.GUIDES["music"][1];self.offset=0;return
        if choice.endswith("cover art"):
            self.confirm=True;return
        if choice=="Refresh":self.refresh();return
        try:
            if choice=="Connect media":
                self._operation("connect");self.refresh()
            else:
                self._operation(choice.lower());self.refresh()
        except (AppError,music_remote.MusicError) as exc:
            self.warning=str(exc)
            if choice=="Connect media":self.track={}
            # No automatic retry: a command may have reached the phone.
    def back(self):
        if self.confirm or self.result is not None:
            self.confirm=None;self.result=None;self.offset=0;return True
        return False


def open_official(row,root,repo,supports_art=False):
    if row["id"]=="official-music":return MusicRemote(row,root,repo,supports_art)
    return Official(row,root,repo)
