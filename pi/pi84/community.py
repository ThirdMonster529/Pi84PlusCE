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
from . import protocol as p, sdk2, official_apps, app_broker, native_store, native_runtime

DEFAULT_CATALOG = "https://pi84-community-store.thirdmonster141.workers.dev"
# Owner-supplied raw Ed25519 public key, pinned by the signed firmware.
# Separate from the official OTA firmware signing key.
OFFICIAL_COMMUNITY_KEY = "vfOjioE0JGOjUF52r9QkA9hRlGHRz/wT2IbCvn5Rs9M="
ED25519_SPKI_PREFIX = bytes.fromhex("302a300506032b6570032100")
MAX_PACKAGE = 8192
MAX_CATALOG_PAGE = 64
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
    if not isinstance(package["id"],str) or not ID.fullmatch(package["id"]) or package["id"].startswith(("official-","dev-")):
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
    verify_signature(raw,signature,key)
    return package

def verify_signature(raw,signature,key):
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
    return True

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
        for chunk in response.iter_content(16384):
            if cancel and cancel.is_set():raise ValueError("Cancelled")
            if time.monotonic()-start>(45 if maximum>512*1024 else 15):raise ValueError("App download timed out")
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
    if type(rows) is not list or len(rows)>MAX_CATALOG_PAGE:raise ValueError("Invalid catalog rows")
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
        self.v2=sdk2.Repository(self.folder_parent)
        self.native=native_store.Repository(self.folder_parent)
        self.v2_remote={}
        self.official_file=self.folder_parent/"official-apps.json"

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

    def refresh_v2(self,progress=noop,cancel=None):
        origin=endpoint(self.folder_parent)
        if not origin:return
        try:
            checked={};stats={};after=""
            # Bounded catalog browsing, not an installed-app limit.
            for _ in range(16):
                from urllib.parse import urlencode
                raw,_=fetch_bytes(origin+"/api/v2/catalog?"+urlencode({"after":after}),256*1024,CATALOG_RECEIVE,progress,cancel)
                rows=json.loads(raw)
                if type(rows) is not list or len(rows)>64:raise ValueError("Invalid SDK 2 catalog")
                for row in rows:
                    item=sdk2.validate_summary(row["package"])
                    if item["id"] in self.catalog:continue
                    if type(row["size"]) is not int or not 0<row["size"]<=item["allocation"] or not re.fullmatch("[a-f0-9]{64}",row["sha256"]):continue
                    sig=base64.b64decode(row["signature"],validate=True)
                    if len(sig)!=64:continue
                    checked[item["id"]]={**item,"source":"community","size":row["size"],"sha256":row["sha256"],"signature":row["signature"]}
                    stats[item["id"]]=(int(row.get("downloads") or 0),int(row.get("ratings") or 0),float(row.get("rating") or 0),int(row.get("published_at") or 0))
                if len(rows)<64:break
                next_id=rows[-1]["package"]["id"]
                if next_id<=after:raise ValueError("Catalog pagination")
                after=next_id
            self.v2_remote=checked;self.stats.update(stats)
        except Exception:progress(CACHED)

    def official_installed(self):
        try:
            raw=sdk2.read_private(self.official_file,4096)
            ids=json.loads(raw)
            if type(ids) is not list:raise ValueError("Invalid official list")
            return {r["id"]:r for r in official_apps.ITEMS if r["id"] in ids}
        except FileNotFoundError:return {}

    def set_official(self,item,install):
        if item not in official_apps.ITEMS:raise ValueError("Unknown official app")
        with sdk2.storage_lock(self.folder_parent):
            ids=set(self.official_installed())
            if install:ids.add(item["id"])
            else:ids.discard(item["id"])
            sdk2.atomic(self.official_file,json.dumps(sorted(ids)).encode())

    def all_installed(self):
        return {**self.installed(),**self.v2.list(),**self.official_installed(),**self.native.list()}

    def all_catalog(self):
        return {**self.catalog,**self.v2_remote,**{r["id"]:r for r in official_apps.ITEMS},**self.native.catalog()}

    def install_v2(self,item,progress=noop,cancel=None):
        if item.get("source")==native_store.SOURCE:
            self.native.download(item,progress,cancel);return False
        if item.get("source")=="official":
            progress(LOCAL);self.set_official(item,True);return False
        chosen=self.v2_remote.get(item["id"])
        if not chosen or chosen!=item:raise ValueError("App changed; refresh catalog")
        origin=endpoint(self.folder_parent)
        sdk2.reserve(self.folder_parent,item["size"]+4096)
        progress(PACKAGE_CONNECT)
        raw,headers=fetch_bytes(origin+"/api/v2/apps/"+item["id"]+"/package?version="+str(item["version"]),item["size"],PACKAGE_RECEIVE,progress,cancel)
        progress(PACKAGE_VERIFY,len(raw),len(raw),0)
        sha=hashlib.sha256(raw).hexdigest()
        if len(raw)!=item["size"] or sha!=item["sha256"] or headers.get("X-Pi84-SHA256")!=sha or headers.get("X-Pi84-Signature")!=item["signature"]:raise ValueError("App download integrity mismatch")
        package=sdk2.loads(raw)
        if sdk2.summary(package)!={k:item[k] for k in sdk2.SUMMARY_KEYS}:raise ValueError("App metadata changed")
        if cancel and cancel.is_set():return False
        if item["id"] in self.installed():raise ValueError("Remove the legacy app before installing SDK 2")
        progress(INSTALL_DISK)
        self.v2.install(raw,base64.b64decode(item["signature"],validate=True),allow_permissions=True)
        return True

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
            with requests.post(origin+("/api/v2/apps/" if item.get("sdk")==2 else "/api/apps/")+item["id"]+"/download",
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
        with sdk2.storage_lock(self.folder_parent):
            sdk2.reserve(self.folder,len(raw))
            # No fixed install count. Legacy games retain their strict 8 KiB schema.
            if self.v2._path("community",item["id"]).exists():raise ValueError("App ID already used by SDK 2")
            path=self.folder/(item["id"]+".json")
            if path.exists():
                old=decode(config_file(path,MAX_PACKAGE))
                if old["version"]>item["version"] or old["version"]==item["version"] and old!=item:raise ValueError("App downgrade or replacement without version increase")
            sdk2.atomic(path,raw)

    def uninstall(self, item):
        with sdk2.storage_lock(self.folder_parent):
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

STORE, MY_APPS, STORAGE, POPULAR, RATED, NEWEST, STORAGE_SUMMARY, BLUETOOTH, VERIFIED, UPDATES = 9,10,11,14,15,16,17,18,19,20
DETAIL, INSTALL, RUN, REMOVE, MOVE, SELECT, INPUT, REMOVE_DATA, UPDATE_ALL, NATIVE_BACK, NATIVE_REFRESH = 9,10,11,12,13,14,15,16,17,18,19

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

def modern(session):
    return bool(getattr(session,"reported_slot",None) and session.reported_slot[1]>=0x700)

def native_wire(session):
    return bool(getattr(session,"reported_slot",None) and session.reported_slot[1]>=0x701)

def music_wire(session):
    return bool(getattr(session,"reported_slot",None) and session.reported_slot[1]>=0x702)

def size_of(item):
    return item.get("size",0) if item.get("sdk")==2 else len(encode(item))

def storage_summary(store):
    # Disk usage is authoritative. Categorize allocated blocks, not nominal file sizes.
    def blocks(path):
        total=0
        for dirpath,dirs,files in os.walk(path,followlinks=False):
            for name in files:
                try:
                    st=(Path(dirpath)/name).lstat()
                    if stat.S_ISREG(st.st_mode):total+=st.st_blocks*512
                except OSError:pass
        return total
    disk=shutil.disk_usage(store.folder_parent)
    apps=blocks(store.folder)+blocks(store.v2.folder)+blocks(store.native.folder)
    data=blocks(store.v2.data)+blocks(store.native.data)
    used=disk.total-disk.free
    apps=min(apps,used);data=min(data,used-apps)
    other=used-apps-data
    return (disk.total,other,apps,data,disk.free)

def render_screen(session,frame,cancel,*,poll=False):
    title,body,buttons,entry=session.app_game.view()
    if native_wire(session) and isinstance(session.app_game,official_apps.Official):
        g=session.app_game
        nested=g.nested if isinstance(g,native_runtime.NativeApp) else bool(g.pending or g.confirm or g.result is not None or g.list_kind)
        session.emit(p.APP_VIEW,frame.request,bytes([4,int(entry),int(nested)])+g.name.encode("ascii","replace")[:40],cancel)
    else:
        session.emit(p.APP_VIEW,frame.request,bytes([2,int(entry)]),cancel)
    session.emit(p.TOOL_BEGIN,frame.request,struct.pack("<BHB",13,0,0),cancel)
    for i,label in enumerate(buttons):
        session.emit(p.TOOL_ROW,frame.request,struct.pack("<II",i,0)+str(label).encode("ascii","replace")[:40],cancel)
    text=(body if music_wire(session) and isinstance(session.app_game,native_runtime.NativeApp) and session.app_game.now_playing else title+"\n"+body).encode("ascii","replace")[:480]
    session.emit(p.TOOL_TEXT,frame.request,text,cancel)
    g=session.app_game
    if music_wire(session) and isinstance(g,native_runtime.NativeApp) and g.now_playing:
        art=g.art
        if not isinstance(art,bytes) or len(art)!=4096 or any(v<16 or v>231 for v in art):art=None
        # 0 clears stale art, 1 starts a complete 64x64 image, 2 retains the
        # previously completed image on an unchanged metadata-only poll.
        mode=0 if art is None else 2 if poll and art==g.art_sent else 1
        session.emit(p.APP_VIEW,frame.request,bytes((6,int(g.can_poll),mode)),cancel)
        if mode==1:
            for offset in range(0,len(art),768):
                if cancel.is_set():return
                session.emit(p.APP_VIEW,frame.request,bytes((7,))+struct.pack("<H",offset)+art[offset:offset+768],cancel)
        if not cancel.is_set():g.art_sent=art

def panel(session,frame,cancel,kind,page):
    progress,enabled=progress_for(session,frame,cancel)
    store=store_for(session)
    session.app_game=None
    if kind==BLUETOOTH:
        if not modern(session):raise ValueError("Update calculator first")
        session.app_game=official_apps.Official({"id":"official-bluetooth","name":"Bluetooth"},store.folder_parent,store.v2)
        render_screen(session,frame,cancel);return
    if kind==STORAGE_SUMMARY:
        if not modern(session):raise ValueError("Update calculator first")
        progress(STORAGE_SCAN)
        values=storage_summary(store)
        # MiB values fit uint32 even on large SD cards.
        session.emit(p.APP_VIEW,frame.request,bytes([3])+struct.pack("<5I",*(min(2**32-1,v//1048576) for v in values)),cancel)
        return
    if kind==STORAGE:progress(STORAGE_SCAN)
    installed=store.all_installed() if modern(session) else store.installed()
    is_store=kind in (STORE,POPULAR,RATED,NEWEST,VERIFIED,UPDATES)
    if is_store and kind!=VERIFIED:
        store.refresh(progress,cancel,force=page==0 and kind==STORE)
        if modern(session) and page==0:store.refresh_v2(progress,cancel)
    if is_store and music_wire(session) and page==0:store.native.refresh(progress,cancel,force=kind in (STORE,VERIFIED))
    catalog=store.all_catalog() if modern(session) else store.catalog
    rows=list(catalog.values()) if is_store else list(installed.values())
    if not music_wire(session):rows=[i for i in rows if i.get("source")!=native_store.SOURCE]
    if kind==VERIFIED:rows=[i for i in rows if i.get("source") in ("official",native_store.SOURCE)]
    if kind==UPDATES:rows=[i for i in rows if i["id"] in installed and installed[i["id"]]["version"]<i["version"]]
    sort={POPULAR:0,RATED:2,NEWEST:3}
    if kind in sort:rows.sort(key=lambda x:(-store.stats.get(x["id"],(0,0,0,0))[sort[kind]],x["name"]))
    else:rows.sort(key=(lambda x:-size_of(x)) if kind==STORAGE else lambda x:x["name"])
    session.app_rows={i+1:item for i,item in enumerate(rows)}
    start=page*6
    session.emit(p.TOOL_BEGIN,frame.request,struct.pack("<BHB",kind,page,int(start+6<len(rows))),cancel)
    for i,item in enumerate(rows[start:start+6],start+1):
        stats=store.stats.get(item["id"],(0,0,0,0));old=installed.get(item["id"])
        state=2 if old and old["version"]<item["version"] else int(old is not None)
        # Installed apps always launch the exact locally verified version.
        # Updates are reviewed in the separate store updates panel.
        if kind==MY_APPS:state=1
        status=f"{size_of(item)} B" if kind==STORAGE else f"{stats[0]} DL" if kind==POPULAR else f"{stats[2]:.1f} stars ({stats[1]})" if kind==RATED else ("Update available" if state==2 else "Installed" if state else "Free")
        if item.get("source") in ("official",native_store.SOURCE):status="Verified | "+status
        elif item.get("source")=="developer":status="Local dev | "+status
        session.emit(p.TOOL_ROW,frame.request,struct.pack("<II",i,state)+(item["name"]+"\n"+status+" | "+item["description"]).encode("ascii")[:118],cancel)
        if native_wire(session):
            session.emit(p.APP_VIEW,frame.request,bytes([5,i-start-1,*[int(v) for v in "".join(item["icon"])]]),cancel)

def action(session,frame,cancel,kind,data):
    store=store_for(session);req=frame.request
    progress,enabled=progress_for(session,frame,cancel);started=time.monotonic()
    if kind==NATIVE_REFRESH:
        game=getattr(session,"app_game",None)
        if data or not music_wire(session) or not isinstance(game,native_runtime.NativeApp) or not game.now_playing:
            raise ValueError("No music player running")
        game.refresh()
        render_screen(session,frame,cancel,poll=True);return
    if kind in (SELECT,INPUT,NATIVE_BACK):
        game=getattr(session,"app_game",None)
        if not modern(session) or not isinstance(game,(sdk2.Screen,official_apps.Official)):raise ValueError("No app running")
        if kind==NATIVE_BACK:
            if data or not native_wire(session) or not isinstance(game,official_apps.Official):raise ValueError("Invalid native navigation")
            game.back();render_screen(session,frame,cancel);return
        try:
            if kind==SELECT:
                if len(data)!=1:raise ValueError("Invalid selection")
                game.select(data[0])
            else:game.input(data.decode("ascii"))
        except Exception as exc:
            if not isinstance(game,official_apps.Official):raise ValueError("App request failed") from None
            # Keep trusted native errors visible without including provider responses,
            # contact details, mail credentials or arbitrary exception strings.
            from .mail_client import MailError
            message=str(exc) if isinstance(exc,(official_apps.AppError,MailError)) else (
                {"messages":"Check phone selection, Bluetooth permissions and input. Check phone before retrying.",
                 "contacts":"Phone contacts unavailable. Check pairing and Sync Contacts.",
                 "bluetooth":"Bluetooth unavailable. See Help > Connections.",
                 "email":"Mail unavailable. Check Local dashboard setup and Wi-Fi.",
                 "chess":"Chess request rejected. Check account, game and move.",
                 "home":"Device request failed. Verify HTTPS, token and permitted entity.",
                 "weather":"Weather unavailable. Check Wi-Fi and city."}.get(game.id,"App request failed. See Help & Setup."))
            game.back();game.result=message
        render_screen(session,frame,cancel);return
    if kind==UPDATE_ALL:
        if data or not modern(session):raise ValueError("Invalid update request")
        # Only update versions with no new permissions; individual update must
        # display any changed permission list for explicit confirmation.
        installed=store.all_installed()
        n=0
        for item in getattr(session,"app_rows",{}).values():
            old=installed.get(item["id"])
            if cancel.is_set():break
            if not old or old["version"]>=item["version"] or set(item.get("permissions",[]))-set(old.get("permissions",[])):continue
            if item.get("sdk")==2:store.install_v2(item,progress,cancel)
            else:
                package,_=store.download(item,progress,cancel)
                if cancel.is_set():break
                store.install(package)
            n+=1
        session.emit(p.TOOL_TEXT,req,f"Updated {n} apps. Review new permissions individually.".encode(),cancel);return
    if kind==MOVE:
        game=getattr(session,"app_game",None)
        if len(data)!=1 or not isinstance(game,Game):raise ValueError("No game running")
        game.step(data[0])
    else:
        if len(data)!=4:raise ValueError("Invalid app selection")
        item=getattr(session,"app_rows",{}).get(struct.unpack("<I",data)[0])
        if item is None:raise ValueError("Refresh apps")
        advanced=item.get("sdk")==2
        if advanced and not modern(session) or item.get("source")==native_store.SOURCE and not music_wire(session):raise ValueError("Update calculator first")
        if kind==INSTALL:
            selected=(store.all_catalog() if modern(session) else store.catalog).get(item["id"])
            if selected!=item:raise ValueError("App changed; refresh catalog")
            if advanced:
                downloaded=store.install_v2(item,progress,cancel)
            else:
                package,downloaded=store.download(item,progress,cancel)
                if cancel.is_set():return
                progress(INSTALL_DISK);store.install(package)
            if cancel.is_set():return
            finish_animation(started,cancel,progress,enabled)
            if downloaded and not cancel.is_set():store.record_download(item)
        elif kind in (REMOVE,REMOVE_DATA):
            progress(REMOVE_DISK)
            if advanced:
                if item.get("source")==native_store.SOURCE:
                    row=store.native.list().get(item["id"])
                    if row:store.native.remove(row,keep_data=kind!=REMOVE_DATA)
                elif item.get("source")=="official":
                    store.set_official(item,False)
                    if kind==REMOVE_DATA:
                        with sdk2.storage_lock(store.folder_parent):(store.v2.data/(item["id"]+".json")).unlink(missing_ok=True)
                else:
                    row=store.v2.list().get(item["id"])
                    if row:store.v2.remove(row,keep_data=kind!=REMOVE_DATA)
            else:store.uninstall(item)
            finish_animation(started,cancel,progress,enabled)
        elif kind==RUN:
            installed=store.all_installed() if modern(session) else store.installed()
            row=installed.get(item["id"])
            if row is None:raise ValueError("Install the app first")
            if advanced:
                if row.get("source")==native_store.SOURCE:game=native_runtime.NativeApp(row,store.folder_parent,store.native,store.native.load(row))
                elif row.get("source")=="official":game=official_apps.open_official(row,store.folder_parent,store.v2,music_wire(session))
                else:game=sdk2.Screen(store.v2.load(row),store.v2,row["data_id"],app_broker.query)
                session.app_game=game;render_screen(session,frame,cancel);return
            session.app_game=Game(row);game=session.app_game
        elif kind!=DETAIL:raise ValueError("Invalid app operation")
        if kind!=RUN:
            installed=item["id"] in (store.all_installed() if modern(session) else store.installed())
            session.emit(p.APP_VIEW,req,bytes([0,8,8,*[int(c) for c in "".join(item["icon"])]]),cancel)
            perms=", ".join(item.get("permissions",[])) or "none"
            session.emit(p.TOOL_TEXT,req,(item["name"]+"\n"+item["description"]+"\nBy "+item["author"]+f" | v{item['version']} | {size_of(item)} B\nPermissions: "+perms+"\n"+("Installed" if installed else "Not installed")).encode("ascii"),cancel)
            return
    session.emit(p.APP_VIEW,req,game.frame(),cancel)
    session.emit(p.TOOL_TEXT,req,game.status().encode("ascii"),cancel)
