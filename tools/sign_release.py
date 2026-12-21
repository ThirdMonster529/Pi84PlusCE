#!/usr/bin/env python3
"""Create signed release assets locally. Requires OpenSSL 3 and private Ed25519 key."""
import argparse
import hashlib
import importlib.util
import json
import subprocess
import tarfile
import shutil
import tempfile
from pathlib import Path
from verify_release_artifact import verify

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("release_format",ROOT/"pi/pi84/release_format.py")
fmt=importlib.util.module_from_spec(spec);spec.loader.exec_module(fmt)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("private_key",type=Path)
    parser.add_argument("--runtime",type=Path,default=ROOT/"release"/fmt.ASSET)
    parser.add_argument("--out",type=Path,default=ROOT/"publish")
    args=parser.parse_args()
    raw=args.runtime.read_bytes()
    with tarfile.open(args.runtime,"r:gz") as tar:
        version=tar.extractfile("VERSION").read(40).decode().strip()
    fmt.version_number(version)
    with tempfile.TemporaryDirectory() as stage:fmt.extract_runtime(raw,stage,version)
    if args.runtime.resolve()==(ROOT/"release"/fmt.ASSET).resolve():
        verify(ROOT/"release",expected_version=(ROOT/"pi/VERSION").read_text().strip())
    args.out.mkdir(exist_ok=True,parents=True)
    manifest=args.out/fmt.MANIFEST
    signature=args.out/fmt.SIGNATURE
    manifest.write_text(json.dumps({"format":1,"version":version,"asset":fmt.ASSET,
                         "size":len(raw),"sha256":hashlib.sha256(raw).hexdigest()},
                        sort_keys=True,separators=(",",":"))+"\n")
    subprocess.run(["openssl","pkeyutl","-sign","-inkey",str(args.private_key),"-rawin",
                    "-in",str(manifest),"-out",str(signature)],check=True)
    if signature.stat().st_size!=64:raise ValueError("Use an Ed25519 private key.")
    shutil.copyfile(args.runtime,args.out/fmt.ASSET)
    print("Create GitHub Release tag v"+version+" with the three files in",args.out)
    print("Never upload or copy your private signing key to the Pi/GitHub.")

if __name__=="__main__":main()
