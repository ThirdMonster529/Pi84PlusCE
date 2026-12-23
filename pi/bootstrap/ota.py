"""Stable root-owned OTA bootstrap. GitHub is transport, not the trust root."""
import hashlib
import json
import logging
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests
from release_format import ASSET, MANIFEST, SIGNATURE, MAX_ASSET, read_manifest, version_number, extract_runtime

LOG=logging.getLogger("pi84.ota")
REPO_RE=re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}")
STATE=Path("/var/lib/pi84")
RELEASES=Path("/opt/pi84-runtime")
CURRENT=Path("/opt/pi84-current")
CONFIG=STATE/"ota.json"
PUBLIC=STATE/"ota-public.pem"
PENDING=STATE/"ota-pending.json"
FAILED=STATE/"ota-failed.json"
POLICY="2"
# GitHub release redirects normally terminate at these GitHub-controlled asset hosts.
# Fail closed if a future CDN change introduces a different host; the installed
# runtime remains usable. No API tokens or credentials are sent during OTA.
DOWNLOAD_HOSTS=frozenset(("github.com","release-assets.githubusercontent.com",
                          "objects.githubusercontent.com","github-releases.githubusercontent.com"))
MAX_REDIRECTS=5


def validate_repo(repo):
    if not isinstance(repo,str) or not REPO_RE.fullmatch(repo) or any(x in (".","..") for x in repo.split("/")):
        raise ValueError("Invalid GitHub owner/repository.")
    return repo


def secure_dir(path):
    path=Path(path)
    st=path.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.geteuid() or st.st_mode & 0o022:
        raise ValueError("Unsafe OTA directory.")
    return path


def secure_bytes(path,maximum):
    """Read one bounded owner-controlled regular file without following links."""
    path=Path(path)
    secure_dir(path.parent)
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        st=os.fstat(fd)
        if (not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or
                st.st_mode & 0o022 or st.st_nlink!=1 or st.st_size>maximum):
            raise ValueError("Unsafe OTA trust/file metadata.")
        with os.fdopen(fd,"rb",closefd=False) as f:
            data=f.read(maximum+1)
        if len(data)>maximum:raise ValueError("Oversized OTA trust file.")
        return data
    finally:os.close(fd)


def canonical_public(data):
    """Return a canonical public PEM, validating Ed25519 rather than any key type."""
    if not data or len(data)>4096 or b"PRIVATE KEY" in data:
        raise ValueError("Expected an Ed25519 public key.")
    result=subprocess.run(["openssl","pkey","-pubin","-inform","PEM","-pubout"],
                          input=data,capture_output=True,timeout=5)
    if result.returncode:raise ValueError("Invalid OTA public key.")
    # Ed25519 SubjectPublicKeyInfo has the fixed DER OID 1.3.101.112,
    # no algorithm parameters, and exactly 32 public-key bytes.
    der=subprocess.run(["openssl","pkey","-pubin","-inform","PEM","-outform","DER","-pubout"],
                       input=result.stdout,capture_output=True,timeout=5)
    prefix=bytes.fromhex("302a300506032b6570032100")
    if der.returncode or len(der.stdout)!=44 or not der.stdout.startswith(prefix):
        raise ValueError("Expected an Ed25519 public key.")
    return result.stdout


def load_trust(config=CONFIG,public=PUBLIC):
    config,public=Path(config),Path(public)
    # A fresh local installation has neither file. An incomplete or unsafe
    # configuration is an error, not a reason to fallback to another key.
    if not config.exists() and not config.is_symlink() and not public.exists() and not public.is_symlink():
        return None
    cfg=json.loads(secure_bytes(config,4096))
    if not isinstance(cfg,dict) or set(cfg)!={"repo"}:raise ValueError("Invalid OTA configuration.")
    return validate_repo(cfg["repo"]),canonical_public(secure_bytes(public,4096))


def inventory(root, *, allow_cache=False):
    """Compare the complete executable tree, not just selected source files.
    In particular, Python may execute cached bytecode instead of the signed
    source. A freshly staged runtime must not have __pycache__ or extra files.
    """
    root=secure_dir(root)
    files={}
    for path in sorted(root.rglob("*")):
        name=path.relative_to(root).as_posix()
        st=path.lstat()
        if st.st_uid!=os.geteuid() or st.st_mode & 0o022:
            raise ValueError("Unsafe staged file ownership or permissions.")
        if stat.S_ISDIR(st.st_mode):
            if not allow_cache and "__pycache__" in path.relative_to(root).parts:
                raise ValueError("Unexpected bytecode cache in release.")
            files[name+"/"]=None
        elif stat.S_ISREG(st.st_mode):
            if st.st_nlink!=1:raise ValueError("Unexpected staged hard link.")
            if not allow_cache and path.suffix in (".pyc",".pyo"):
                raise ValueError("Unexpected bytecode in release.")
            files[name]=hashlib.sha256(secure_bytes(path,2*1024*1024)).digest()
        else:raise ValueError("Unexpected staged link or special file.")
        if len(files)>100:raise ValueError("Unexpected large release inventory.")
    return files



