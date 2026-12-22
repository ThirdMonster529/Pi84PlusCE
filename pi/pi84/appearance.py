"""Bounded, version-independent appearance snapshots shared with the TI."""
import os
from .durability import replace_synced
import re
import tempfile
import threading

SIZE = 152
NAMES = ("Classic dark", "Light paper", "Midnight blue", "Forest green", "Lavender",
         "Amber terminal", "OLED black", "Ocean blue", "Cherry blossom", "Cyberpunk",
         "Retro LCD", "Arctic")
LABELS = ("Background", "My bubble", "AI bubble", "Text", "Accent", "Top bar", "Selection")
CUSTOM = 4
FIRST = len(NAMES)
INDICES = (0, 3, 2, 4, 6, 1, 6)
LOCK = threading.RLock()
FIELDS = (("Font size", ("Small", "Normal", "Large")),
          ("Bubble spacing", ("Compact", "Normal", "Spacious")),
          ("Bubble shape", ("Rounded", "Square", "Minimal")),
          ("Message layout", ("Left/right", "Full width")),
          ("Chat scrollbar", ("Hidden", "Visible")),
          ("Animations", ("Off", "On")))


def checksum(b):
    x = 0xA5
    for value in b[:151]:
        x ^= value
    return x


def seal(b):
    b[151] = checksum(b)
    return bytes(b)


def default():
    b = bytearray(SIZE)
    b[:11] = b"P84L" + bytes((0, 1, 1, 0, 0, 1, 1))
    return seal(b)


def name(b, i):
    if i < FIRST:
        return NAMES[i]
    off = offset(i - FIRST)
    return b[off:off + 13].split(b"\0", 1)[0].decode("ascii")


def offset(i):
    if not 0 <= i < CUSTOM:
        raise ValueError("Invalid custom theme slot.")
    return 11 + 34*i


def luminance(c):
    return (3*c[0] + 6*c[1] + c[2]) // 10


def readable(colors):
    t = luminance(colors[3])
    return all(abs(t-luminance(colors[i])) >= 65 for i in (0, 1, 2, 5))


def validate(b):
    if len(b) != SIZE or b[:4] != b"P84L" or b[151] != checksum(b):
        raise ValueError("Invalid appearance snapshot.")
    if b[4] >= FIRST + CUSTOM or any(v >= len(opts) for v, (_, opts) in zip(b[5:11], FIELDS)):
        raise ValueError("Invalid appearance options.")
    for i in range(CUSTOM):
        off = offset(i)
        raw = b[off:off+13]
        if raw[-1] or any(not 32 <= c <= 126 for c in raw.split(b"\0", 1)[0]):
            raise ValueError("Invalid theme name.")
        if raw[0] and not readable(colors(b, FIRST+i)):
            raise ValueError("Text needs more contrast against the background, bar and bubbles.")
    if not name(b, b[4]):
        raise ValueError("Selected custom theme does not exist.")
    return bytes(b)


def colors(b, i):
    if i < FIRST:
        return PRESETS[i]
    off = offset(i-FIRST)+13
    return tuple(tuple(b[j:j+3]) for j in range(off, off+21, 3))


def load(directory, required=False):
    with LOCK:
        try:
            return validate((directory / "appearance.bin").read_bytes())
        except FileNotFoundError:
            if required:
                raise ValueError("No Pi appearance saved. Send from calculator or save in dashboard.")
            return default()


def save(directory, raw):
    raw = validate(raw)
    with LOCK:
        fd, temp = tempfile.mkstemp(prefix=".appearance-", dir=directory)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            replace_synced(temp, directory / "appearance.bin")
        finally:
            if os.path.exists(temp):
                os.unlink(temp)
    return raw


def update(directory, action, fields):
    with LOCK:
        b = bytearray(load(directory))
        if action == "appearance":
            b[4] = number(fields.get("active"), FIRST+CUSTOM)
            for i, (_, choices) in enumerate(FIELDS):
                b[5+i] = number(fields.get(f"v{i}"), len(choices))
        else:
            i = number(fields.get("slot"), CUSTOM)
            off = offset(i)
            if action == "theme_delete":
                if fields.get("confirm") != "1":
                    raise ValueError("Confirm removal first.")
                b[off:off+34] = bytes(34)
                if b[4] == FIRST+i:
                    b[4] = 0
            else:
                title = fields.get("name", "").strip()
                if not 1 <= len(title) <= 12 or any(not 32 <= ord(c) <= 126 for c in title):
                    raise ValueError("Use 1–12 printable ASCII characters for the name.")
                b[off:off+13] = title.encode().ljust(13, b"\0")
                for j in range(7):
                    value = fields.get(f"c{j}", "")
                    if not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
                        raise ValueError("Invalid RGB color.")
                    b[off+13+j*3:off+16+j*3] = bytes.fromhex(value[1:])
                if fields.get("activate") == "1":
                    b[4] = FIRST+i
        return save(directory, seal(b))


def number(value, limit):
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise ValueError("Invalid appearance option.") from None
    if not 0 <= n < limit:
        raise ValueError("Invalid appearance option.")
    return n


def hexcolor(c):
    return "#" + bytes(c).hex()

# Match calculator/src/ui.c; selection initially follows accent.
PRESETS = (
    ((16, 19, 25), (37, 83, 172), (41, 47, 57), (248, 250, 252), (99, 165, 255), (32, 37, 46), (99, 165, 255)),
    ((244, 246, 250), (194, 220, 250), (232, 237, 243), (22, 33, 51), (21, 79, 165), (222, 229, 238), (21, 79, 165)),
    ((8, 17, 39), (40, 70, 131), (24, 43, 76), (224, 242, 255), (94, 205, 255), (15, 31, 63), (94, 205, 255)),
    ((15, 31, 24), (44, 81, 54), (33, 58, 43), (229, 255, 232), (118, 232, 155), (24, 46, 34), (118, 232, 155)),
    ((34, 26, 48), (94, 66, 129), (65, 48, 85), (250, 231, 255), (228, 155, 255), (51, 37, 70), (228, 155, 255)),
    ((20, 19, 12), (76, 56, 25), (46, 38, 22), (255, 220, 147), (255, 192, 71), (35, 29, 17), (255, 192, 71)),
    ((0, 0, 0), (35, 53, 65), (27, 27, 27), (250, 250, 250), (100, 230, 240), (16, 16, 16), (100, 230, 240)),
    ((5, 24, 42), (17, 94, 123), (18, 56, 82), (230, 250, 255), (73, 224, 244), (9, 44, 66), (73, 224, 244)),
    ((255, 237, 243), (238, 173, 200), (252, 224, 237), (66, 26, 48), (157, 38, 91), (247, 211, 226), (157, 38, 91)),
    ((16, 8, 29), (69, 29, 91), (39, 23, 67), (246, 239, 255), (63, 247, 227), (32, 16, 49), (63, 247, 227)),
    ((191, 204, 146), (153, 172, 108), (180, 195, 135), (29, 48, 21), (48, 91, 30), (165, 182, 120), (48, 91, 30)),
    ((231, 246, 254), (174, 217, 245), (220, 239, 252), (20, 48, 76), (19, 106, 163), (208, 231, 246), (19, 106, 163)),
)
