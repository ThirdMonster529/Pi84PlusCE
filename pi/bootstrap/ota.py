"""Stable root-owned OTA bootstrap. GitHub is transport, not the trust root."""
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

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


def atomic_json(path,data):
    path=Path(path)
    fd,name=tempfile.mkstemp(prefix=".pi84-",dir=path.parent)
    try:
        with os.fdopen(fd,"w") as f:
            json.dump(data,f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name,path)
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
    fd=os.open(link.parent,os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)


def download(url,maximum,deadline):
    if time.monotonic()>=deadline:raise TimeoutError("OTA deadline exceeded.")
    with requests.get(url,stream=True,timeout=(4,5),headers={"User-Agent":"Pi84-OTA/1"}) as res:
        res.raise_for_status()
        out=bytearray()
        for chunk in res.iter_content(chunk_size=32768):
            if time.monotonic()>=deadline:raise TimeoutError("OTA download deadline exceeded.")
            out.extend(chunk)
            if len(out)>maximum:raise ValueError("Oversized OTA asset.")
        return bytes(out)


def verify_signature(manifest,signature,key):
    if len(signature)!=64:raise ValueError("Expected Ed25519 signature.")
    with tempfile.TemporaryDirectory(prefix="pi84-signature-") as folder:
        m=Path(folder)/"manifest";s=Path(folder)/"signature"
        m.write_bytes(manifest);s.write_bytes(signature)
        result=subprocess.run(["openssl","pkeyutl","-verify","-pubin","-inkey",str(key),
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


def stage(repo,public,current,releases=RELEASES,failed_file=FAILED,download_fn=download):
    if not isinstance(repo,str) or not REPO_RE.fullmatch(repo) or any(x in (".","..") for x in repo.split("/")):
        raise ValueError("Invalid GitHub owner/repository.")
    current=Path(current).resolve()
    releases=Path(releases)
    base="https://github.com/"+repo+"/releases/"
    deadline=time.monotonic()+25
    raw=download_fn(base+"latest/download/"+MANIFEST,16384,deadline)
    # Only use a syntactically checked version to locate the tag signature.
    manifest=read_manifest(raw)
    version=manifest["version"]
    if version_number(version)<=version_number(current_version(current)):
        return None
    failed=read_json(failed_file,{})
    if failed and version_number(version)<=version_number(failed["version"]):
        LOG.warning("Skipping previously failed release %s",version)
        return None
    tag_base=base+"download/v"+version+"/"
    signature=download_fn(tag_base+SIGNATURE,64,deadline)
    verify_signature(raw,signature,public)
    asset=download_fn(tag_base+ASSET,manifest["size"],deadline)
    if len(asset)!=manifest["size"] or hashlib.sha256(asset).hexdigest()!=manifest["sha256"]:
        raise ValueError("Release archive hash/size mismatch.")
    releases.mkdir(mode=0o755,parents=True,exist_ok=True)
    destination=releases/version
    if destination.resolve()==current:raise ValueError("Refusing to overwrite active release.")
    temp=Path(tempfile.mkdtemp(prefix=".stage-",dir=releases))
    try:
        extract_runtime(asset,temp,version)
        subprocess.run([sys.executable,"-m","pi84","--self-test"],cwd=temp,
                       check=True,timeout=12,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        # Existing inactive directory can only be an incomplete previously staged release.
        if destination.exists():
            # A power loss can happen between staging and activation. Reuse only an exact
            # verified copy of the signed files; never overwrite an existing release.
            if destination.is_symlink():
                raise ValueError("Unsafe release directory.")
            def inventory(root):
                files={}
                for f in root.rglob("*"):
                    if "__pycache__" in f.relative_to(root).parts:continue
                    if f.is_symlink():raise ValueError("Unexpected release link.")
                    if f.is_file():files[f.relative_to(root).as_posix()]=hashlib.sha256(f.read_bytes()).digest()
                return files
            if inventory(destination)!=inventory(temp):
                raise ValueError("Existing release does not match signed files.")
        else:
            temp.chmod(0o755)
            os.rename(temp,destination)
        fd=os.open(releases,os.O_DIRECTORY)
        try:os.fsync(fd)
        finally:os.close(fd)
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
    Path(pending).unlink(missing_ok=True)


def check_configured_update(current=CURRENT,releases=RELEASES,state=STATE):
    cfg=read_json(Path(state)/"ota.json")
    key=Path(state)/"ota-public.pem"
    if not cfg or not key.is_file():
        LOG.info("OTA disabled; configure repository and public signing key first.")
        return None
    if not wifi_available():
        LOG.info("OTA skipped: no Wi-Fi at startup.")
        return None
    return stage(cfg["repo"],key,Path(current).resolve(),releases,Path(state)/"ota-failed.json")
