"""First-party app handlers supplied by the signed firmware, never app packages."""
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from . import sdk2, app_broker
from .phone_format import number, bmessage

ICON=["00033000","00333300","03366330","33666633","33666633","03366330","00333300","00033000"]
ITEMS=tuple({"id":"official-"+id,"name":name,"version":1,"description":desc,"author":"Pi84","sdk":2,
             "icon":ICON,"publisher":"pi84-official","allocation":sdk2.DEFAULT_BYTES,"permissions":perms,
             "source":"official","size":0,"original_id":"official-"+id}
            for id,name,desc,perms in (
                ("weather","Weather","Current conditions and forecast by city.",["weather"]),
                ("wiki","Wikipedia","Search Wikipedia article excerpts.",["wikipedia"]),
                ("messages","Messages","Read recent phone messages and send texts over Bluetooth.",["paired-phone"]),
                ("contacts","Contacts","Browse your paired phone's contacts.",["paired-phone"]),
                ("email","Email","Read your configured IMAP inbox.",["owner-email"]),
                ("chess","Online Chess","View and play ongoing Lichess games.",["owner-lichess"]),
                ("home","Smart Home","View and control configured Home Assistant switches.",["owner-home"])))

def plain(x):
    return str(x).encode("ascii","replace").decode().replace("\r"," ").replace("\x00","")[:3000]

def configured(root,name):
    try:return json.loads(sdk2.read_private(Path(root)/("official-"+name+".json"),16000),object_pairs_hook=sdk2.unique)
    except FileNotFoundError:raise ValueError("Configure this official app over SSH first. See the user guide.") from None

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
        p=subprocess.run(["/usr/bin/dbus-run-session","--",sys.executable,"-E","-B","-m","pi84.phone_helper"],cwd=runtime,input=request,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=48,env=env)
    except (OSError,subprocess.TimeoutExpired):raise ValueError("Bluetooth request unavailable or timed out; check phone before retrying") from None
    if p.returncode or len(p.stdout)>64000:raise ValueError("Bluetooth operation failed; check permissions and phone")
    value=json.loads(p.stdout)
    if "error" in value:raise ValueError(value["error"])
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

