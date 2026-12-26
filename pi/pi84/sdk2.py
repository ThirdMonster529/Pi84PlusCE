"""SDK 2 is deliberately a bounded interpreter, not a Python/JS sandbox.

Only explicitly implemented operations exist. No app-controlled URLs, paths,
commands, imports, credentials or privilege escalation.
"""
import json
import re
import os
import stat
import shutil
import tempfile
import hashlib
import base64
import fcntl
from pathlib import Path
from contextlib import contextmanager
from .durability import replace_synced, sync_dir

DEFAULT_BYTES = 5_000_000
MAX_BYTES = 10_000_000  # owner-approved maximum on the first-generation Pi
RESERVE = 500_000_000
DATA_BYTES = 256_000
ID = re.compile(r"[a-z][a-z0-9-]{1,31}")
KEY = re.compile(r"[a-z][a-z0-9-]{0,31}")
PERMS = {"private-data", "weather", "wikipedia"}
OPS = {"page":None, "asset":None, "save":"private-data", "load":"private-data",
       "weather":"weather", "wikipedia":"wikipedia"}
SUMMARY_KEYS = ("id","name","version","description","author","sdk","icon","publisher","allocation","permissions")


def unique(items):
    result = {}
    for k,v in items:
        if k in result: raise ValueError("Duplicate JSON key")
        result[k] = v
    return result


def label(s,limit,empty=False,multiline=False):
    if type(s) is not str or not (0 if empty else 1)<=len(s)<=limit or any(not 32<=ord(c)<=126 and not (multiline and c=="\n") for c in s):
        raise ValueError("Invalid SDK text")
    return s


def slug(s,pattern=ID):
    if type(s) is not str or not pattern.fullmatch(s): raise ValueError("Invalid SDK identifier")
    return s


def summary(p):
    return {k:p[k] for k in SUMMARY_KEYS}


def validate_summary(p):
    if type(p) is not dict or set(p)!=set(SUMMARY_KEYS):raise ValueError("Invalid SDK 2 metadata")
    slug(p["id"]);slug(p["publisher"])
    if p["id"].startswith(("official-","dev-")) or p["publisher"]=="pi84-official":raise ValueError("Reserved identity")
    if type(p["sdk"]) is not int or p["sdk"]!=2 or type(p["version"]) is not int or not 1<=p["version"]<=65535:raise ValueError("Unsupported SDK/version")
    if type(p["allocation"]) is not int or not DEFAULT_BYTES<=p["allocation"]<=MAX_BYTES:raise ValueError("Invalid storage allocation")
    for k,n in (("name",40),("author",32),("description",78)):label(p[k],n)
    if type(p["icon"]) is not list or len(p["icon"])!=8 or any(type(r) is not str or not re.fullmatch("[0-7]{8}",r) for r in p["icon"]):raise ValueError("Invalid icon")
    if type(p["permissions"]) is not list or any(type(a) is not str or a not in PERMS for a in p["permissions"]) or len(set(p["permissions"]))!=len(p["permissions"]):raise ValueError("Invalid permissions")
    return p


def validate(p, raw_size=None):
    if type(p) is not dict or set(p)!=set(SUMMARY_KEYS)|{"pages","assets"}:raise ValueError("Invalid SDK 2 schema")
    validate_summary(summary(p))
    pages,assets=p["pages"],p["assets"]
    if type(pages) is not list or not 1<=len(pages)<=64 or type(assets) is not dict or len(assets)>64:raise ValueError("Invalid pages/assets")
    for k,v in assets.items():
        slug(k,KEY);label(v,MAX_BYTES,empty=True,multiline=True)
    ids=set()
    for page in pages:
        if type(page) is not dict or set(page)!={"id","title","body","actions"}:raise ValueError("Invalid page")
        k=slug(page["id"],KEY)
        if k in ids:raise ValueError("Duplicate page")
        ids.add(k);label(page["title"],32);label(page["body"],240,empty=True,multiline=True)
        if type(page["actions"]) is not list or len(page["actions"])>5:raise ValueError("Too many actions")
        for a in page["actions"]:
            if type(a) is not dict or set(a)!={"label","op","arg"}:raise ValueError("Invalid action")
            label(a["label"],32);label(a["arg"],32,empty=True)
            if type(a["op"]) is not str or a["op"] not in OPS:raise ValueError("Unsupported operation")
            needed=OPS[a["op"]]
            if needed and needed not in p["permissions"]:raise ValueError("Permission missing")
            if a["op"] in ("save","load","page","asset"):slug(a["arg"],KEY)
            elif a["arg"]:raise ValueError("Network operation must take user input")
    for page in pages:
        for a in page["actions"]:
            if a["op"]=="page" and a["arg"] not in ids or a["op"]=="asset" and a["arg"] not in assets:raise ValueError("Unknown target")
    if raw_size is not None and not 0<raw_size<=p["allocation"]:raise ValueError("Package exceeds approved allocation")
    return p


