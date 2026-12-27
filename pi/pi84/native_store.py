"""Independent official native Python package trust and private storage.

Only the dedicated official-native key pinned in the signed runtime is accepted;
never firmware, community/developer keys or app-controlled URLs.
The root Pi84 process treats downloaded Python strictly as opaque data.
"""
import base64
import hashlib
import json
import os
import re
import stat
import time
from pathlib import Path
from . import sdk2
from .native_public import NATIVE_PUBLIC_KEY_BASE64


ABI = 1
MAX_PACKAGE = 20 * 1024 * 1024  # transport safety ceiling, not SDK allocation
MAX_CATALOG = 512 * 1024
HEADER_LIMIT = 4096
NATIVE_ID = re.compile(r"official-native-[a-z][a-z0-9-]{0,14}\Z")
DIGEST = re.compile(r"[a-f0-9]{64}\Z")
PERMISSIONS = {"paired-phone-media", "optional-artwork"}
DOMAIN = b"PI84-NATIVE-APP-V1\n"
KEY_PREFIX = bytes.fromhex("302a300506032b6570032100")
META_KEYS = {"id","name","version","description","author","icon","permissions","abi","size","sha256"}
SOURCE = "official-native"
OFFICIAL_REPO = "ThirdMonster529/Pi84PlusCE"
ORIGIN = "https://raw.githubusercontent.com/"+OFFICIAL_REPO+"/native-store"


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")


