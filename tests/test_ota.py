import ctypes
import hashlib
import io
import json
import os
from pathlib import Path
import pty
import select
import serial
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import zlib

from pi84 import __version__, protocol as p, update_assets
from pi84.config import Config
from pi84.release_format import ti_payload, extract_runtime, version_number, read_manifest
from pi84.service import Session

ROOT=Path(__file__).resolve().parents[1]
RELEASE_VERSION = version_number(__version__)
sys.path.insert(0,str(ROOT/"pi/bootstrap"))
import ota


class ReleaseTests(unittest.TestCase):
    def test_ti_program_slot_and_crc(self):
        for slot,name in enumerate(("P84A.8xp","P84B.8xp")):
            blob=(ROOT/"release"/name).read_bytes()
            raw=ti_payload(blob,slot)
            self.assertEqual(raw[:2],b"\xef\x7b")
            with self.assertRaises(ValueError):ti_payload(blob,1-slot)
            bad=bytearray(blob);bad[100]^=1
            with self.assertRaises(ValueError):ti_payload(bad,slot)

    def test_version_validation(self):
        self.assertEqual(version_number("0.2.0"),512)
        self.assertGreater(version_number("1.0.0"),version_number("0.255.255"))
        for invalid in ("v1","0.0.0","1.2.256","../bad","1.02.3"):
            with self.assertRaises(ValueError):version_number(invalid)

    def test_extract_rejects_path_and_symlink(self):
        for name,kind in (("../bad",tarfile.REGTYPE),("pi84/bad.py",tarfile.SYMTYPE)):
            stream=io.BytesIO()
            with tarfile.open(fileobj=stream,mode="w:gz") as tar:
                info=tarfile.TarInfo(name);info.type=kind;info.linkname="/etc/passwd";info.size=0
                tar.addfile(info,io.BytesIO())
            with tempfile.TemporaryDirectory() as dest:
                with self.assertRaises(ValueError):extract_runtime(stream.getvalue(),dest,__version__)

    def test_signed_stage_tamper_downgrade_and_rollback(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); releases=root/"releases";releases.mkdir()
            old=releases/"0.1.0";old.mkdir();(old/"VERSION").write_text("0.1.0")
            current=root/"current";current.symlink_to(old)
            private=root/"private.pem";public=root/"public.pem"
            subprocess.run(["openssl","genpkey","-algorithm","ED25519","-out",str(private)],check=True,capture_output=True)
            subprocess.run(["openssl","pkey","-in",str(private),"-pubout","-out",str(public)],check=True,capture_output=True)
            output=root/"publish"
            subprocess.run([sys.executable,str(ROOT/"tools/sign_release.py"),str(private),"--out",str(output)],check=True,capture_output=True)
            def fake(url,max_size,deadline):
                return (output/url.rsplit("/",1)[-1]).read_bytes()
            failed=root/"failed";pending=root/"pending"
            # Failed signature is rejected before downloading/extracting a runtime.
            sig=output/"pi84-manifest.sig";valid=sig.read_bytes();sig.write_bytes(bytes(64))
            with self.assertRaisesRegex(ValueError,"signature"):
                ota.stage("owner/repo",public,old,releases,failed,fake)
            sig.write_bytes(valid)
            asset=output/"pi84-runtime.tar.gz";valid_asset=asset.read_bytes()
            tampered=bytearray(valid_asset);tampered[-1]^=5;asset.write_bytes(tampered)
            with self.assertRaisesRegex(ValueError,"hash"):
                ota.stage("owner/repo",public,old,releases,failed,fake)
            asset.write_bytes(valid_asset)
            new=ota.stage("owner/repo",public,old,releases,failed,fake)
            self.assertEqual(new.name,__version__)
            # Reuse identical completed stage after interrupted activation.
            self.assertEqual(ota.stage("owner/repo",public,old,releases,failed,fake),new)
            self.assertIsNone(ota.stage("owner/repo",public,new,releases,failed,fake))
            ota.mark_pending(old,new,pending)
            ota.activate(new,current)
            self.assertEqual(current.resolve(),new)
            ota.recover_pending(current,releases,pending,failed)
            self.assertEqual(current.resolve(),old)
            self.assertEqual(json.loads(failed.read_text())["version"],__version__)
            self.assertIsNone(ota.stage("owner/repo",public,old,releases,failed,fake))

    def test_update_selection_and_probation(self):
        with patch.object(update_assets,"PENDING",Path("/nonexistent/pi84-probation")):
            header,raw=update_assets.get_update(struct.pack("<BI",0,256),ROOT/"pi")
            self.assertEqual(struct.unpack("<BIHI",header),(1,RELEASE_VERSION,len(raw),zlib.crc32(raw)&0xffffffff))
            self.assertEqual(raw,ti_payload((ROOT/"release/P84B.8xp").read_bytes(),1))
            self.assertIsNone(update_assets.get_update(struct.pack("<BI",0,RELEASE_VERSION),ROOT/"pi"))
        with tempfile.TemporaryDirectory() as f:
            pending=Path(f)/"pending";pending.touch()
            with patch.object(update_assets,"PENDING",pending):
                self.assertEqual(update_assets.get_update(struct.pack("<BI",1,256),ROOT/"pi"),"WAIT")

    def test_native_slot_crc_metadata_and_archive_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            libfile=Path(folder)/"slots.so"
            subprocess.run(["cc","-shared","-fPIC","-Wall","-Werror",
                            "-I",str(ROOT/"tests/mocks"),"-o",str(libfile),
                            str(ROOT/"calculator/src/slots.c"),str(ROOT/"tests/mocks/fileioc.c")],check=True)
            lib=ctypes.CDLL(str(libfile))
            class Record(ctypes.Structure):
                _fields_=[("version",ctypes.c_uint32),("size",ctypes.c_uint16),("crc",ctypes.c_uint32)]
            lib.ti_OpenVar.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.c_uint8]
            lib.ti_OpenVar.restype=ctypes.c_uint8
            lib.ti_Write.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_size_t,ctypes.c_uint8]
            lib.ti_Write.restype=ctypes.c_size_t
            for fn in ("slot_check","slot_commit","slot_read"):
                getattr(lib,fn).argtypes=[ctypes.c_uint8,ctypes.POINTER(Record)]
                getattr(lib,fn).restype=ctypes.c_bool
            lib.slot_invalidate.argtypes=[ctypes.c_uint8];lib.slot_invalidate.restype=ctypes.c_bool
            lib.mock_fail_archive.argtypes=[ctypes.c_bool]
            records=[]
            for slot,name in enumerate(("P84A","P84B")):
                raw=ti_payload((ROOT/"release"/(name+".8xp")).read_bytes(),slot)
                h=lib.ti_OpenVar(name.encode(),b"w+",6)
                self.assertTrue(h)
                self.assertEqual(lib.ti_Write(raw,1,len(raw),h),len(raw))
                lib.ti_Close(h)
                r=Record(512+slot,len(raw),zlib.crc32(raw)&0xffffffff)
                records.append(r)
                self.assertTrue(lib.slot_check(slot,ctypes.byref(r)))
            self.assertTrue(lib.slot_commit(0,ctypes.byref(records[0])))
            lib.mock_fail_archive(True)
            self.assertFalse(lib.slot_commit(1,ctypes.byref(records[1])))
            r=Record()
            self.assertTrue(lib.slot_read(0,ctypes.byref(r)))
            self.assertFalse(lib.slot_read(1,ctypes.byref(r)))
            lib.mock_fail_archive(False)
            self.assertTrue(lib.slot_commit(1,ctypes.byref(records[1])))
            self.assertTrue(lib.slot_read(1,ctypes.byref(r)))
            self.assertEqual(r.version,513)
            self.assertTrue(lib.slot_invalidate(1))
            self.assertFalse(lib.slot_read(1,ctypes.byref(r)))
            self.assertTrue(lib.slot_read(0,ctypes.byref(r)))

    def test_pty_update_transfer(self):
        class Net:
            def status(self):return "READY\nGroq ready"
        with tempfile.TemporaryDirectory() as folder:
            cfg=Config(Path(folder)/"config")
            session=Session(cfg,Net())
            master,slave=pty.openpty()
            port=serial.Serial(os.ttyname(slave),115200,timeout=.03,write_timeout=2)
            stop=threading.Event();thread=threading.Thread(target=session.run,args=(port,stop),daemon=True)
            decoder=p.Decoder();frames=[]
            def receive_until(kind):
                end=time.monotonic()+5
                while time.monotonic()<end:
                    ready,_,_=select.select([master],[],[],.1)
                    if ready:frames.extend(decoder.feed(os.read(master,4096)))
                    if any(f.kind==kind for f in frames):return
                self.fail(f"Missing frame {kind}")
            try:
                thread.start()
                os.write(master,p.encode(p.HELLO,0,b"PI84/1"))
                receive_until(p.STATUS)
                os.write(master,p.encode(p.UPDATE_CHECK,5,struct.pack("<BI",1,256)))
                receive_until(p.UPDATE_END)
                header=next(f.payload for f in frames if f.kind==p.UPDATE_BEGIN)
                slot,version,size,crc=struct.unpack("<BIHI",header)
                self.assertEqual((slot,version),(0,RELEASE_VERSION))
                raw=bytearray()
                for f in frames:
                    if f.kind==p.UPDATE_DATA:
                        self.assertEqual(int.from_bytes(f.payload[:2],"little"),len(raw))
                        raw.extend(f.payload[2:])
                self.assertEqual(len(raw),size)
                self.assertEqual(zlib.crc32(raw)&0xffffffff,crc)
                self.assertEqual(raw,ti_payload((ROOT/"release/P84A.8xp").read_bytes(),0))
                self.assertFalse(any(f.kind==p.ERROR for f in frames))
            finally:
                stop.set();thread.join(3);port.close();os.close(master);os.close(slave)

if __name__=="__main__":unittest.main()