def loads(raw):
    if not 0<len(raw)<=MAX_BYTES:raise ValueError("Package too large")
    return validate(json.loads(raw,object_pairs_hook=unique),len(raw))


def encode(p):
    raw=json.dumps(validate(p),sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii")
    validate(p,len(raw));return raw


def private_dir(path):
    path=Path(path);path.mkdir(mode=0o700,parents=True,exist_ok=True)
    st=path.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.geteuid() or st.st_mode&0o077:raise ValueError("Unsafe app storage directory")
    return path


def read_private(path,maximum):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or st.st_nlink!=1 or st.st_mode&0o077:raise ValueError("Unsafe app file")
        raw=f.read(maximum+1)
    if len(raw)>maximum:raise ValueError("App file too large")
    return raw


def reserve(path,size):
    # Count actual temporary/new writes, not net growth after deleting old data.
    if size<0 or shutil.disk_usage(path).free < RESERVE+size+4096:raise ValueError("Keep 500 MB free for system and OTA updates")


@contextmanager
def storage_lock(root):
    root=Path(root)
    fd=os.open(root/".app-storage.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or st.st_nlink!=1 or st.st_mode&0o077:raise ValueError("Unsafe storage lock")
        fcntl.flock(fd,fcntl.LOCK_EX)
        yield
    finally:os.close(fd)


def atomic(path,raw):
    reserve(path.parent,len(raw))
    fd,name=tempfile.mkstemp(prefix=".stage-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:f.write(raw);f.flush();os.fsync(f.fileno())
        replace_synced(name,path)
    finally:Path(name).unlink(missing_ok=True)


def signed_bytes(raw,sig,pem):
    # Reuse exact-byte Ed25519 verification from the SDK 1 trust path.
    from .community import verify_signature
    verify_signature(raw,sig,pem)


class Repository:
    def __init__(self,root):
        self.root=Path(root)
        self.folder=private_dir(self.root/"apps-v2")
        self.data=private_dir(self.root/"app-data-v2")

    def directory(self,source):
        if source not in ("community","developer","official"):raise ValueError("Unknown app origin")
        return private_dir(self.folder/source)

    def dev_id(self,p,key):
        return "dev-"+hashlib.sha256(key).hexdigest()[:24]+"-"+p["id"]

    def _path(self,source,identity):
        if not re.fullmatch(r"(?:dev-[a-f0-9]{24}-)?[a-z][a-z0-9-]{1,31}",identity):raise ValueError("Invalid storage identity")
        return self.directory(source)/(identity+".app")

    def _read(self,path,verify=True):
        raw=read_private(path,MAX_BYTES+4096)
        meta,sep,body=raw.partition(b"\n")
        if not sep or len(meta)>4096:raise ValueError("Invalid installed app")
        header=json.loads(meta,object_pairs_hook=unique)
        if type(header) is not dict or set(header)!={"source","signature","key","metadata","size"}:raise ValueError("Invalid installed header")
        p=loads(body)
        if summary(p)!=header["metadata"] or len(body)!=header["size"]:raise ValueError("Installed app metadata mismatch")
        src=header["source"]
        if src!=path.parent.name:raise ValueError("App origin changed")
        if src=="community":
            from .community import verification_key
            if header["key"]!="":raise ValueError("Invalid community key override")
            
            if verify:signed_bytes(body,base64.b64decode(header["signature"],validate=True),verification_key(self.root))
            identity=p["id"]
        elif src=="developer":
            key=base64.b64decode(header["key"],validate=True)
            
            if verify:signed_bytes(body,base64.b64decode(header["signature"],validate=True),key)
            identity=self.dev_id(p,key)
        else:raise ValueError("Invalid app origin")
        if path.name!=identity+".app":raise ValueError("App identity changed")
        return p

    def install(self,raw,sig,key=None,allow_permissions=False):
        p=loads(raw)
        # Community approval signs allocation and publisher, not just source.
        source="developer" if key is not None else "community"
        if source=="developer":
            if p["allocation"]>DEFAULT_BYTES:raise ValueError("Developer packages have a 5 MB allowance")
            pem=key
            identity=self.dev_id(p,key)
        else:
            from .community import verification_key
            pem=verification_key(self.root);identity=p["id"]
        signed_bytes(raw,sig,pem)
        path=self._path(source,identity)
        with storage_lock(self.root):
            if path.exists() or path.is_symlink():
                old=self._read(path)
                if old["publisher"]!=p["publisher"] or p["version"]<old["version"]:raise ValueError("Publisher change or downgrade")
                if p["version"]==old["version"]:
                    current=read_private(path,MAX_BYTES+4096).partition(b"\n")[2]
                    if current!=raw:raise ValueError("Version must increase")
                    return identity
                if set(p["permissions"])-set(old["permissions"]) and not allow_permissions:raise ValueError("New permissions require approval")
            elif p["permissions"] and not allow_permissions:raise ValueError("Permissions require approval")
            header={"source":source,"signature":base64.b64encode(sig).decode(),"key":base64.b64encode(key).decode() if key is not None else "","metadata":summary(p),"size":len(raw)}
            atomic(path,json.dumps(header,separators=(",",":")).encode()+b"\n"+raw)
        return identity

    def list(self):
        found={}
        for source in ("community","developer"):
            for path in self.directory(source).glob("*.app"):
                try:
                    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
                    with os.fdopen(fd,"rb") as f:
                        st=os.fstat(f.fileno())
                        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or st.st_nlink!=1 or st.st_mode&0o077:continue
                        line=f.readline(4097)
                    if len(line)>4096 or not line.endswith(b"\n"):continue
                    h=json.loads(line,object_pairs_hook=unique);row=validate_summary(h["metadata"])
                    if h["source"]!=source or type(h["size"]) is not int or not 0<h["size"]<=row["allocation"] or len(line)+h["size"]!=st.st_size:continue
                    expected=row["id"] if source=="community" else self.dev_id(row,base64.b64decode(h["key"],validate=True))
                    if path.stem!=expected:continue
                    row.update(id=path.stem,source=source,size=st.st_size,original_id=h["metadata"]["id"],data_id=self.data_id(path.stem,row["publisher"]))
                    found[path.stem]=row
                except (ValueError,OSError,TypeError,KeyError,RecursionError):continue
        return found

    def load(self,row):
        return self._read(self._path(row["source"],row["id"]))

    def data_id(self,identity,publisher):
        # Store data independently from installed code and prevent a replacement
        # publisher from inheriting retained state after uninstall.
        return "data-"+hashlib.sha256((identity+"\0"+publisher).encode()).hexdigest()[:24]

    def remove(self,row,keep_data=True):
        with storage_lock(self.root):
            path=self._path(row["source"],row["id"]);path.unlink(missing_ok=True);sync_dir(path.parent)
            if not keep_data:
                data=self.data/(self.data_id(row["id"],row["publisher"])+".json");data.unlink(missing_ok=True);sync_dir(data.parent)

    def state(self,identity):
        if not re.fullmatch(r"(?:dev-[a-f0-9]{24}-)?[a-z][a-z0-9-]{1,31}",identity):raise ValueError("Invalid app state ID")
        path=self.data/(identity+".json")
        try:
            state=json.loads(read_private(path,DATA_BYTES),object_pairs_hook=unique)
        except FileNotFoundError:state={}
        if type(state) is not dict:raise ValueError("Invalid app data")
        return path,state

    def save(self,identity,k,value):
        slug(k,KEY);label(value,480,empty=True,multiline=True)
        with storage_lock(self.root):
            path,state=self.state(identity);state[k]=value
            raw=json.dumps(state,ensure_ascii=True,separators=(",",":")).encode()
            if len(raw)>DATA_BYTES:raise ValueError("App private data limit reached")
            atomic(path,raw)


class Screen:
    """Finite state UI. Network/data operations run only upon a user button press."""
    def __init__(self,package,repo,identity,broker=None):
        self.package=validate(package);self.repo=repo;self.identity=identity
        self.broker=broker;self.pages={p["id"]:p for p in package["pages"]}
        self.page=package["pages"][0]["id"];self.pending=None;self.result=None;self.offset=0

    def view(self):
        if self.pending:return ("Enter "+self.pending["label"],"",[],True)
        if self.result is not None:
            text=self.result[self.offset:self.offset+220]
            buttons=["Back"]
            if self.offset+220<len(self.result):buttons.append("Next page")
            if self.offset:buttons.append("Previous page")
            return ("Result",text,buttons,False)
        page=self.pages[self.page]
        return (page["title"],page["body"],[a["label"] for a in page["actions"]],False)

    def select(self,i):
        if self.pending:raise ValueError("Input required")
        _,_,buttons,_=self.view()
        if not 0<=i<len(buttons):raise ValueError("Invalid action")
        if self.result is not None:
            if buttons[i]=="Back":self.result=None;self.offset=0
            else:self.offset+=220 if buttons[i]=="Next page" else -220
            return
        a=self.pages[self.page]["actions"][i];op,arg=a["op"],a["arg"]
        if op=="page":self.page=arg
        elif op=="asset":self.result=self.package["assets"][arg];self.offset=0
        elif op=="load":self.result=self.repo.state(self.identity)[1].get(arg,"Nothing saved.");self.offset=0
        else:self.pending=a

    def input(self,text):
        if not self.pending:raise ValueError("No input requested")
        text=label(text,480)
        a=self.pending;self.pending=None;op=a["op"]
        if op=="save":
            self.repo.save(self.identity,a["arg"],text);self.result="Saved on this Pi."
        else:
            if not self.broker:raise ValueError("Network unavailable")
            self.result=self.broker(op,text)
        self.offset=0
