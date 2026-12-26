"""Single-program recovery from locally installed trusted release trees.

Only root-owned, non-writable, regular release files are eligible. The
bootstrap authenticates releases before staging them; this is a local trust
boundary, not a second independent signature verification of old releases.
"""
import os
import stat
import struct
import zlib
from pathlib import Path
from .release_format import ti_payload, version_number

RELEASES = Path("/opt/pi84-runtime")
LIMIT = 10

def safe(path, directory=False):
    st = path.lstat()
    if (st.st_uid != os.geteuid() or st.st_mode & 0o022 or
            not (stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode)) or
            (not directory and st.st_nlink != 1)):
        raise ValueError("Unsafe recovery path")
    return st

def load(root):
    root = Path(root)
    safe(root, True)
    safe(root / "VERSION")
    v = version_number((root / "VERSION").read_text().strip())
    folder = root / "calculator"
    safe(folder, True)
    path = folder / "P84A.8xp"
    if safe(path).st_size > 60100:
        raise ValueError("Recovery program too large")
    raw = ti_payload(path.read_bytes(), 0)
    return v, raw

def versions(current, releases=RELEASES):
    current = Path(current)
    v, raw = load(current)
    found = {v: raw}
    releases = Path(releases)
    try:
        safe(releases, True)
        for folder in releases.iterdir():
            try:
                n = version_number(folder.name)
                # Never offer a staged future release or a different major ABI.
                if n >= v or n < 0x503:
                    continue
                actual, data = load(folder)
                if actual == n:
                    found[n] = data
            except (ValueError, OSError):
                continue
    except (ValueError, OSError):
        pass
    return dict(sorted(found.items(), reverse=True)[:LIMIT])

def offer(payload, root, releases=RELEASES):
    if len(payload) not in (6, 10) or payload[0] not in (0, 1):
        raise ValueError("Invalid recovery request")
    running = struct.unpack_from("<I", payload, 1)[0]
    if running > 0xffffff:
        raise ValueError("Invalid running version")
    mode = payload[5]
    current, raw = load(root)
    if mode == 33 and len(payload) == 6:
        return b"HIST" + b"".join(struct.pack("<I", v) for v in versions(root, releases))
    if mode == 35 and len(payload) == 10:
        target = struct.unpack_from("<I", payload, 6)[0]
        raw = versions(root, releases).get(target)
        if raw is None:
            raise ValueError("Requested backup unavailable")
    elif mode in (17, 19, 29) and len(payload) == 6:
        target = current
        if running >= current:
            return None
    else:
        raise ValueError("Invalid single-program request")
    return struct.pack("<BIHI", 0, target, len(raw), zlib.crc32(raw)), raw
