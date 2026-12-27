"""Official Bluetooth media controller; no Spotify account or audio routing.

Only the selected, paired phone's BlueZ AVRCP target is accessed. Artwork
lookup is explicit, in-memory only, and never downloads audio.
"""
from io import BytesIO
import json
import re
import time
import unicodedata
from urllib.parse import urljoin, urlsplit, urlunsplit
from .phone_format import MAC, safe_text

BLUEZ = "org.bluez"
DEVICE = BLUEZ + ".Device1"
PLAYER = BLUEZ + ".MediaPlayer1"
CONTROL = BLUEZ + ".MediaControl1"
TARGET = "0000110c-0000-1000-8000-00805f9b34fb"
MANAGER = "org.freedesktop.DBus.ObjectManager"
PROPS = "org.freedesktop.DBus.Properties"
ART_SIDE = 64
ART_BYTES = ART_SIDE * ART_SIDE
ACTIONS = {"play": "Play", "pause": "Pause", "next": "Next", "previous": "Previous"}
UA = "Pi84-MusicRemote/0.7.2 (https://github.com/ThirdMonster529/Pi84PlusCE)"
MBID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
MAX_IMAGE = 512000
_last_lookup = 0.0


class MusicError(ValueError):
    pass


def clean(value, limit):
    return safe_text(str(value), limit).replace("\n", " ").replace("\r", " ").strip()


