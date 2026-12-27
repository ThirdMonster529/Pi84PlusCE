"""Validate a reviewed native source tree and publish all changed apps atomically.

No downloaded code is executed by this publisher. The caller commits/pushes the
public distribution directory only after this command returns successfully.
"""
import argparse
import hashlib
import re
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"pi"))
from pi84 import native_store as n
from publish_native import publish

def read_sources(root):
    root=Path(root)
    if root.is_symlink() or not root.is_dir():raise ValueError("Invalid native source directory")
    entries=[]
    seen=set()
    for app in sorted(root.iterdir()):
        if app.name.startswith("."):continue
        if app.is_symlink() or not app.is_dir() or not re.fullmatch(r"[a-z][a-z0-9-]{0,30}",app.name):
            raise ValueError("Unexpected native app source entry")
        for name in ("manifest.json","main.py"):
            f=app/name
            if f.is_symlink() or not f.is_file():raise ValueError("Native app source must be regular files")
        manifest=app/"manifest.json"
        code=app/"main.py"
        if manifest.stat().st_size>n.HEADER_LIMIT or not 1<=code.stat().st_size<=n.MAX_PACKAGE:
            raise ValueError("Native source too large")
        fields=n.parse(manifest.read_bytes())
        if type(fields) is not dict or set(fields)!=n.META_KEYS-{"size","sha256"}:
            raise ValueError("Invalid authored manifest")
        raw=code.read_bytes()
        m=n.metadata({**fields,"size":len(raw),"sha256":hashlib.sha256(raw).hexdigest()})
        n.verify_code(m,raw)
        compile(raw.decode("utf-8"),str(code),"exec")
        if m["id"] in seen:raise ValueError("Duplicate native app source ID")
        seen.add(m["id"])
        entries.append(app)
    if not entries:raise ValueError("No official native app source directories")
    return entries

def check_pin():
    # The browser store and runtime must use the same reviewed public pin.
    web=n.parse((Path(__file__).resolve().parents[1]/"appstore/public/native-key.json").read_bytes())
    if web!={"key":n.NATIVE_PUBLIC_KEY_BASE64}:raise ValueError("Native web and runtime key pins differ")
    if not n.NATIVE_PUBLIC_KEY_BASE64:return False
    n.pinned_raw()
    return True

def validate_distribution(root):
    root=Path(root)
    if root.is_symlink() or not root.is_dir():raise ValueError("Unsafe distribution directory")
    for entry in root.iterdir():
        if entry.is_symlink():raise ValueError("Symlink in distribution branch")
        if entry.name==".git":
            if not entry.is_dir():raise ValueError("Unsafe distribution .git")
        elif entry.name in ("catalog.json","public-key.json"):
            if not entry.is_file() or entry.stat().st_size>n.MAX_CATALOG:
                raise ValueError("Invalid distribution metadata")
        elif entry.name=="apps":
            if not entry.is_dir():raise ValueError("Unsafe package directory")
            for package in entry.iterdir():
                if package.is_symlink() or not package.is_file() or not re.fullmatch(r"official-native-[a-z][a-z0-9-]{0,14}-v[1-9][0-9]{0,4}\.py",package.name):
                    raise ValueError("Unexpected distribution package")
                if package.stat().st_size>n.MAX_PACKAGE:raise ValueError("Distribution package too large")
        else:raise ValueError("Unexpected distribution branch file")

def publish_all(source, output, key):
    apps=read_sources(source)
    if not check_pin():raise ValueError("Native signing key is not pinned")
    validate_distribution(output)
    changed=0
    for app in apps:
        changed+=publish(app,output,key)
    print(f"Prepared {changed} changed app package(s).")
    return changed

def main():
    p=argparse.ArgumentParser()
    p.add_argument("source",type=Path)
    p.add_argument("--check",action="store_true")
    p.add_argument("--output",type=Path)
    p.add_argument("--key",type=Path)
    a=p.parse_args()
    if a.check:
        print(f"Validated {len(read_sources(a.source))} native app(s).")
        print("Native signing pin:", "configured" if check_pin() else "not configured")
    else:
        if not a.output or not a.key:p.error("--output and --key required for signing")
        publish_all(a.source,a.output,a.key)
if __name__=="__main__":main()
