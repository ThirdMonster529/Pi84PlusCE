"""Prepare a signed native app locally using the owner's existing release key.

This tool does not upload, print, copy or transmit the private key. Only the
signed source, manifest/signature and public verification key are written.
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"pi"))
from pi84 import native_store as n

def publish(source, output, key, expected=""):
    source,output,key=map(Path,(source,output,key))
    raw=(source/"main.py").read_bytes()
    if len(raw)>n.MAX_PACKAGE:raise ValueError("Native source exceeds transport ceiling")
    compile(raw.decode("utf-8"),str(source/"main.py"),"exec")
    fields=n.parse((source/"manifest.json").read_bytes())
    if set(fields)!=n.META_KEYS-{"size","sha256"}:raise ValueError("Invalid authored manifest")
    m=n.metadata({**fields,"size":len(raw),"sha256":hashlib.sha256(raw).hexdigest()})
    n.verify_code(m,raw)
    public=subprocess.check_output(["openssl","pkey","-in",str(key),"-pubout"],timeout=10)
    der=subprocess.check_output(["openssl","pkey","-in",str(key),"-pubout","-outform","DER"],timeout=10)
    if len(der)!=44 or not der.startswith(n.KEY_PREFIX):raise ValueError("Expected Ed25519 release key")
    fingerprint=hashlib.sha256(der).hexdigest()
    if expected and fingerprint!=expected:raise ValueError("Wrong firmware key fingerprint")
    output.mkdir(parents=True,exist_ok=True)
    catalog=output/"catalog.json"
    rows=n.parse(catalog.read_bytes()) if catalog.exists() else []
    if type(rows) is not list or len(rows)>256:raise ValueError("Invalid existing native catalog")
    with tempfile.TemporaryDirectory() as t:
        root=Path(t)
        (root/"ota.json").write_text(json.dumps({"repo":n.OFFICIAL_REPO}))
        (root/"ota-public.pem").write_bytes(public)
        seen=set()
        for row in rows:
            previous=n.authenticated(row,root)
            if previous["id"] in seen:raise ValueError("Duplicate native app")
            seen.add(previous["id"])
            old_file=output/"apps"/(previous["id"]+"-v"+str(previous["version"])+".py")
            n.verify_code(previous,old_file.read_bytes())
            if previous["id"]==m["id"]:
                if previous==m:return False
                if previous["version"]>=m["version"]:raise ValueError("Increment native app version")
        (root/"message").write_bytes(n.DOMAIN+n.canonical(m))
        sig=subprocess.check_output(["openssl","pkeyutl","-sign","-inkey",str(key),"-rawin","-in",str(root/"message")],timeout=10)
        row={"manifest":m,"signature":base64.b64encode(sig).decode("ascii")}
        n.authenticated(row,root)
    if len(rows)>=256 and m["id"] not in seen:raise ValueError("Native catalog full")
    rows=[r for r in rows if r["manifest"]["id"]!=m["id"]]+[row]
    rows.sort(key=lambda r:r["manifest"]["id"])
    dest=output/"apps"/(m["id"]+"-v"+str(m["version"])+".py")
    dest.parent.mkdir(exist_ok=True)
    if dest.exists() and dest.read_bytes()!=raw:raise ValueError("Immutable native version already exists")
    dest.write_bytes(raw)
    (output/"public-key.json").write_bytes(n.canonical({"key":base64.b64encode(der[12:]).decode(),"fingerprint":fingerprint})+b"\n")
    catalog.write_bytes(n.canonical(rows)+b"\n")
    print("Prepared",m["id"],"version",m["version"],m["size"],"bytes. Release key fingerprint:",fingerprint)
    return True

def main():
    p=argparse.ArgumentParser()
    p.add_argument("source",type=Path);p.add_argument("output",type=Path)
    p.add_argument("--key",required=True,type=Path);p.add_argument("--expected-fingerprint",default="")
    args=p.parse_args()
    publish(args.source,args.output,args.key,args.expected_fingerprint)

if __name__=="__main__":main()