def sync_dir(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)


def sync_tree(root):
    """Flush every verified file, then directories from the leaves up."""
    root=secure_dir(root)
    dirs=[root]
    for path in root.rglob("*"):
        st=path.lstat()
        if stat.S_ISDIR(st.st_mode):
            dirs.append(secure_dir(path))
        elif stat.S_ISREG(st.st_mode):
            fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
            try:
                actual=os.fstat(fd)
                if (not stat.S_ISREG(actual.st_mode) or actual.st_uid!=os.geteuid()
                        or actual.st_nlink!=1 or actual.st_mode & 0o022):
                    raise ValueError("Unsafe release file during sync.")
                os.fsync(fd)
            finally:os.close(fd)
        else:raise ValueError("Unsafe release entry during sync.")
    for path in sorted(dirs,key=lambda p:len(p.parts),reverse=True):
        sync_dir(path)


def durable_unlink(path):
    path=Path(path)
    try:path.unlink()
    except FileNotFoundError:return
    sync_dir(path.parent)


def atomic_json(path,data):
    path=Path(path)
    fd,name=tempfile.mkstemp(prefix=".pi84-",dir=path.parent)
    try:
        with os.fdopen(fd,"w") as f:
            json.dump(data,f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name,path)
        sync_dir(path.parent)
    finally:
        if os.path.exists(name):os.unlink(name)


def read_json(path,default=None):
    try:return json.loads(Path(path).read_text())
    except (FileNotFoundError,ValueError,OSError):return default


def current_version(path):
    v=(Path(path)/"VERSION").read_text().strip()
    version_number(v)
    return v


def activate(path,link=CURRENT):
    path,link=Path(path),Path(link)
    tmp=link.with_name(link.name+".new")
    if tmp.is_symlink():tmp.unlink()
    os.symlink(str(path.resolve()),tmp)
    os.replace(tmp,link)
    # Persist the symlink directory entry before announcing activation.
    sync_dir(link.parent)


def check_download_url(url):
    parsed=urlsplit(url)
    if (parsed.scheme!="https" or parsed.hostname not in DOWNLOAD_HOSTS or
            parsed.username is not None or parsed.password is not None or
            parsed.port not in (None,443)):
        raise ValueError("Unsafe OTA download URL.")


def download(url,maximum,deadline):
    for redirects in range(MAX_REDIRECTS+1):
        check_download_url(url)
        remaining=deadline-time.monotonic()
        if remaining<=0:raise TimeoutError("OTA deadline exceeded.")
        with requests.get(url,stream=True,allow_redirects=False,verify=True,
                          timeout=(min(4,remaining),min(5,remaining)),
                          headers={"User-Agent":"Pi84-OTA/2"}) as res:
            if res.status_code in (301,302,303,307,308):
                location=res.headers.get("Location")
                if not location or redirects==MAX_REDIRECTS:raise ValueError("Invalid or excessive OTA redirect.")
                url=urljoin(url,location)
                continue
            res.raise_for_status()
            if res.status_code!=200:raise ValueError("Unexpected OTA response.")
            out=bytearray()
            for chunk in res.iter_content(chunk_size=32768):
                if time.monotonic()>=deadline:raise TimeoutError("OTA download deadline exceeded.")
                out.extend(chunk)
                if len(out)>maximum:raise ValueError("Oversized OTA asset.")
            return bytes(out)
    raise ValueError("Excessive OTA redirects.")


def verify_signature(manifest,signature,key):
    if len(signature)!=64:raise ValueError("Expected Ed25519 signature.")
    # Snapshot the trusted public key, so OpenSSL cannot follow a replaced
    # configuration path during verification.
    public=canonical_public(key if isinstance(key,bytes) else secure_bytes(key,4096))
    with tempfile.TemporaryDirectory(prefix="pi84-signature-") as folder:
        m=Path(folder)/"manifest";s=Path(folder)/"signature";k=Path(folder)/"public.pem"
        m.write_bytes(manifest);s.write_bytes(signature);k.write_bytes(public)
        result=subprocess.run(["openssl","pkeyutl","-verify","-pubin","-inkey",str(k),
                               "-rawin","-in",str(m),"-sigfile",str(s)],capture_output=True,timeout=5)
        if result.returncode:raise ValueError("Release signature invalid.")


def wifi_available(wait=8):
    """Bound initial wait, skip OTA entirely on a nonconnected network."""
    deadline=time.monotonic()+wait
    while True:
        try:
            result=subprocess.run(["nmcli","-t","-f","STATE","general"],capture_output=True,text=True,timeout=2)
            if result.returncode==0 and result.stdout.strip().startswith("connected"):
                return True
        except (OSError,subprocess.SubprocessError):pass
        if time.monotonic()>=deadline:return False
        time.sleep(0.5)


