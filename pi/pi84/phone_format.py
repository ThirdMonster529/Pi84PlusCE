"""Local-only helpers for the Pi84 Bluetooth Lab (no Bluetooth dependencies)."""
import json
import os
import re
import stat
import tempfile
import unicodedata
from pathlib import Path

MAX_FILE = 1024 * 1024
MAX_CONTACTS = 100
MAC = re.compile(r"[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}\Z")


def safe_text(value, limit=300):
    """Never pass remote terminal escape codes, bidi controls or newlines through."""
    return "".join(c if not unicodedata.category(c).startswith("C") else " "
                   for c in str(value)[:limit])


def number(value):
    value = re.sub(r"[ ()-]", "", value.strip())
    if not re.fullmatch(r"\+?[0-9]{3,15}", value):
        raise ValueError("Enter one phone number (3–15 digits, optional +).")
    return value


def bmessage(to, body):
    to = number(to)
    if not body.strip() or len(body) > 160 or any(
        unicodedata.category(c).startswith("C") for c in body
    ) or "END:MSG" in body.upper():
        raise ValueError("Use a single line of 1–160 printable characters without MAP markers.")
    block = ("BEGIN:MSG\r\n" + body + "\r\nEND:MSG\r\n").encode("utf-8")
    header = (
        "BEGIN:BMSG\r\nVERSION:1.0\r\nSTATUS:UNREAD\r\nTYPE:SMS_GSM\r\n"
        "FOLDER:telecom/msg/outbox\r\nBEGIN:BENV\r\nBEGIN:VCARD\r\n"
        "VERSION:2.1\r\nN:;\r\nTEL:" + to + "\r\nEND:VCARD\r\n"
        "BEGIN:BBODY\r\nCHARSET:UTF-8\r\nLENGTH:" + str(len(block)) + "\r\n"
    ).encode("ascii")
    return header + block + b"END:BBODY\r\nEND:BENV\r\nEND:BMSG\r\n"


def message_body(data):
    if len(data) > MAX_FILE:
        raise ValueError("Message too large.")
    # MAP SMS bodies requested as UTF-8. Do not interpret native PDUs or MIME.
    text = data.decode("utf-8", errors="strict").replace("\r\n", "\n")
    if not text.startswith("BEGIN:BMSG\n"):
        raise ValueError("Not a bMessage.")
    pos = text.find("BEGIN:BBODY\n")
    if pos < 0:
        raise ValueError("No bMessage body.")
    prefix = text[:pos]
    if not re.search(r"(?m)^TYPE:SMS_(?:GSM|CDMA)$", prefix):
        raise ValueError("Not a plain SMS body; only text SMS is supported.")
    section = text[pos:]
    start = section.find("BEGIN:MSG\n")
    end = section.rfind("\nEND:MSG\n")
    if start == -1 or end < start or not section[end:].startswith("\nEND:MSG\nEND:BBODY"):
        raise ValueError("Unsupported or incomplete bMessage body.")
    if re.search(r"(?mi)^ENCODING:(?!8BIT\s*$).+", section[:start]):
        raise ValueError("Native/encoded SMS is not supported.")
    charset = re.search(r"(?mi)^CHARSET:(.+)$", section[:start])
    if charset and charset.group(1).strip().upper() not in ("UTF-8", "UTF8"):
        raise ValueError("Non-UTF-8 SMS is not supported.")
    return section[start + len("BEGIN:MSG\n"):end].replace("\n/END:MSG", "\nEND:MSG")


def bounded_read(path, limit=MAX_FILE):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_nlink != 1:
            raise ValueError("Unsafe local file.")
        data = f.read(limit + 1)
        if len(data) > limit:
            raise ValueError("File exceeds the safety limit.")
        return data


def parse_vcard(data):
    """Read vCard 3.0 name and plain telephone fields, never photos or notes."""
    text = data.decode("utf-8", errors="replace").replace("\r\n", "\n")
    text = re.sub(r"\n[ \t]", "", text)
    name, fallback, nums = "", "", []
    for line in text.splitlines():
        key, sep, val = line.partition(":")
        if not sep:
            continue
        field = key.split(";", 1)[0].split(".")[-1].upper()
        if field == "FN":
            name = val
        elif field == "N":
            fallback = val.replace(";", " ").strip()
        elif field == "TEL":
            # Skip URI extensions, non-number fields and email addresses.
            try:
                n = number(re.sub(r"^tel:", "", val, flags=re.I))
                if n not in nums:
                    nums.append(n)
            except ValueError:
                pass
    return safe_text(name or fallback or "Unnamed", 100), nums[:20]


class Contacts:
    def __init__(self, root=None):
        self.root = Path(root) if root else Path.home() / ".pi84-bt-lab"
        self.path = self.root / "contacts.json"

    def _check(self):
        self.root.mkdir(mode=0o700, exist_ok=True)
        st = self.root.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise ValueError("Contact directory must be yours and private (0700).")

    def load(self):
        self._check()
        try:
            data = json.loads(bounded_read(self.path, 64 * 1024))
        except FileNotFoundError:
            return []
        if not isinstance(data, list) or len(data) > MAX_CONTACTS:
            raise ValueError("Invalid saved contacts.")
        for item in data:
            if not isinstance(item, dict) or set(item) != {"name", "number"}:
                raise ValueError("Invalid saved contact.")
            if not isinstance(item["name"], str) or not isinstance(item["number"], str):
                raise ValueError("Invalid saved contact.")
            item["name"] = safe_text(item["name"], 100)
            item["number"] = number(item["number"])
        return data

    def save(self, data):
        self._check()
        if len(data) > MAX_CONTACTS:
            raise ValueError("Contact limit reached (100).")
        temp = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                                             dir=self.root, delete=False) as f:
                temp = Path(f.name)
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp, self.path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)

    def add(self, name, phone):
        name = safe_text(name.strip(), 100)
        if not name:
            raise ValueError("Name is required.")
        phone = number(phone)
        data = self.load()
        data = [r for r in data if r["number"] != phone]
        data.append({"name": name, "number": phone})
        self.save(data)

    def remove(self, index):
        data = self.load()
        if not 0 <= index < len(data):
            raise ValueError("Invalid contact.")
        del data[index]
        self.save(data)
