"""Calculator receives only files bundled with the selected verified Pi release."""
import os
from pathlib import Path
import struct
import zlib
from . import __version__, protocol as p
from .release_format import version_number, ti_payload

PENDING=Path("/var/lib/pi84/ota-pending.json")


def get_update(payload, root=None):
    if len(payload) not in (5,6) or payload[0] not in (0,1) or (len(payload)==6 and payload[5] not in (1,3,5,7,13)):
        raise ValueError("Invalid calculator update request.")
    running=struct.unpack_from("<I",payload,1)[0]
    if not 0<running<=0xffffff:
        raise ValueError("Invalid calculator version.")
    current=version_number(__version__)
    if running>=current:
        return None
    if PENDING.exists():
        return "WAIT"
    slot=1-payload[0]
    root=Path(root) if root is not None else Path(__file__).resolve().parents[1]
    raw=ti_payload((root/"calculator"/("P84B.8xp" if slot else "P84A.8xp")).read_bytes(),slot)
    header=struct.pack("<BIHI",slot,current,len(raw),zlib.crc32(raw)&0xffffffff)
    return header,raw
