"""Opt-in native USB file installation. No calculator OS writes or deletion.

The helper uses TiLP's normal file transfer protocol, not CDC. A/B updates
write a verified inactive slot and its marker first; the old app remains.
"""
import argparse
import base64
import os
import struct
import subprocess
import tempfile
import time
import zlib
from pathlib import Path
from .release_format import version_number

HELPER = "/usr/local/sbin/pi84-native-link"
LIBS = ("LibLoad","GRAPHX","FONTLIBC","KEYPADC","FILEIOC","USBDRVCE","SRLDRVCE","MSDDRVCE","FATDRVCE","LCDDRVCE")
MAGIC = b"**TI83F*\x1a\x0a\x00"


def native_device(sysfs=Path("/sys/bus/usb/devices")):
    matches=[]
    for p in sysfs.glob("*"):
        try:
            if (p/"idVendor").read_text().strip().lower()=="0451" and (p/"idProduct").read_text().strip().lower() in ("e003","e008"):
                matches.append((p.name,(p/"busnum").read_text().strip(),(p/"devnum").read_text().strip()))
        except OSError:
            pass
    return matches[0] if len(matches)==1 else None


def entries(blob):
    if len(blob)<57 or blob[:11]!=MAGIC or len(blob)!=57+struct.unpack_from("<H",blob,53)[0] or sum(blob[55:-2])&65535!=struct.unpack_from("<H",blob,len(blob)-2)[0]:
        raise ValueError("Invalid TI file checksum or length.")
    p=55
    while p<len(blob)-2:
        m,n,typ=struct.unpack_from("<HHB",blob,p)
        if m!=13 or p+17+n>len(blob)-2 or n!=struct.unpack_from("<H",blob,p+15)[0]:
            raise ValueError("Invalid TI variable.")
        name=blob[p+5:p+13].rstrip(b"\0").decode("ascii")
        data=blob[p+17:p+17+n]
        yield name,typ,data,blob[p:p+17+n]
        p+=17+n
    if p!=len(blob)-2:raise ValueError("Invalid TI variable length.")


def wrap(entry):
    return MAGIC+b"Pi84 native USB".ljust(42,b"\0")+struct.pack("<H",len(entry))+entry+struct.pack("<H",sum(entry)&65535)


def appvar(name,data):
    raw=struct.pack("<H",len(data))+data
    return wrap(struct.pack("<HHB8sBBH",13,len(raw),21,name.encode().ljust(8,b"\0"),0,0x80,len(raw))+raw)


def marker(version,raw):
    return b"P84M"+struct.pack("<IHI",version,len(raw),zlib.crc32(raw)&0xffffffff)


def valid_marker(meta,program):
    if not meta or not program or len(meta)!=14 or meta[:4]!=b"P84M" or program[:2]!=b"\xef\x7b":
        return 0
    version,size,crc=struct.unpack_from("<IHI",meta,4)
    return version if 0<version<=0xffffff and len(program)==size and zlib.crc32(program)&0xffffffff==crc else 0


class Link:
    def __init__(self,folder):
        self.folder=Path(folder)
        self.index=0
        self.device=native_device()

    def run(self,*args):
        if not self.device or native_device()!=self.device:
            raise RuntimeError("Native USB device changed. Reconnect and retry.")
        result=subprocess.run([HELPER,*map(str,args)],timeout=40,capture_output=True,text=True)
        if result.returncode:
            raise RuntimeError("Native USB operation failed. Check home screen, cable and helper.")
        return result.stdout

    def list(self):
        result=self.run("list")
        if "MODEL TI84PCE" not in result.splitlines():
            raise RuntimeError("Unsupported calculator.")
        found={}
        for line in result.splitlines():
            if line.startswith("VAR "):
                _,typ,name,size=line.split()
                found[(name,int(typ))]=int(size)
        return found

    def read(self,name,typ):
        self.index+=1
        path=self.folder/f"read-{self.index}.{'8xp' if typ==6 else '8xv'}"
        self.run("read",name,typ,path)
        rows=list(entries(path.read_bytes()))
        if len(rows)!=1 or rows[0][:2]!=(name,typ):
            raise RuntimeError("Native readback variable mismatch.")
        return rows[0][2]

    def send(self,blob):
        rows=list(entries(blob))
        if len(rows)!=1:raise ValueError("Only single variables allowed.")
        name,typ,data,_=rows[0]
        self.index+=1
        path=self.folder/f"send-{self.index}.{'8xp' if typ==6 else '8xv'}"
        path.write_bytes(blob)
        self.run("send",path)
        if self.read(name,typ)!=data:
            raise RuntimeError("Native transfer readback failed.")