def failed_version(path):
    path=Path(path)
    if not path.exists() and not path.is_symlink():
        return None
    failed=json.loads(secure_bytes(path,4096))
    if not isinstance(failed,dict) or set(failed)!={"version"}:
        raise ValueError("Invalid retained failed-release marker.")
    version_number(failed["version"])
    return failed["version"]


def stage(repo,public,current,releases=RELEASES,failed_file=FAILED,download_fn=download,*,retry_file=None):
    validate_repo(repo)
    current=Path(current).resolve()
    releases=Path(releases)
    base="https://github.com/"+repo+"/releases/"
    deadline=time.monotonic()+25
    raw=download_fn(base+"latest/download/"+MANIFEST,16384,deadline)
    # Only use a syntactically checked version to locate the tag signature.
    manifest=read_manifest(raw)
    version=manifest["version"]
    tag_base=base+"download/v"+version+"/"
    signature=download_fn(tag_base+SIGNATURE,64,deadline)
    verify_signature(raw,signature,public)
    if version_number(version)<=version_number(current_version(current)):
        return None
    failed=failed_version(failed_file)
    retry=None
    if retry_file is not None:
        retry=failed_version(retry_file)
        if retry is not None:
            # One attempt, even if download or probation fails. Never erase the floor.
            durable_unlink(retry_file)
    if failed and version_number(version)<=version_number(failed):
        if not (retry==failed==version):
            LOG.warning("Skipping held release %s (failure or deliberate rollback)",version)
            return None
        LOG.info("Local administrator authorized one signed retry of %s",version)
    asset=download_fn(tag_base+ASSET,manifest["size"],deadline)
    if len(asset)!=manifest["size"] or hashlib.sha256(asset).hexdigest()!=manifest["sha256"]:
        raise ValueError("Release archive hash/size mismatch.")
    releases.mkdir(mode=0o755,parents=True,exist_ok=True)
    secure_dir(releases)
    destination=releases/version
    if destination.is_symlink() or destination.resolve()==current:raise ValueError("Unsafe or active release directory.")
    temp=Path(tempfile.mkdtemp(prefix=".stage-",dir=releases))
    try:
        extract_runtime(asset,temp,version)
        expected=inventory(temp)
        # Python -B stops cache writes; -E ignores inherited PYTHON* path
        # overrides. Check the entire signed tree again after the self-test.
        subprocess.run([sys.executable,"-E","-B","-m","pi84","--self-test"],cwd=temp,
                       check=True,timeout=12,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        if inventory(temp)!=expected:
            raise ValueError("Signed files changed during release self-test.")
        # Interrupted staging is reusable only if the COMPLETE tree matches.
        # Never execute a self-test from an existing unverified directory.
        if destination.exists():
            if inventory(destination)!=expected:
                raise ValueError("Existing release does not match signed files.")
            sync_tree(destination)
        else:
            temp.chmod(0o755)
            # Flush the complete signed payload before publishing its name.
            # A durable pending marker and current-link switch occur later.
            sync_tree(temp)
            os.rename(temp,destination)
        sync_dir(releases)
        return destination
    finally:
        if temp.exists():shutil.rmtree(temp)


def mark_pending(old,new,pending=PENDING):
    atomic_json(pending,{"old":current_version(old),"new":current_version(new)})


def recover_pending(current=CURRENT,releases=RELEASES,pending=PENDING,failed=FAILED):
    entry=read_json(pending)
    if not entry:return
    # Interrupted activation: prefer the last known working release.
    old,new=entry["old"],entry["new"]
    version_number(old);version_number(new)
    old_path=Path(releases)/old
    if current_version(Path(current).resolve())==new:
        if current_version(old_path)!=old:raise ValueError("Rollback runtime unavailable.")
        activate(old_path,current)
        existing=read_json(failed,{})
        try:blocked=max((new,existing.get("version",new)),key=version_number)
        except (ValueError,TypeError,AttributeError):blocked=new
        atomic_json(failed,{"version":blocked})
        LOG.warning("Recovered interrupted or unhealthy release %s",new)
    durable_unlink(pending)


def check_configured_update(current=CURRENT,releases=RELEASES,state=STATE):
    trust=load_trust(Path(state)/"ota.json",Path(state)/"ota-public.pem")
    if trust is None:
        LOG.info("OTA disabled; configure repository and public signing key first.")
        return None
    if not wifi_available():
        LOG.info("OTA skipped: no Wi-Fi at startup.")
        return None
    return stage(*trust,Path(current).resolve(),releases,Path(state)/"ota-failed.json",retry_file=Path(state)/"ota-retry.json")
