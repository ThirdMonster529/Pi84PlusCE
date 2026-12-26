"""Pi84 v1 wire format. All integers little endian; CRC-16/CCITT-FALSE."""
import binascii
import struct
from dataclasses import dataclass

MAGIC = b"P84\x01"
HEADER = struct.Struct("<4sBHH")
MAX_PAYLOAD = 1024
HELLO, CHAT, CAPTURE, IMAGE_CHAT, NEW_CHAT, SETUP, CANCEL, DISCARD, UPDATE_CHECK = range(1, 10)
PREF_SET, CHAT_LIST, CHAT_OPEN, CHAT_PAGE, CHAT_RENAME, CHAT_DELETE, EDIT_CHAT, LIVE_FRAME, LIVE_STOP, CHAT_CURRENT, USAGE_GET, SAVED_PHOTO = range(10, 22)
UPDATE_ACK, UPDATE_REPORT, CHAT_MOVE, SYSTEM_GET, POWER = 22, 23, 24, 25, 26
TOOL_LIST, TOOL_ACTION, ROLLBACK = 27, 28, 29
STATUS, CHUNK, DONE, ERROR, PREVIEW_BEGIN, PREVIEW_DATA, PREVIEW_END, UPDATE_BEGIN, UPDATE_DATA, UPDATE_END, UPDATE_NONE = range(129, 140)
PREF_STATE, LIST_BEGIN, LIST_ROW, PAGE_BEGIN, MESSAGE_BEGIN, MESSAGE_DATA, MESSAGE_END, USAGE_STATE, LIVE_END, CHAT_TITLE = range(140, 150)
UPDATE_CAPS, UPDATE_READY, UPDATE_REPORT_OK, UPDATE_PROGRESS, FEATURES, SYSTEM_STATE = range(150, 156)
TOOL_BEGIN, TOOL_ROW, TOOL_TEXT, PROVIDER_STATE = range(156,160)
QUOTA_STATE=160
LOOK_GET, LOOK_SET, LOOK_STATE = 30, 31, 161
RESTART_IDLE, RESTART_QUERY = 32, 162
GRAPH, TERMINAL = 33, 34  # 33 reserved: retired graph request
GRAPH_STATE, TERMINAL_TEXT, SYSTEM_EXTRA, TERMINAL_STATE = 164, 165, 166, 167  # 164 reserved
CAMERA_CAPS = 168  # negotiated v0.5.2 viewfinder modes
UPDATE_ACTIVITY = 163  # unsolicited one-byte power-loss warning (v0.4.8+)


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

APP_VIEW = 169  # bounded SDK icon / board

APP_PROGRESS = 170  # phase, received bytes, total bytes (0 unknown), bytes/s
