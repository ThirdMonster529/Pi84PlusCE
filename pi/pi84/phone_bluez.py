"""Thin BlueZ 5.66 D-Bus client. No Pi84 runtime or SDK dependency."""
from contextlib import contextmanager
from pathlib import Path
import tempfile
import time

from .phone_format import MAC, MAX_FILE, bounded_read, bmessage, message_body, parse_vcard

OBEX = "org.bluez.obex"
PROPS = "org.freedesktop.DBus.Properties"
MANAGER = "org.freedesktop.DBus.ObjectManager"
TRANSFER = OBEX + ".Transfer1"
MAP = OBEX + ".MessageAccess1"
PBAP = OBEX + ".PhonebookAccess1"
TIMEOUT = 35
PROFILES = {"00001132": "MAP message server", "0000112f": "PBAP phonebook server",
            "0000111f": "HFP audio gateway", "0000111e": "HFP hands-free",
            "00001133": "MAP notification server"}


class LinkError(RuntimeError):
    pass


def message_rows(raw):
    """Bookworm returns a{oa{sv}}, not the array of pairs in some API docs."""
    pairs = raw.items() if hasattr(raw, "items") else raw
    return [(str(path), dict(props)) for path, props in pairs]


class Bluez:
    def __init__(self):
        import dbus
        from dbus.mainloop.glib import DBusGMainLoop
        from gi.repository import GLib
        DBusGMainLoop(set_as_default=True)
        self.dbus = dbus
        self.ctx = GLib.MainContext.default()
        self.system = dbus.SystemBus()
        self.bus = dbus.SessionBus()
        self.address = None
        self.source = None

    def iface(self, path, interface, system=False):
        bus, service = (self.system, "org.bluez") if system else (self.bus, OBEX)
        return self.dbus.Interface(bus.get_object(service, path, introspect=False), interface)

    def call(self, path, interface, method, *args, system=False, signature=None, timeout=TIMEOUT):
        # With introspection off, type complex/empty dictionaries explicitly;
        # signatures are supplied for all methods, including object paths.
        fn = getattr(self.iface(path, interface, system), method)
        kwargs = {"timeout": timeout}
        if signature is not None:
            kwargs["signature"] = signature
        return fn(*args, **kwargs)

    def filters(self, count=20, offset=0):
        return self.dbus.Dictionary({"MaxCount": self.dbus.UInt16(count),
                                     "Offset": self.dbus.UInt16(offset)}, signature="sv")

    def objects(self):
        return self.call("/", MANAGER, "GetManagedObjects", system=True, signature="")

    def devices(self):
        objects = self.objects()
        rows = []
        for path, interfaces in objects.items():
            d = interfaces.get("org.bluez.Device1")
            if not d or not d.get("Paired") or not MAC.fullmatch(str(d.get("Address", ""))):
                continue
            adapter = objects.get(d.get("Adapter"), {}).get("org.bluez.Adapter1", {})
            source = str(adapter.get("Address", ""))
            if not MAC.fullmatch(source):
                continue
            rows.append((str(path), str(d["Address"]), str(d.get("Alias", d["Address"])),
                         source, bool(d.get("Connected")), list(d.get("UUIDs", []))))
        return sorted(rows, key=lambda d: (d[2].lower(), d[1]))

    def choose(self, row):
        self.address, self.source = row[1], row[3]

    def selected(self):
        for row in self.devices():
            if (row[1], row[3]) == (self.address, self.source):
                return row
        raise LinkError("Select a paired phone first (menu option 2).")

    @contextmanager
    def session(self, target):
        self.selected()
        options = self.dbus.Dictionary({"Target": target, "Source": self.source}, signature="sv")
        path = str(self.call("/org/bluez/obex", OBEX + ".Client1", "CreateSession",
                             self.address, options, signature="sa{sv}"))
        try:
            yield path
        finally:
            try:
                self.call("/org/bluez/obex", OBEX + ".Client1", "RemoveSession",
                          self.dbus.ObjectPath(path), signature="o", timeout=5)
            except Exception:
                print("Warning: OBEX session cleanup failed; restart the lab before retrying.")

    def folders(self, path):
        return [str(f.get("Name", "")) for f in self.call(
            path, MAP, "ListFolders", self.filters(50), signature="a{sv}")]

    @contextmanager
    def map_session(self):
        with self.session("map") as path:
            # New sessions start at root; walk standard folders one step at a time.
            for folder in ("telecom", "msg"):
                self.call(path, MAP, "SetFolder", folder, signature="s")
            yield path

    def messages(self, path, folder="inbox", count=20, offset=0):
        if folder not in ("inbox", "sent", "outbox", "draft", "deleted"):
            raise ValueError("Unknown message folder.")
        raw = self.call(path, MAP, "ListMessages", folder, self.filters(count, offset),
                        signature="sa{sv}")
        rows = message_rows(raw)
        return [(p, d) for p, d in rows[:count] if p.startswith(path + "/")]

    def transfer(self, session, path, iface, method, args, signature):
        """Subscribe *before* requesting a transfer. Tiny transfers can finish
        and disappear before a polling client sees the object."""
        result, states, errors = [], {}, []
        prefix = session + "/"

        def signal(interface, changed, invalidated, path=None):
            if interface != TRANSFER or not str(path).startswith(prefix):
                return
            key = str(path)
            if key in states or len(states) < 64:
                states.setdefault(key, {}).update(changed)

        def reply(transfer_path, properties):
            result.append(str(transfer_path))
            # Do not overwrite a status signal that preceded the method reply.
            states[str(transfer_path)] = {**dict(properties), **states.get(str(transfer_path), {})}

        def error(exc):
            errors.append(exc)

        match = self.bus.add_signal_receiver(
            signal, signal_name="PropertiesChanged", dbus_interface=PROPS,
            bus_name=OBEX, arg0=TRANSFER, path_keyword="path")
        completed = False
        try:
            fn = getattr(self.iface(path, iface), method)
            fn(*args, signature=signature, timeout=TIMEOUT,
               reply_handler=reply, error_handler=error)
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                # Limit work per iteration so a signal flood cannot defeat the deadline.
                for _ in range(100):
                    if not self.ctx.pending():
                        break
                    self.ctx.iteration(False)
                if errors:
                    raise errors[0]
                if result:
                    p = result[0]
                    if not p.startswith(prefix):
                        raise LinkError("Unexpected OBEX transfer path.")
                    state = states[p]
                    if int(state.get("Transferred", 0)) > MAX_FILE or int(state.get("Size", 0)) > MAX_FILE:
                        raise LinkError("OBEX transfer exceeds 1 MiB safety limit.")
                    if state.get("Status") == "complete":
                        completed = True
                        return state
                    if state.get("Status") == "error":
                        raise LinkError("Phone/OBEX reported transfer failure.")
                time.sleep(0.05)
            raise LinkError("OBEX transfer timed out; result unknown.")
        finally:
            match.remove()
            if not completed and result and result[0].startswith(prefix):
                try:
                    self.call(result[0], TRANSFER, "Cancel", signature="", timeout=5)
                except Exception:
                    pass

    def read(self, session, message):
        if not message.startswith(session + "/"):
            raise LinkError("Message is outside selected session.")
        with tempfile.TemporaryDirectory(prefix="pi84-bt-") as folder:
            dest = Path(folder) / "message.bmsg"
            self.transfer(session, message, OBEX + ".Message1", "Get",
                          (str(dest), self.dbus.Boolean(False)), "sb")
            return message_body(bounded_read(dest))

    def send(self, to, body):
        encoded = bmessage(to, body)
        with tempfile.TemporaryDirectory(prefix="pi84-bt-") as folder:
            src = Path(folder) / "outgoing.bmsg"
            src.write_bytes(encoded)
            with self.map_session() as path:
                opts = self.dbus.Dictionary({"Transparent": self.dbus.Boolean(False),
                                             "Retry": self.dbus.Boolean(False),
                                             "Charset": "utf8"}, signature="sv")
                self.transfer(path, path, MAP, "PushMessage", (str(src), "outbox", opts), "ssa{sv}")

    @contextmanager
    def phonebook(self):
        with self.session("pbap") as path:
            self.call(path, PBAP, "Select", "int", "pb", signature="ss")
            yield path

    def contacts(self, path, offset=0):
        rows = self.call(path, PBAP, "List", self.filters(20, offset), signature="a{sv}")
        return [(str(handle), str(name)) for handle, name in list(rows)[:20]]

    def contact(self, path, handle):
        with tempfile.TemporaryDirectory(prefix="pi84-bt-") as folder:
            dest = Path(folder) / "contact.vcf"
            filters = self.dbus.Dictionary({
                "Format": "vcard30",
                "Fields": self.dbus.Array(["N", "FN", "TEL"], signature="s")
            }, signature="sv")
            self.transfer(path, path, PBAP, "Pull", (handle, str(dest), filters), "ssa{sv}")
            return parse_vcard(bounded_read(dest, 128 * 1024))

    def status(self):
        objects = self.objects()
        adapters = [v["org.bluez.Adapter1"] for v in objects.values()
                    if "org.bluez.Adapter1" in v]
        return [(bool(a.get("Powered")), bool(a.get("Discovering"))) for a in adapters]
