"""Pi84 SDK 1: declarative grid games; never execute downloaded Python/ELF.
The built-in catalog is authenticated as part of the official firmware.
Community inputs use the separately pinned Ed25519 catalog key (see docs).
"""
import json
import hashlib
import os
import re
import shutil
import struct
import base64
import secrets
import stat
import time
from urllib.parse import urlsplit
import tempfile
import subprocess
from collections import deque
from pathlib import Path
from .durability import replace_synced
from . import protocol as p

DEFAULT_CATALOG = "https://pi84-community-store.thirdmonster141.workers.dev"
# Owner-supplied raw Ed25519 public key, pinned by the signed firmware.
# Separate from the official OTA firmware signing key.
OFFICIAL_COMMUNITY_KEY = "vfOjioE0JGOjUF52r9QkA9hRlGHRz/wT2IbCvn5Rs9M="
ED25519_SPKI_PREFIX = bytes.fromhex("302a300506032b6570032100")
MAX_PACKAGE = 8192
MAX_APPS = 64
APP_BUDGET = 1024 * 1024
ID = re.compile(r"[a-z][a-z0-9-]{1,31}")
CATALOG = (
    {"id":"star-courier","name":"Star Courier","version":1,"description":"Collect all stars and reach the launch pad.","author":"Pi84","sdk":1,
     "icon":["00055000","00555500","05566550","55666655","05566550","00555500","00055000","00000000"],
     "board":["##########","#S..*....#","#.###.##.#","#...#....#","###.#.##.#","#*..#..*.#","#.....#G.#","##########"]},
    {"id":"crystal-maze","name":"Crystal Maze","version":1,"description":"Find your way through the crystal tunnels.","author":"Pi84","sdk":1,
     "icon":["00111100","01222210","12333321","12344321","12344321","01233210","00122100","00011000"],
     "board":["##########","#S...#...#","####.#.#.#","#....#.#.#","#.####.#.#","#......#.#","#.######G#","##########"]},
)
# Dark/tile/wall/player/goal/star palette indices are interpreted by renderer.
def validate(package):
    if type(package) is not dict or set(package)!={"id","name","version","description","author","sdk","icon","board"}:
        raise ValueError("Unsupported app manifest")
    if not isinstance(package["id"],str) or not ID.fullmatch(package["id"]):
        raise ValueError("Invalid app ID")
    if type(package["version"]) is not int or not 1<=package["version"]<=65535 or type(package["sdk"]) is not int or package["sdk"]!=1:
        raise ValueError("Unsupported app version or SDK")
    for key,limit in (("name",40),("description",78),("author",32)):
        v=package[key]
        if not isinstance(v,str) or not 1<=len(v)<=limit or any(not 32<=ord(c)<=126 for c in v):
            raise ValueError("Invalid app text")
    icon,board=package["icon"],package["board"]
    if type(icon) is not list or len(icon)!=8 or any(type(row) is not str or not re.fullmatch("[0-7]{8}",row) for row in icon):
        raise ValueError("Invalid pixel icon")
    if type(board) is not list or len(board)!=8 or any(type(row) is not str or not re.fullmatch("[#.SG*]{10}",row) for row in board):
        raise ValueError("Invalid 10x8 board")
    cells="".join(board)
    if cells.count("S")!=1 or cells.count("G")!=1 or cells.count("*")>12:
        raise ValueError("Invalid objectives")
    # Ensure every objective is reachable; no arbitrary scripts, loops, files,
    # network, or external processes can be expressed by SDK 1 packages.
    seen={cells.index("S")}; todo=deque(seen)
    while todo:
        i=todo.popleft();x,y=i%10,i//10
        for a,b in ((x+1,y),(x-1,y),(x,y+1),(x,y-1)):
            j=b*10+a
            if 0<=a<10 and 0<=b<8 and j not in seen and cells[j]!="#":
                seen.add(j);todo.append(j)
    if any(i not in seen for i,c in enumerate(cells) if c in "G*"):
        raise ValueError("Unreachable game objective")
    return package