def parse(raw):
    return json.loads(raw, object_pairs_hook=sdk2.unique, parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Invalid JSON number")))


def metadata(m):
    if type(m) is not dict or set(m) != META_KEYS:
        raise ValueError("Invalid native manifest")
    if type(m["id"]) is not str or not NATIVE_ID.fullmatch(m["id"]):
        raise ValueError("Invalid official native identity")
    if type(m["abi"]) is not int or m["abi"] != ABI:
        raise ValueError("Native ABI not supported; update Pi84")
    if type(m["version"]) is not int or not 1 <= m["version"] <= 65535:
        raise ValueError("Invalid native app version")
    for field,maximum in (("name",40),("description",78),("author",32)):
        sdk2.label(m[field],maximum)
    if m["author"] != "Pi84":
        raise ValueError("Invalid official native publisher")
    if type(m["icon"]) is not list or len(m["icon"]) != 8 or any(type(x) is not str or not re.fullmatch("[0-7]{8}",x) for x in m["icon"]):
        raise ValueError("Invalid native icon")
    perms=m["permissions"]
    if type(perms) is not list or any(type(v) is not str or v not in PERMISSIONS for v in perms) or len(set(perms))!=len(perms):
        raise ValueError("Invalid native permissions")
    if "optional-artwork" in perms and "paired-phone-media" not in perms:
        raise ValueError("Artwork requires media permission")
    if type(m["size"]) is not int or not 1 <= m["size"] <= MAX_PACKAGE or type(m["sha256"]) is not str or not DIGEST.fullmatch(m["sha256"]):
        raise ValueError("Invalid native content digest")
    return m


def ed25519_raw(pem):
    lines=pem.strip().splitlines()
    if len(lines)<3 or lines[0]!=b"-----BEGIN PUBLIC KEY-----" or lines[-1]!=b"-----END PUBLIC KEY-----":
        raise ValueError("Invalid Ed25519 public key")
    der=base64.b64decode(b"".join(lines[1:-1]),validate=True)
    if len(der)!=44 or not der.startswith(KEY_PREFIX):
        raise ValueError("Invalid Ed25519 public key")
    return der[12:]


def pinned_raw():
    from .community import OFFICIAL_COMMUNITY_KEY
    raw=base64.b64decode(NATIVE_PUBLIC_KEY_BASE64,validate=True)
    if len(raw)!=32 or raw==base64.b64decode(OFFICIAL_COMMUNITY_KEY,validate=True):
        raise ValueError("Dedicated official-native key not provisioned")
    return raw


def verification_key(root=None):
    # Publisher may validate against the signed-source pin without device
    # state. A deployed Pi additionally requires official OTA provenance and
    # refuses any coincidence with the existing firmware key.
    from .community import config_file
    raw=pinned_raw()
    if root is not None:
        root=Path(root)
        cfg=parse(config_file(root/"ota.json",4096))
        if cfg!={"repo":OFFICIAL_REPO}:
            raise ValueError("Official firmware trust required for native apps")
        ota=ed25519_raw(config_file(root/"ota-public.pem",4096))
        if raw==ota:
            raise ValueError("Official-native key must differ from firmware key")
    return b"-----BEGIN PUBLIC KEY-----\n"+base64.b64encode(KEY_PREFIX+raw)+b"\n-----END PUBLIC KEY-----\n"


def authenticated(row, root):
    from .community import verify_signature
    if type(row) is not dict or set(row)!={"manifest","signature"}:
        raise ValueError("Invalid signed native catalog row")
    m=metadata(row["manifest"])
    if type(row["signature"]) is not str:
        raise ValueError("Native signature missing")
    sig=base64.b64decode(row["signature"],validate=True)
    verify_signature(DOMAIN+canonical(m),sig,verification_key(root))
    return m


def manifest_digest(m):
    return hashlib.sha256(canonical(m)).hexdigest()


def verify_code(m, code):
    if type(code) is not bytes or len(code)!=m["size"] or hashlib.sha256(code).hexdigest()!=m["sha256"]:
        raise ValueError("Native package integrity mismatch")
    # The executable is never imported or compiled in the privileged process.
    # Code validity is verified by the separate isolated Python worker.
    if b"\x00" in code:
        raise ValueError("Native package must be a Python source file")
    code.decode("utf-8")
    return code


def display(row):
    m=row["manifest"]
    return {**m,"sdk":2,"source":SOURCE,"publisher":"pi84-native","original_id":m["id"],
            "signature":row["signature"]}


def identity(s):
    if type(s) is not str or not NATIVE_ID.fullmatch(s):
        raise ValueError("Invalid native app ID")
    return s


class Repository:
    def __init__(self,root):
        self.root=Path(root)
        self.folder=sdk2.private_dir(self.root/"native-apps")
        self.floor=sdk2.private_dir(self.root/"native-version-floor")
        self.data=sdk2.private_dir(self.root/"native-app-data")
        self.remote={}
        self.refreshed=0

    def path(self,identifier):
        return self.folder/(identity(identifier)+".app")

    def _floor(self,identifier):
        try:
            v=parse(sdk2.read_private(self.floor/(identity(identifier)+".json"),1024))
        except FileNotFoundError:
            return None
        if type(v) is not dict or set(v)!={"version","sha256"} or type(v["version"]) is not int or not 1<=v["version"]<=65535 or not DIGEST.fullmatch(v["sha256"]):
            raise ValueError("Invalid native version record")
        return v

    def _read(self,path,with_code=False):
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"rb") as f:
            info=os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or info.st_nlink!=1 or info.st_mode&0o077:
                raise ValueError("Unsafe native app file")
            header=f.readline(HEADER_LIMIT+1)
            if len(header)>HEADER_LIMIT or not header.endswith(b"\n"):
                raise ValueError("Native package header")
            row=parse(header)
            m=authenticated(row,self.root)
            if path.name!=m["id"]+".app" or info.st_size!=len(header)+m["size"]:
                raise ValueError("Native identity/size changed")
            code=None
            if with_code:
                code=verify_code(m,f.read(m["size"]+1))
            return row,code

    def list(self):
        result={}
        try:verification_key(self.root)
        except (ValueError,OSError,TypeError):return result
        for path in self.folder.glob("*.app"):
            try:
                row,_=self._read(path)
                m=row["manifest"];result[m["id"]]=display(row)
            except (OSError,ValueError,TypeError,KeyError):continue
        return result

    def load(self,item):
        row,code=self._read(self.path(item["id"]),True)
        if display(row)!=item:
            raise ValueError("Native package changed; reopen Apps")
        return code

    def refresh(self,progress,cancel,force=False):
        from . import community
        try:verification_key(self.root)
        except (ValueError,OSError,TypeError):
            self.remote={};return
        if not community.endpoint(self.root):
            self.remote={};return
        if not force and self.refreshed and time.monotonic()-self.refreshed<60:return
        self.refreshed=time.monotonic()
        try:
            progress(community.CATALOG_CONNECT)
            raw,_=community.fetch_bytes(ORIGIN+"/catalog.json",MAX_CATALOG,community.CATALOG_RECEIVE,progress,cancel)
            rows=parse(raw)
            if type(rows) is not list or len(rows)>256:raise ValueError("Invalid native catalog")
            checked={}
            for row in rows:
                if cancel and cancel.is_set():return
                try:
                    m=authenticated(row,self.root)
                    if m["id"] in checked:raise ValueError("Duplicate native app")
                    f=self._floor(m["id"])
                    if f and (m["version"]<f["version"] or m["version"]==f["version"] and manifest_digest(m)!=f["sha256"]):continue
                    checked[m["id"]]=row
                except (ValueError,TypeError,KeyError,OSError):continue
            self.remote=checked
        except Exception:
            progress(community.CACHED)

    def catalog(self):
        return {k:display(v) for k,v in self.remote.items()}

    def install(self,row,code):
        m=authenticated(row,self.root);verify_code(m,code)
        location=self.path(m["id"])
        with sdk2.storage_lock(self.root):
            floor=self._floor(m["id"])
            if floor and (m["version"]<floor["version"] or m["version"]==floor["version"] and manifest_digest(m)!=floor["sha256"]):
                raise ValueError("Native downgrade or same-version substitution refused")
            if location.exists() or location.is_symlink():
                previous,_=self._read(location)
                old=previous["manifest"]
                if m["version"]<old["version"] or m["version"]==old["version"] and row!=previous:
                    raise ValueError("Native package version must increase")
                if m["version"]==old["version"]:
                    try:
                        self._read(location,True);return
                    except ValueError:pass  # repair with the same signed bytes
            raw=canonical(row)+b"\n"+code
            sdk2.reserve(self.root,len(raw)+1024)
            # Save rollback floor first. A failed write can be retried with
            # the exact same version and digest; the old verified app remains.
            sdk2.atomic(self.floor/(m["id"]+".json"),canonical({"version":m["version"],"sha256":manifest_digest(m)}))
            sdk2.atomic(location,raw)

    def download(self,item,progress,cancel):
        from . import community
        if not community.endpoint(self.root):raise ValueError("Online app store disabled")
        row=self.remote.get(item["id"])
        if not row or display(row)!=item:
            raise ValueError("Native app changed; refresh Verified apps")
        m=authenticated(row,self.root)
        sdk2.reserve(self.root,m["size"]+HEADER_LIMIT+4096)
        progress(community.PACKAGE_CONNECT)
        url=ORIGIN+"/apps/"+m["id"]+"-v"+str(m["version"])+".py"
        code,_=community.fetch_bytes(url,m["size"],community.PACKAGE_RECEIVE,progress,cancel)
        progress(community.PACKAGE_VERIFY,len(code),len(code),0)
        verify_code(m,code)
        if cancel and cancel.is_set():return
        progress(community.INSTALL_DISK)
        self.install(row,code)

    def remove(self,item,keep_data=True):
        with sdk2.storage_lock(self.root):
            path=self.path(item["id"])
            row,_=self._read(path)
            if display(row)!=item:raise ValueError("Native app changed; refresh Apps")
            path.unlink();sdk2.sync_dir(self.folder)
            if not keep_data:
                (self.data/(identity(item["id"])+".json")).unlink(missing_ok=True)
                sdk2.sync_dir(self.data)

    def read_data(self,identifier):
        try:return parse(sdk2.read_private(self.data/(identity(identifier)+".json"),65536))
        except FileNotFoundError:return None

    def save_data(self,identifier,value):
        raw=canonical(value)
        if len(raw)>65536:raise ValueError("Native saved state exceeds 64 KiB")
        with sdk2.storage_lock(self.root):sdk2.atomic(self.data/(identity(identifier)+".json"),raw)
