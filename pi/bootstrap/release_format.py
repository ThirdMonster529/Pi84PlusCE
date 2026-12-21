"""Shared bounded format for trusted release bundles and TI program files."""
import io
import json
import re
import struct
import tarfile
import zlib
from pathlib import Path

ASSET = "pi84-runtime.tar.gz"
MANIFEST = "pi84-manifest.json"
SIGNATURE = "pi84-manifest.sig"
MAX_ASSET = 8 * 1024 * 1024
MAX_PROGRAM = 48000
REQUIRED = {"VERSION", "calculator/P84A.8xp", "calculator/P84B.8xp",
            "pi84/__init__.py", "pi84/__main__.py", "pi84/protocol.py",
            "pi84/service.py", "pi84/network.py", "pi84/config.py",
            "pi84/camera.py", "pi84/groq.py", "pi84/portal.py",
            "pi84/release_format.py", "pi84/update_assets.py"}


def version_number(v):
    if not isinstance(v,str) or not re.fullmatch(r"(0|[1-9][0-9]{0,2})\.(0|[1-9][0-9]{0,2})\.(0|[1-9][0-9]{0,2})",v):
        raise ValueError("Invalid release version.")
    a,b,c=map(int,v.split("."))
    if max(a,b,c)>255 or not (a or b or c):
        raise ValueError("Invalid release version.")
    return (a<<16)|(b<<8)|c


def ti_payload(binary, slot):
    """Validate single protected program .8xp, return VAT payload (no size prefix)."""
    if slot not in (0,1) or len(binary)<78 or binary[:11]!=b"**TI83F*\x1a\x0a\x00":
        raise ValueError("Invalid TI file.")
    size=int.from_bytes(binary[53:55],"little")
    if len(binary)!=size+57 or (sum(binary[55:-2])&65535)!=int.from_bytes(binary[-2:],"little"):
        raise ValueError("TI checksum/size mismatch.")
    meta_len, data_len=struct.unpack_from("<HH",binary,55)
    name=b"P84B" if slot else b"P84A"
    if meta_len!=13 or binary[59]!=6 or binary[60:68].rstrip(b"\0")!=name or data_len!=int.from_bytes(binary[70:72],"little"):
        raise ValueError("Wrong TI program slot.")
    if size!=17+data_len or data_len<6 or data_len-2>MAX_PROGRAM:
        raise ValueError("Not a bounded single program.")
    raw=binary[74:-2]
    if int.from_bytes(binary[72:74],"little")!=len(raw) or len(raw)!=data_len-2 or raw[:2]!=b"\xef\x7b":
        raise ValueError("Invalid native program data.")
    return raw


def read_manifest(raw):
    if len(raw)>16384:
        raise ValueError("Manifest too large.")
    def unique(pairs):
        result={}
        for name,value in pairs:
            if name in result:raise ValueError("Duplicate manifest field.")
            result[name]=value
        return result
    m=json.loads(raw,object_pairs_hook=unique)
    if not isinstance(m,dict) or set(m)!={"format","version","asset","size","sha256"}:
        raise ValueError("Unsupported manifest schema.")
    if (type(m["format"]) is not int or m["format"]!=1 or m["asset"]!=ASSET or
            not isinstance(m["sha256"],str) or not re.fullmatch("[0-9a-f]{64}",m["sha256"])):
        raise ValueError("Invalid manifest.")
    version_number(m["version"])
    if type(m["size"]) is not int or not 0<m["size"]<=MAX_ASSET:
        raise ValueError("Invalid release length.")
    return m


def extract_runtime(raw, destination, version):
    """Manual extraction: reject links, traversal, oversized/duplicate/unexpected files."""
    destination=Path(destination)
    seen=set()
    total=0
    with tarfile.open(fileobj=io.BytesIO(raw),mode="r:gz") as tar:
        for member in tar:
            name=member.name
            allowed=name in REQUIRED or re.fullmatch(r"pi84/[A-Za-z_][A-Za-z_0-9]*\.py",name)
            if not allowed or member.type not in (tarfile.REGTYPE,tarfile.AREGTYPE) or name in seen or member.size<0 or member.size>2*1024*1024:
                raise ValueError("Unsafe or unsupported release member.")
            total+=member.size
            if len(seen)>=50 or total>16*1024*1024:
                raise ValueError("Release too large.")
            seen.add(name)
            dest=destination/name
            dest.parent.mkdir(parents=True,exist_ok=True)
            with tar.extractfile(member) as data:
                contents=data.read(member.size+1)
            if len(contents)!=member.size:
                raise ValueError("Truncated release member.")
            with dest.open("xb") as file:
                file.write(contents)
    if not REQUIRED<=seen:
        raise ValueError("Release missing required files.")
    if (destination/"VERSION").read_text().strip()!=version:
        raise ValueError("Manifest and runtime versions differ.")
    for slot,name in enumerate(("P84A.8xp","P84B.8xp")):
        ti_payload((destination/"calculator"/name).read_bytes(),slot)
    for path in (destination/"pi84").glob("*.py"):
        compile(path.read_bytes(),str(path),"exec")