def sync(link, root, report=print, *, migration=False):
    from .native_assets import LAUNCHER, CLIBS, UPDATER
    root=Path(root)
    want=version_number((root/"VERSION").read_text().strip())
    launcher=base64.b64decode(LAUNCHER)
    libs=base64.b64decode(CLIBS)
    slots=[(root/"calculator"/f"P84{x}.8xp").read_bytes() for x in "AB"]
    existing=link.list()
    types={"PI84":6,"P84UPD":6,"P84A":6,"P84B":6,"P84MA":21,"P84MB":21,**{name:21 for name in LIBS}}
    if any(name in types and types[name]!=typ for name,typ in existing):
        raise RuntimeError("Name collision with a non-Pi84 variable. Resolve manually.")
    # Never overwrite shared C libraries. Fill missing ones from the signed bundle.
    for name,typ,data,entry in entries(libs):
        if name not in LIBS or typ!=21:raise ValueError("Unexpected library.")
        if (name,typ) not in existing:
            link.send(wrap(entry))
            report("Installed library "+name)
        elif existing[(name,typ)]!=len(data):
            report("Preserved existing library "+name+"; verify compatibility if needed.")
    # Install a missing helper from the signed runtime, without replacing a
    # working updater or touching the chat slots.
    updater=base64.b64decode(UPDATER)
    row=list(entries(updater))
    if len(row)!=1 or row[0][:2]!=("P84UPD",6):raise ValueError("Invalid updater.")
    if want>=0x600:
        expected=row[0][2]
        if ("P84UPD",6) not in existing or link.read("P84UPD",6)!=expected:
            if not migration:
                report("Install v0.6 recovery updater manually before native sync.")
                return
            link.send(updater)
            report("Installed verified single-program updater")
        # Do not overwrite the sole program through native auto-sync; the
        # dedicated updater owns recovery and normal firmware replacement.
        if migration:
            if ("PI84",6) not in existing or link.read("PI84",6)!=list(entries(launcher))[0][2]:
                link.send(launcher)
            report("Open P84UPD and use ALPHA to select v0.6 firmware.")
        else:
            report("Use P84UPD for calculator updates.")
        return
    if ("P84UPD",6) not in existing:
        link.send(updater)
        report("Installed and verified P84UPD updater")
    old=[]
    for x in "AB":
        name,meta="P84"+x,"P84M"+x
        program=link.read(name,6)[2:] if (name,6) in existing else b""
        record=link.read(meta,21)[2:] if (meta,21) in existing else b""
        old.append(valid_marker(record,program))
    # Preserve a newer validated calculator version even if the Pi is older.
    if max(old)>want:
        report("Newer calculator slot retained.")
        return
    if max(old)<want:
        # Keep the strongest valid slot; when no marker exists, preserve a
        # possible old launcher-fallback A by writing B first.
        active=0 if old[0]>=old[1] else 1
        if old==[0,0] and ("P84A",6) not in existing: active=1
        target=1-active
        name="P84"+("B" if target else "A")
        blob=slots[target]
        row=list(entries(blob))[0]
        if row[0]!=name or row[1]!=6:raise ValueError("Wrong slot file.")
        raw=row[2][2:]
        # A valid marker is authoritative only after program readback.
        link.send(blob)
        link.send(appvar("P84M"+("B" if target else "A"),marker(want,raw)))
        report("Installed and verified "+name)
    else:
        report("Current calculator slot already verified.")
    # Launcher is written last, once a complete validated slot exists.
    expected=list(entries(launcher))[0][2]
    if ("PI84",6) not in existing or link.read("PI84",6)!=expected:
        link.send(launcher)
        report("Installed and verified PI84 launcher")
    report("Native sync complete; launch PI84 manually.")


def automatic(config, root):
    if not config.get("native_usb") or not Path(HELPER).is_file():
        return
    from .update_assets import PENDING
    if PENDING.exists():
        return
    with tempfile.TemporaryDirectory(prefix="pi84-native-") as folder:
        sync(Link(folder),root,lambda msg: __import__("logging").getLogger("pi84.native").info("%s",msg))


def main():
    parser=argparse.ArgumentParser(description="Opt-in native TI-84 Plus CE USB transfer")
    modes=parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--probe",action="store_true")
    modes.add_argument("--sync",action="store_true")
    modes.add_argument("--enable-auto",action="store_true")
    modes.add_argument("--disable-auto",action="store_true")
    a=parser.parse_args()
    from .config import Config
    if a.enable_auto or a.disable_auto:
        Config().update(native_usb=a.enable_auto)
        print("Automatic native USB sync", "enabled" if a.enable_auto else "disabled")
        return
    if subprocess.run(["systemctl","is-active","--quiet","pi84"],check=False).returncode==0:
        raise SystemExit("Stop pi84.service before manual native transfer.")
    if not native_device():
        raise SystemExit("No single native TI USB device detected. Exit Pi84 first.")
    with tempfile.TemporaryDirectory(prefix="pi84-native-") as d:
        link=Link(d)
        if a.probe:
            for (name,typ),size in link.list().items():print(f"{name} type={typ} size={size}")
        else:
            sync(link,Path(__file__).resolve().parents[1],migration=True)


if __name__=="__main__":
    main()
