"""Pi84 v1 wire format. All integers little endian; CRC-16/CCITT-FALSE."""
import binascii
import struct
from dataclasses import dataclass

MAGIC = b"P84\x01"
HEADER = struct.Struct("<4sBHH")
MAX_PAYLOAD = 1024
HELLO, CHAT, CAPTURE, IMAGE_CHAT, NEW_CHAT, SETUP, CANCEL, DISCARD, UPDATE_CHECK = range(1, 10)
STATUS, CHUNK, DONE, ERROR, PREVIEW_BEGIN, PREVIEW_DATA, PREVIEW_END, UPDATE_BEGIN, UPDATE_DATA, UPDATE_END, UPDATE_NONE = range(129, 140)


@dataclass(frozen=True)
class Frame:
    kind: int
    request: int
    payload: bytes = b""


def encode(kind: int, request: int = 0, payload: bytes = b"") -> bytes:
    if len(payload) > MAX_PAYLOAD:
        raise ValueError("payload too large")
    head = HEADER.pack(MAGIC, kind, request, len(payload))
    crc = binascii.crc_hqx(head[4:] + payload, 0xFFFF)
    return head + payload + struct.pack("<H", crc)


class Decoder:
    def __init__(self):
        self.buf = bytearray()

    def feed(self, data: bytes):
        self.buf.extend(data)
        result = []
        while True:
            start = self.buf.find(MAGIC)
            if start < 0:
                self.buf[:] = self.buf[-3:]
                break
            del self.buf[:start]
            if len(self.buf) < HEADER.size:
                break
            _, kind, request, size = HEADER.unpack_from(self.buf)
            if size > MAX_PAYLOAD:
                del self.buf[:1]
                continue
            total = HEADER.size + size + 2
            if len(self.buf) < total:
                break
            expected = struct.unpack_from("<H", self.buf, total - 2)[0]
            if expected != binascii.crc_hqx(self.buf[4:total-2], 0xFFFF):
                del self.buf[:1]
                continue
            result.append(Frame(kind, request, bytes(self.buf[HEADER.size:total-2])))
            del self.buf[:total]
        return result
