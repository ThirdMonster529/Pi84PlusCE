#!/usr/bin/env python3
"""Ensure every distributed manual calculator asset matches the signed bundle.

No code in the bundle is imported or executed. This also checks version and
archive size/hash before a manifest is signed by the offline or CI workflow.
"""
import argparse
import ast
import base64
import hashlib
import json
import tarfile
from pathlib import Path

MANUAL={"P84A.8xp","P84B.8xp","PI84.8xp","P84UPD.8xp","clibs.8xg"}
MAX_ASSET=8*1024*1024


def verify(directory,manifest=None,expected_version=None):
    directory=Path(directory)
    archive=directory/"pi84-runtime.tar.gz"
    if not 0<archive.stat().st_size<=MAX_ASSET:raise ValueError("Invalid runtime length.")
    raw=archive.read_bytes()
    with tarfile.open(archive,"r:gz") as tar:
        def read(name,maximum):
            matches=[m for m in tar.getmembers() if m.name==name]
            if len(matches)!=1 or matches[0].type not in (tarfile.REGTYPE,tarfile.AREGTYPE) or not 0<matches[0].size<=maximum:
                raise ValueError("Missing or invalid bundled member: "+name)
            return tar.extractfile(matches[0]).read(maximum+1)
        version=read("VERSION",40).decode("ascii").strip()
        if expected_version is not None and version!=expected_version:
            raise ValueError("Runtime version mismatch.")
        embedded=ast.parse(read("pi84/native_assets.py",2*1024*1024).decode("ascii"))
        values={}
        for stmt in embedded.body:
            if (not isinstance(stmt,ast.Assign) or len(stmt.targets)!=1 or
                    not isinstance(stmt.targets[0],ast.Name) or not isinstance(stmt.value,ast.Constant)
                    or not isinstance(stmt.value.value,str) or stmt.targets[0].id in values):
                raise ValueError("Unexpected native asset metadata.")
            values[stmt.targets[0].id]=base64.b64decode(stmt.value.value,validate=True)
        if set(values)!={"LAUNCHER","UPDATER","CLIBS"}:raise ValueError("Missing native assets.")
        files={"P84A.8xp":read("calculator/P84A.8xp",50000),"P84B.8xp":read("calculator/P84B.8xp",50000),
               "PI84.8xp":values["LAUNCHER"],"P84UPD.8xp":values["UPDATER"],"clibs.8xg":values["CLIBS"]}
        for name,expected in files.items():
            path=directory/name
            if path.stat().st_size!=len(expected) or path.read_bytes()!=expected:
                raise ValueError("Manual asset differs from signed runtime: "+name)
    if manifest is not None:
        m=json.loads(Path(manifest).read_bytes())
        if m!={"format":1,"version":version,"asset":archive.name,"size":len(raw),"sha256":hashlib.sha256(raw).hexdigest()}:
            raise ValueError("Manifest differs from runtime.")
    return version


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory",type=Path)
    p.add_argument("--manifest",type=Path)
    p.add_argument("--version")
    a=p.parse_args()
    print("Verified matching release assets:",verify(a.directory,a.manifest,a.version))