def encode(package):
    return json.dumps(validate(package),sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii")

def decode(raw):
    if not 0<len(raw)<=MAX_PACKAGE:
        raise ValueError("App package size")
    def unique(items):
        result={}
        for key,value in items:
            if key in result:raise ValueError("Duplicate manifest key")
            result[key]=value
        return result
    return validate(json.loads(raw,object_pairs_hook=unique))

def verify_community(raw,signature,key):
    """Verify exact bytes against a public Ed25519 key, never a private/other key."""
    package=decode(raw)
    if len(signature)!=64:
        raise ValueError("Community signature unavailable")
    pem=config_file(key,4096) if isinstance(key,Path) else key
    if not isinstance(pem,bytes):raise ValueError("Community key unavailable")
    lines=pem.strip().splitlines()
    if len(lines)<3 or lines[0]!=b"-----BEGIN PUBLIC KEY-----" or lines[-1]!=b"-----END PUBLIC KEY-----":
        raise ValueError("Expected an Ed25519 public key")
    der=base64.b64decode(b"".join(lines[1:-1]),validate=True)
    if len(der)!=44 or not der.startswith(ED25519_SPKI_PREFIX):
        raise ValueError("Expected an Ed25519 public key")
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp);(path/"app").write_bytes(raw);(path/"sig").write_bytes(signature);(path/"key.der").write_bytes(der)
        check=subprocess.run(["openssl","pkeyutl","-verify","-pubin","-keyform","DER","-inkey",str(path/"key.der"),
                              "-rawin","-in",str(path/"app"),"-sigfile",str(path/"sig")],
                             timeout=5,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        if check.returncode:raise ValueError("Invalid community signature")
    return package

def config_file(path, maximum):
    st=path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or st.st_mode&0o022 or st.st_nlink!=1 or st.st_size>maximum:
        raise ValueError("Unsafe community configuration")
    return path.read_bytes()

def endpoint(folder):
    path=Path(folder)/"community-catalog.json"
    if not path.exists() and not path.is_symlink():return DEFAULT_CATALOG if Path(folder)==Path("/var/lib/pi84") else None
    cfg=json.loads(config_file(path,2048))
    if not isinstance(cfg,dict) or set(cfg)!={"url"}:raise ValueError("Invalid catalog settings")
    url=cfg["url"]
    if url is None:return None  # explicit offline opt-out
    if not isinstance(url,str) or len(url)>256:raise ValueError("Invalid catalog URL")
    u=urlsplit(url)
    if u.scheme!="https" or not u.hostname or u.username or u.password or u.query or u.fragment or u.path not in ("","/"):
        raise ValueError("Catalog must be an HTTPS origin")
    return url.rstrip("/")

def verification_key(folder):
    """Explicit owner override, else the signed firmware's official key only."""
    path=Path(folder)/"community-public.pem"
    if path.exists() or path.is_symlink():return config_file(path,4096)
    if endpoint(folder)!=DEFAULT_CATALOG or not OFFICIAL_COMMUNITY_KEY:
        raise ValueError("No community public key pinned")
    raw=base64.b64decode(OFFICIAL_COMMUNITY_KEY,validate=True)
    if len(raw)!=32:raise ValueError("Invalid official community public key")
    der=ED25519_SPKI_PREFIX+raw
    return b"-----BEGIN PUBLIC KEY-----\n"+base64.b64encode(der)+b"\n-----END PUBLIC KEY-----\n"

# Wire phases shared with calculator/src/main.c. Counts describe actual HTTP bytes.
CATALOG_CONNECT, CATALOG_RECEIVE, CATALOG_VERIFY, LOCAL, PACKAGE_CONNECT, PACKAGE_RECEIVE, PACKAGE_VERIFY, INSTALL_DISK, COMPLETE, REMOVE_DISK, STORAGE_SCAN, CACHED = range(12)
def noop(*args):pass

def fetch_bytes(url, maximum, phase, progress=noop, cancel=None):
    import requests
    start=time.monotonic();last_report=0;raw=bytearray()
    with requests.get(url,timeout=(3,4),stream=True,allow_redirects=False,
                      headers={"Accept-Encoding":"identity"}) as response:
        if response.status_code!=200:raise ValueError("App server unavailable; refresh catalog")
        try:total=int(response.headers.get("Content-Length","0"))
        except ValueError:total=0
        if total<0 or total>maximum:raise ValueError("App response too large")
        if response.headers.get("Content-Encoding","identity")!="identity":total=0
        progress(phase,0,total,0)
        for chunk in response.iter_content(1024):
            if cancel and cancel.is_set():raise ValueError("Cancelled")
            if time.monotonic()-start>15:raise ValueError("App download timed out")
            raw.extend(chunk)
            if len(raw)>maximum or total and len(raw)>total:raise ValueError("App response too large")
            rate=min(2**32-1,int(len(raw)/max(.001,time.monotonic()-start)))
            if time.monotonic()-last_report>=.10 or total==len(raw):
                progress(phase,len(raw),total,rate);last_report=time.monotonic()
        if raw:progress(phase,len(raw),total, min(2**32-1,int(len(raw)/max(.001,time.monotonic()-start))))
        if total and total!=len(raw):raise ValueError("Incomplete app download")
        return bytes(raw),response.headers

def remote_catalog(folder,progress=noop,cancel=None):
    origin=endpoint(folder)
    if not origin:return []
    progress(CATALOG_CONNECT)
    raw,_=fetch_bytes(origin+"/api/catalog",512*1024,CATALOG_RECEIVE,progress,cancel)
    progress(CATALOG_VERIFY)
    rows=json.loads(raw)
    if type(rows) is not list or len(rows)>MAX_APPS:raise ValueError("Invalid catalog rows")
    return rows


class Store:
    def __init__(self, folder):
        self.folder=Path(folder)/"community-apps"
        self.folder.mkdir(mode=0o700,parents=True,exist_ok=True)
        if self.folder.is_symlink():raise ValueError("Invalid app directory")
        self.catalog={item["id"]:validate(item) for item in CATALOG}
        self.stats={}
        self.remote={}
        self.refreshed=0
        self.folder_parent=Path(folder)

    def refresh(self,progress=noop,cancel=None,force=False):
        # Local previews remain available when disconnected. Never downgrade
        # trust to unsigned remote data. No remotely supplied URL is followed.
        if not force and self.refreshed and time.monotonic()-self.refreshed<60:
            progress(CACHED);return
        self.refreshed=time.monotonic()
        builtin={item["id"]:item for item in CATALOG}
        try:
            rows=remote_catalog(self.folder_parent,progress,cancel)
            checked=dict(builtin); stats={};remote={}
            for row in rows:
                if not isinstance(row,dict):continue
                try:
                    item=validate(row["package"])
                    identifier=item["id"]
                    if identifier in builtin:
                        if item!=builtin[identifier]:continue
                        raw=row.get("raw", "").encode("ascii")
                        if raw and decode(raw)!=item:continue
                        sig=b""
                    else:
                        key=verification_key(self.folder_parent)
                        raw=row["raw"].encode("ascii")
                        sig=base64.b64decode(row["signature"],validate=True)
                        if verify_community(raw,sig,key)!=item:continue
                    checked[identifier]=item
                    if raw:remote[identifier]=(raw,sig)
                    downloads=row.get("downloads",0);ratings=row.get("ratings",0);rating=row.get("rating",0)
                    stats[identifier]=(max(0,min(2**31-1,int(downloads))),max(0,min(2**31-1,int(ratings))),max(0,min(5,float(rating or 0))),max(0,int(row.get("published_at",0))))
                except (KeyError,ValueError,TypeError,OSError,subprocess.SubprocessError):continue
            self.catalog=checked;self.stats=stats;self.remote=remote
        except Exception:
            # Local state is usable even if a configured online service fails.
            progress(CACHED);return

    def download(self,item,progress=noop,cancel=None):
        """A new HTTPS request, never install unverified or substituted remote bytes."""
        identifier=item["id"]
        builtin=next((x for x in CATALOG if x["id"]==identifier),None)
        origin=endpoint(self.folder_parent)
        metadata=self.remote.get(identifier)
        if not origin or not metadata:
            if builtin==item:
                progress(LOCAL);return item,False
            raise ValueError("Remote package unavailable; refresh the store")
        expected,sig=metadata
        progress(PACKAGE_CONNECT)
        try:
            raw,headers=fetch_bytes(origin+"/api/apps/"+identifier+"/package?version="+str(item["version"]),MAX_PACKAGE,PACKAGE_RECEIVE,progress,cancel)
        except Exception:
            if builtin==item and not (cancel and cancel.is_set()):
                progress(LOCAL);return item,False
            raise
        progress(PACKAGE_VERIFY,len(raw),len(raw),0)
        if hashlib.sha256(raw).hexdigest()!=hashlib.sha256(expected).hexdigest() or raw!=expected or headers.get("X-Pi84-SHA256")!=hashlib.sha256(raw).hexdigest():
            raise ValueError("Downloaded package differs from verified catalog")
        if sig:
            key=verification_key(self.folder_parent)
            if base64.b64decode(headers.get("X-Pi84-Signature",""),validate=True)!=sig or verify_community(raw,sig,key)!=item:
                raise ValueError("Package signature invalid")
        elif builtin!=item or decode(raw)!=builtin:
            raise ValueError("Untrusted app package")
        return item,True

    def record_download(self,item):
        try:
            origin=endpoint(self.folder_parent)
            if not origin:return
            path=self.folder/"device-token"
            if not path.exists():
                fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                with os.fdopen(fd,"w") as f:f.write(secrets.token_hex(24));f.flush();os.fsync(f.fileno())
            token=config_file(path,128).decode("ascii")
            import requests
            with requests.post(origin+"/api/apps/"+item["id"]+"/download",
                               json={"device":token},timeout=(2,3),allow_redirects=False) as response:
                pass
        except Exception:return

    def installed(self):
        # Use only known package names, never walk arbitrary app paths.
        found={}
        for path in self.folder.glob("*.json"):
            try:
                if path.is_symlink() or path.stat().st_size>MAX_PACKAGE:continue
                item=decode(path.read_bytes())
                if path.name==item["id"]+".json":found[item["id"]]=item
            except (ValueError,OSError):continue
        return found

    def install(self, item):
        raw=encode(item)
        before=self.installed()
        used=sum(len(encode(v)) for v in before.values())-len(encode(before[item["id"]])) if item["id"] in before else sum(len(encode(v)) for v in before.values())
        if (item["id"] not in before and len(before)>=MAX_APPS) or used+len(raw)>APP_BUDGET or shutil.disk_usage(self.folder).free<16*1024*1024+len(raw):
            raise ValueError("Not enough app storage")
        if item["id"] in before and before[item["id"]]["version"]>item["version"]:
            raise ValueError("App downgrade not allowed")
        fd,name=tempfile.mkstemp(prefix=".install-",dir=self.folder)
        try:
            with os.fdopen(fd,"wb") as out:
                out.write(raw);out.flush();os.fsync(out.fileno())
            replace_synced(name,self.folder/(item["id"]+".json"))
        finally:Path(name).unlink(missing_ok=True)

    def uninstall(self, item):
        (self.folder/(item["id"]+".json")).unlink(missing_ok=True)
        from .durability import sync_dir
        sync_dir(self.folder)

class Game:
    def __init__(self, package):
        self.package=validate(package)
        self.tiles=list("".join(package["board"]))
        self.position=self.tiles.index("S")
        self.tiles[self.position]="."
        self.moves=0;self.won=False

    def step(self, direction):
        if direction not in range(4):raise ValueError("Invalid move")
        if self.won:return
        dx,dy=((0,-1),(0,1),(-1,0),(1,0))[direction]
        x,y=self.position%10+dx,self.position//10+dy
        if not(0<=x<10 and 0<=y<8):return
        i=y*10+x
        if self.tiles[i]=="#":return
        self.position=i;self.moves=min(self.moves+1,65535)
        if self.tiles[i]=="*":self.tiles[i]="."
        self.won=self.tiles[i]=="G" and "*" not in self.tiles

    def frame(self):
        tiles=[{".":0,"#":1,"G":4,"*":5}[c] for c in self.tiles]
        tiles[self.position]=3
        return bytes([1,10,8,*tiles])
    def status(self):
        return f"{self.package['name']}\n"+("You won!" if self.won else f"Moves: {self.moves}   Stars left: {self.tiles.count('*')}")

def store_for(session):
    if not getattr(session,"community",None):
        session.community=Store(session.cfg.path.parent)
    return session.community

STORE, MY_APPS, STORAGE, POPULAR, RATED, NEWEST = 9,10,11,14,15,16
DETAIL, INSTALL, RUN, REMOVE, MOVE = 9,10,11,12,13

def progress_for(session,frame,cancel):
    # Older calculators ignore these frames; avoid extra traffic to them.
    enabled=bool(getattr(session,"reported_slot",None) and session.reported_slot[1]>=0x601)
    def progress(phase,done=0,total=0,rate=0):
        if enabled:session.emit(p.APP_PROGRESS,frame.request,struct.pack("<BIII",phase,done,total,rate),cancel)
    return progress,enabled

def finish_animation(start,cancel,progress,enabled):
    if enabled:
        progress(COMPLETE)
        cancel.wait(max(0,1.0-(time.monotonic()-start)))

def panel(session,frame,cancel,kind,page):
    progress,enabled=progress_for(session,frame,cancel)
    store=store_for(session)
    if kind==STORAGE:progress(STORAGE_SCAN)
    installed=store.installed()
    is_store=kind in (STORE,POPULAR,RATED,NEWEST)
    if is_store:store.refresh(progress,cancel,force=page==0 and kind==STORE)
    rows=list(store.catalog.values()) if is_store else list(installed.values())
    sort={POPULAR:0,RATED:2,NEWEST:3}
    if kind in sort:rows.sort(key=lambda x:(-store.stats.get(x["id"],(0,0,0,0))[sort[kind]],x["name"]))
    else:rows.sort(key=(lambda x:-len(encode(x))) if kind==STORAGE else lambda x:x["name"])
    session.app_rows={i+1:item for i,item in enumerate(rows)}
    start=page*6
    session.emit(p.TOOL_BEGIN,frame.request,struct.pack("<BHB",kind,page,int(start+6<len(rows))),cancel)
    for i,item in enumerate(rows[start:start+6],start+1):
        stats=store.stats.get(item["id"],(0,0,0,0))
        old=installed.get(item["id"])
        state=2 if old and old["version"]<item["version"] else int(old is not None)
        status=f"{len(encode(item))} B" if kind==STORAGE else f"{stats[0]} DL" if kind==POPULAR else f"{stats[2]:.1f} stars ({stats[1]})" if kind==RATED else ("Update available" if state==2 else "Installed" if state else "Free")
        session.emit(p.TOOL_ROW,frame.request,struct.pack("<II",i,state)+
                     (item["name"]+"\n"+status+" | "+item["description"]).encode("ascii")[:118],cancel)

def action(session,frame,cancel,kind,data):
    store=store_for(session)
    req=frame.request
    progress,enabled=progress_for(session,frame,cancel);started=time.monotonic()
    if kind==MOVE:
        if len(data)!=1 or not getattr(session,"app_game",None):raise ValueError("No game running")
        session.app_game.step(data[0]);game=session.app_game
    else:
        if len(data)!=4:raise ValueError("Invalid app selection")
        item=getattr(session,"app_rows",{}).get(struct.unpack("<I",data)[0])
        if item is None:raise ValueError("Refresh apps")
        if kind==INSTALL:
            # Only catalog packages, not arbitrary client content.
            if item["id"] not in store.catalog:raise ValueError("App not in catalog")
            selected=store.catalog[item["id"]]
            if selected!=item:raise ValueError("App changed; refresh catalog")
            package,downloaded=store.download(selected,progress,cancel)
            if cancel.is_set():return
            progress(INSTALL_DISK)
            store.install(package)
            finish_animation(started,cancel,progress,enabled)
            if downloaded and not cancel.is_set():store.record_download(package)
        elif kind==REMOVE:
            progress(REMOVE_DISK)
            store.uninstall(item)
            finish_animation(started,cancel,progress,enabled)
        elif kind==RUN:
            installed=store.installed()
            if item["id"] not in installed:raise ValueError("Install the app first")
            session.app_game=Game(installed[item["id"]]);game=session.app_game
        elif kind!=DETAIL:raise ValueError("Invalid app operation")
        if kind!=RUN:
            installed=item["id"] in store.installed()
            session.emit(p.APP_VIEW,req,bytes([0,8,8,*[int(c) for c in "".join(item["icon"])]]),cancel)
            session.emit(p.TOOL_TEXT,req,(item["name"]+"\n"+item["description"]+"\nBy "+item["author"]+f" | v{item['version']} | {len(encode(item))} B\nPermissions: none\n"+("Installed" if installed else "Not installed")).encode("ascii"),cancel)
            return
    session.emit(p.APP_VIEW,req,game.frame(),cancel)
    session.emit(p.TOOL_TEXT,req,game.status().encode("ascii"),cancel)
