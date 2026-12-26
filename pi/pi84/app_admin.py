"""Local owner-only setup. Never export secrets to the calculator or store."""
import getpass
import json
import os
import stat
from pathlib import Path
import base64
from . import sdk2

def read_upload(path):
    # Explicit owner-supplied path may be owned by the unprivileged SSH user.
    # Open without following the final symlink, never execute uploaded data.
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1:raise ValueError("Invalid uploaded file")
        raw=f.read(sdk2.DEFAULT_BYTES*2+4097)
    if len(raw)>sdk2.DEFAULT_BYTES*2+4096:raise ValueError("Upload too large")
    return raw

def dev_install(root,path,input_fn=input):
    payload=json.loads(read_upload(path),object_pairs_hook=sdk2.unique)
    if type(payload) is not dict or set(payload)!={"raw","signature","public"}:raise ValueError("Invalid developer envelope")
    raw=payload["raw"].encode("ascii")
    p=sdk2.loads(raw)
    sig=base64.b64decode(payload["signature"],validate=True);key=payload["public"].encode("ascii")
    sdk2.signed_bytes(raw,sig,key)
    # Show exact publisher, permissions and fingerprint to the device owner.
    import hashlib
    print("Local developer app:",p["name"],"version",p["version"],"publisher",p["publisher"])
    print("SHA-256 public-key fingerprint:",hashlib.sha256(key).hexdigest())
    print("Permissions:",", ".join(p["permissions"]) or "none")
    print("This package stays on this Pi; it cannot publish to the App Store or update firmware.")
    if input_fn("Type INSTALL to approve this local package: ")!="INSTALL":return None
    return sdk2.Repository(root).install(raw,sig,key=key,allow_permissions=True)

def configure(root,app):
    if app=="email":
        value={"host":input("IMAP server hostname: ").strip(),"username":input("Email address: ").strip(),"password":getpass.getpass("Mail app password: ")}
    elif app=="home":
        value={"url":input("Home Assistant trusted HTTPS origin: ").strip(),"token":getpass.getpass("Home Assistant long-lived access token: "),"entities":input("Allowed switch/light IDs, comma separated: ").replace(" ","").split(",")}
    elif app=="chess":
        value={"token":getpass.getpass("Lichess board:play personal access token: ")}
    else:raise ValueError("Unknown official app")
    raw=json.dumps(value).encode()
    if not raw or len(raw)>16000:raise ValueError("Invalid setup")
    with sdk2.storage_lock(root):sdk2.atomic(Path(root)/("official-"+app+".json"),raw)
    print("Saved locally. This credential is not accessible to SDK apps.")