def email_inbox(root,uid=None):
    import imaplib
    from email import message_from_bytes
    from email.policy import default
    from email.header import decode_header,make_header
    c=configured(root,"email")
    if not re.fullmatch(r"[a-zA-Z0-9.-]{1,253}",c["host"]):raise ValueError("Invalid IMAP host")
    import ssl
    with imaplib.IMAP4_SSL(c["host"],993,ssl_context=ssl.create_default_context(),timeout=8) as client:
        client.login(c["username"],c["password"])
        status,_=client.select("INBOX",readonly=True)
        if status!="OK":raise ValueError("Could not open inbox")
        if uid is not None:
            if not re.fullmatch("[0-9]{1,10}",uid):raise ValueError("Enter a message UID from the inbox")
            status,data=client.uid("fetch",uid,"(BODY.PEEK[]<0.32768>)")
            if status!="OK":raise ValueError("Could not read email")
            for item in data:
                if not isinstance(item,tuple):continue
                msg=message_from_bytes(item[1],policy=default)
                part=msg.get_body(preferencelist=("plain",))
                body=part.get_content() if part else "(No plain text body)"
                return plain(str(msg.get("Subject",""))+"\n"+str(body))
            return "Message unavailable."
        status,raw=client.uid("search",None,"ALL")
        if status!="OK":raise ValueError("Could not search inbox")
        rows=[]
        for uid in raw[0].split()[-8:][::-1]:
            status,data=client.uid("fetch",uid,"(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
            if status!="OK":continue
            for item in data:
                if isinstance(item,tuple):
                    msg=message_from_bytes(item[1])
                    rows.append(uid.decode("ascii")+" "+plain(make_header(decode_header(msg.get("From",""))))[:60]+": "+plain(make_header(decode_header(msg.get("Subject","(no subject)"))))[:120])
        return "\n\n".join(rows) or "Inbox empty."

class Official:
    def __init__(self,row,root,repo):
        self.id=row["id"].removeprefix("official-");self.name=row["name"];self.root=Path(root);self.repo=repo
        self.pending=None;self.confirm=None;self.result=None;self.offset=0;self.recipient=None;self.choices=[];self.contact_offset=0;self.games=[]
    def view(self):
        if self.pending:return ("Enter "+self.pending,"Game ID and UCI move, e.g. abc12345 e2e4" if self.pending=="Play a move" else "",[],True)
        if self.confirm:return ("Confirm action",self.confirm[0],["Confirm","Cancel"],False)
        if self.result is not None:
            buttons=["Back"]
            if self.offset+220<len(self.result):buttons.append("Next page")
            if self.offset:buttons.append("Previous page")
            return (self.name,self.result[self.offset:self.offset+220],buttons,False)
        opts={"weather":["Search city"],"wiki":["Search articles"],"messages":["Recent inbox","Read inbox entry","New message","Submitted texts"],"contacts":["Phone contacts","Read contact"],"email":["Inbox subjects","Read email"],"home":["Refresh devices","Turn on","Turn off"],"chess":["Ongoing games","Play a move"],"bluetooth":["Paired phones","Select phone"]}
        return (self.name,"Official app. Data stays on your Pi or the selected service.",opts[self.id],False)
    def select(self,i):
        buttons=self.view()[2]
        if not 0<=i<len(buttons):raise ValueError("Invalid choice")
        choice=buttons[i]
        if self.confirm:
            _,op,args=self.confirm;self.confirm=None
            if choice=="Cancel":return
            if op=="send":
                try:phone(self.root,"send",to=args[0],text=args[1])
                except Exception:raise ValueError("Send result unknown. Check your phone before retrying.") from None
                # Record only accepted submissions; cannot assert delivery.
                try:
                    with sdk2.storage_lock(self.root):
                        path,state=self.repo.state("official-messages")
                        history=state.get("sent",[])[-49:]
                        history.append({"to":args[0],"text":args[1]})
                        sdk2.atomic(path,json.dumps({"sent":history}).encode())
                    self.result="Submitted to phone. Delivery is not confirmed."
                except (OSError,ValueError):self.result="Submitted to phone; history could not be saved. Do not retry."
            elif op=="home":self.result=home_request(self.root,*args)
            elif op=="move":chess(self.root,"move",*args);self.result="Move accepted by Lichess. Refresh game."
            return
        if self.result is not None:
            if choice=="Back":self.result=None;self.offset=0
            else:self.offset+=220 if choice=="Next page" else -220
            return
        if choice in ("Search city","Search articles","Turn on","Turn off","Select phone","Play a move"):self.pending=choice
        elif choice=="Recent inbox":self.result=phone(self.root,"inbox")
        elif choice=="Read inbox entry":self.pending="inbox number (latest list)"
        elif choice=="Read contact":self.pending="contact page and row"
        elif choice=="New message":self.pending="phone number"
        elif choice=="Submitted texts":
            self.result="\n\n".join(x["to"]+": "+x["text"] for x in self.repo.state("official-messages")[1].get("sent",[])[-10:][::-1]) or "No submitted messages."
        elif choice=="Phone contacts":self.pending="contact page (1, 2, ...)"
        elif choice=="Inbox subjects":self.result=email_inbox(self.root)
        elif choice=="Read email":self.pending="email UID"
        elif choice=="Refresh devices":self.result=home_request(self.root)
        elif choice=="Ongoing games":
            games=chess(self.root,"games")
            self.result="\n\n".join(str(g["gameId"])+" "+plain((g.get("opponent") or {}).get("username",""))+"\n"+plain(g.get("fen","")) for g in games) or "No ongoing games. Start a game on Lichess first."
        elif choice=="Paired phones":
            self.choices=phone(self.root,"devices");self.result="\n".join(x["address"]+" "+x["name"] for x in self.choices) or "No paired phone. Pair using bluetoothctl."
    def input(self,text):
        op=self.pending;self.pending=None
        if not op:raise ValueError("No input requested")
        sdk2.label(text,480)
        if op in ("Search city","Search articles"):self.result=app_broker.query("weather" if self.id=="weather" else "wikipedia",text)
        elif op=="phone number":self.recipient=number(text);self.pending="message (160 chars)"
        elif op=="message (160 chars)":
            bmessage(self.recipient,text);self.confirm=("To "+self.recipient+"\n"+text+"\nSubmit to phone?","send",(self.recipient,text))
        elif op=="inbox number (latest list)":
            if not text.isdigit() or not 1<=int(text)<=10:raise ValueError("Enter an entry number from the latest inbox")
            self.result=phone(self.root,"read",index=int(text))
        elif op=="contact page and row":
            parts=text.split()
            if len(parts)!=2 or not all(x.isdigit() for x in parts) or not 1<=int(parts[0])<=100 or not 1<=int(parts[1])<=10:raise ValueError("Enter page and row, e.g. 2 3")
            self.result=phone(self.root,"contact",offset=(int(parts[0])-1)*10,index=int(parts[1]))
        elif op=="contact page (1, 2, ...)":
            if not text.isdigit() or not 1<=int(text)<=100:raise ValueError("Enter a page number 1-100")
            self.result=phone(self.root,"contacts",offset=(int(text)-1)*10)
        elif op=="email UID":self.result=email_inbox(self.root,text)
        elif op=="Select phone":
            devices=phone(self.root,"devices");match=next((x for x in devices if x["address"].lower()==text.lower()),None)
            if not match:raise ValueError("Choose a paired phone address")
            with sdk2.storage_lock(self.root):sdk2.atomic(self.root/"official-phone.json",json.dumps({"address":match["address"]}).encode())
            self.result="Phone selected. Enable Show Notifications and Sync Contacts on iPhone."
        elif op in ("Turn on","Turn off"):
            if text not in configured(self.root,"home")["entities"]:raise ValueError("Entity is not in your allowed list")
            self.confirm=(op+" "+text+"?","home",(text,"turn_on" if op=="Turn on" else "turn_off"))
        elif op=="Play a move":
            parts=text.split()
            if len(parts)!=2 or not re.fullmatch("[A-Za-z0-9]{8}",parts[0]) or not re.fullmatch("[a-h][1-8][a-h][1-8][qrbn]?",parts[1]):raise ValueError("Enter game ID and UCI move, e.g. abc12345 e2e4")
            self.confirm=("Play "+parts[1]+" in "+parts[0]+"?","move",tuple(parts))
        self.offset=0