def _ms(value):
    try:
        v = int(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return v if 0 <= v < 2**32-1 else None


def _snapshot(props, device):
    track = props.get("Track") or {}
    status = str(props.get("Status", "unknown"))
    return {
        "device": clean(device, 32),
        "title": clean(track.get("Title", ""), 72),
        "artist": clean(track.get("Artist", ""), 60),
        "album": clean(track.get("Album", ""), 60),
        "status": status if status in ("playing", "paused", "stopped", "forward-seek", "reverse-seek", "error") else "unknown",
        "position": _ms(props.get("Position")),
        "duration": _ms(track.get("Duration")),
    }


class Remote:
    """Small synchronous system-bus client; no session bus or audio endpoints."""
    def __init__(self, bus=None, dbus_module=None):
        if dbus_module is None:
            try:
                import dbus as dbus_module
            except ImportError:
                raise MusicError("Install Bluetooth support; see Help.") from None
        self.dbus = dbus_module
        self.bus = bus if bus is not None else self.dbus.SystemBus()

    def call(self, path, interface, method, *args, signature="", timeout=2):
        obj = self.bus.get_object(BLUEZ, path, introspect=False)
        return getattr(self.dbus.Interface(obj, interface), method)(*args, signature=signature, timeout=timeout)

    def objects(self):
        return self.call("/", MANAGER, "GetManagedObjects")

    @staticmethod
    def device(objects, address):
        if not isinstance(address, str) or not MAC.fullmatch(address):
            raise MusicError("Select a paired phone in Bluetooth settings.")
        rows = [(str(path), interfaces[DEVICE]) for path, interfaces in objects.items()
                if DEVICE in interfaces and interfaces[DEVICE].get("Paired")
                and str(interfaces[DEVICE].get("Address", "")).upper() == address.upper()]
        if len(rows) != 1:
            raise MusicError("Selected phone is not uniquely paired. Check Bluetooth settings.")
        return rows[0]

    @staticmethod
    def player(objects, path):
        # Prefer the addressed player reported by MediaControl1. Never pick
        # a player on a different phone or a non-addressed ambiguous player.
        control = objects[path].get(CONTROL, {})
        players = {str(p): interfaces[PLAYER] for p, interfaces in objects.items()
                   if PLAYER in interfaces and str(p).startswith(path + "/")
                   and str(interfaces[PLAYER].get("Device", path)) == path}
        addressed = str(control.get("Player", ""))
        if addressed in players:
            return addressed, players[addressed]
        if len(players) == 1:
            return next(iter(players.items()))
        raise MusicError("No active media player. Start music on your phone and Connect media or Refresh.")

    def operation(self, address, action="refresh"):
        if action not in {"refresh", "connect", *ACTIONS}:
            raise MusicError("Unsupported media action.")
        objects = self.objects()
        path, device = self.device(objects, address)
        if action == "connect":
            if not any(str(u).lower() == TARGET for u in device.get("UUIDs", [])):
                raise MusicError("This phone has not advertised an AVRCP media target.")
            # Never connect the A2DP profile or all device profiles implicitly.
            self.call(path, DEVICE, "ConnectProfile", TARGET, signature="s", timeout=8)
            return None
        try:
            player, props = self.player(objects, path)
            interface=PLAYER
        except MusicError:
            # Older phones may expose AVRCP control but no addressed metadata
            # player. Do not hide working controls or invent track information.
            control=objects[path].get(CONTROL, {})
            if not control.get("Connected"):raise
            player,props,interface=path,{},CONTROL
        if action != "refresh":
            self.call(player, interface, ACTIONS[action])
            # State may arrive asynchronously; do not reissue the command.
            return None
        result=_snapshot(props, device.get("Alias", "Phone"))
        result["metadata"]=interface==PLAYER
        return result


def operate(address, action="refresh"):
    try:
        return Remote().operation(address, action)
    except MusicError:
        raise
    except Exception:
        if action in ACTIONS:
            raise MusicError("Media command result unknown. Check your phone; refresh before retrying.") from None
        raise MusicError("Bluetooth media unavailable. Check the phone and paired connection.") from None


def track_key(track):
    return tuple(track.get(k, "") for k in ("title", "artist", "album"))


def _norm(s):
    return " ".join(unicodedata.normalize("NFKC", str(s)).casefold().split())


def _quote(s):
    # Lucene quoted literal, no user-supplied field selectors.
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _bytes(response, limit, deadline):
    result = bytearray()
    for part in response.iter_content(8192):
        if time.monotonic() > deadline or len(result) + len(part) > limit:
            raise MusicError("Artwork response too large or slow.")
        result.extend(part)
    return bytes(result)


def _safe_art_url(url):
    """Only HTTPS Cover Art Archive/Internet Archive image redirects."""
    u = urlsplit(url)
    host = u.hostname or ""
    if (u.scheme not in ("http", "https") or u.username or u.password or u.port not in (None, 443)
            or u.fragment or not (host == "coverartarchive.org" or host == "archive.org" or host.endswith(".archive.org"))):
        raise MusicError("Artwork provider returned an unsupported redirect.")
    # CAA sometimes advertises HTTP; upgrade to HTTPS instead of sending plaintext.
    return urlunsplit(("https", u.netloc, u.path, u.query, ""))


def _find_group(data, album, artist):
    for row in data.get("release-groups", [])[:5]:
        if not isinstance(row, dict):
            continue
        credits = row.get("artist-credit", [])
        credit = "".join(str(x.get("name", "")) + str(x.get("joinphrase", "")) for x in credits if isinstance(x, dict))
        if (_norm(row.get("title", "")) == _norm(album) and _norm(credit) == _norm(artist)
                and MBID.fullmatch(str(row.get("id", "")))):
            return row["id"]
    raise MusicError("No matching album artwork found.")


def _decode_art(raw):
    from PIL import Image
    # A 250px thumbnail should not decode into a huge allocation. Check
    # dimensions before conversion/loading and accept only ordinary stills.
    with Image.open(BytesIO(raw), formats=["JPEG", "PNG"]) as source:
        w, h = source.size
        if not 1 <= w <= 1024 or not 1 <= h <= 1024 or w*h > 1_048_576:
            raise MusicError("Artwork image is too large.")
        image = source.convert("RGB")
        image.thumbnail((ART_SIDE, ART_SIDE))
        canvas = Image.new("RGB", (ART_SIDE, ART_SIDE), (0, 0, 0))
        canvas.paste(image, ((ART_SIDE-image.width)//2, (ART_SIDE-image.height)//2))
        return bytes(16 + 36*((r*5+127)//255) + 6*((g*5+127)//255) + ((b*5+127)//255) for r,g,b in canvas.getdata())


def artwork(track):
    """Get representative release-group art after user approval, no disk cache."""
    global _last_lookup
    album, artist = track.get("album", ""), track.get("artist", "")
    if not album or not artist:
        raise MusicError("Album and artist metadata are needed for artwork.")
    now = time.monotonic()
    if now - _last_lookup < 2:
        raise MusicError("Wait a moment before requesting artwork again.")
    _last_lookup = now
    try:
        import requests
        deadline = now + 18
        with requests.Session() as session:
            session.trust_env = False
            with session.get("https://musicbrainz.org/ws/2/release-group",
                             params={"query": "releasegroup:" + _quote(album) + " AND artist:" + _quote(artist),
                                     "fmt": "json", "limit": 5},
                             headers={"User-Agent": UA, "Accept": "application/json"},
                             stream=True, timeout=(3, 4), allow_redirects=False) as response:
                if response.status_code != 200:
                    raise MusicError("Artwork lookup unavailable. Try later.")
                group = _find_group(json.loads(_bytes(response, 128000, deadline)), album, artist)
            url = "https://coverartarchive.org/release-group/" + group + "/front-250"
            for _ in range(5):
                url = _safe_art_url(url)
                if time.monotonic() > deadline:
                    raise MusicError("Artwork request timed out.")
                with session.get(url, headers={"User-Agent": UA, "Accept": "image/jpeg, image/png"},
                                 stream=True, timeout=(3, 4), allow_redirects=False) as response:
                    if response.status_code in (301, 302, 303, 307, 308):
                        url = urljoin(url, response.headers.get("Location", ""))
                        continue
                    if response.status_code != 200 or response.headers.get("Content-Type", "").split(";")[0].lower() not in ("image/jpeg", "image/png"):
                        raise MusicError("No cover image available.")
                    return _decode_art(_bytes(response, MAX_IMAGE, deadline))
            raise MusicError("Too many artwork redirects.")
    except MusicError:
        raise
    except Exception:
        raise MusicError("Album artwork unavailable. Music controls still work.") from None
