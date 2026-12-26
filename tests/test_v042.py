"""Standalone receiver storage, handoff, probe and end-to-end OTA regression."""
import base64
import ctypes as c
import json
import struct
import tempfile
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch
import zlib
from test_ota_v031 import PTY, Record
from pi84 import __version__, protocol as p, calc_ota, update_assets
from pi84.release_format import version_number, ti_payload
from pi84.native_assets import UPDATER
from pi84.native_usb import entries

ROOT=Path(__file__).resolve().parents[1]
VERSION=version_number(__version__)
PREVIOUS=version_number(json.loads((ROOT/"calculator/release_notes.json").read_text())["previous"])
class Receiver(c.Structure):
    _fields_=[("source",c.c_uint8),("handle",c.c_uint8),("version",c.c_uint32),
              ("crc",c.c_uint32),("received",c.c_uint16),("offer",Record),
              ("created",c.c_bool),("verified",c.c_bool)]

class UpdaterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        lib=Path(cls.temp.name)/"updater.so"
        subprocess.run(["cc","-shared","-fPIC","-Wall","-Werror","-I",str(ROOT/"tests/mocks"),"-o",str(lib),
            *[str(ROOT/f) for f in ("calculator/src/slots.c","calculator/src/handoff.c",
            "calculator/updater/src/receiver.c","tests/mocks/fileioc.c")]],check=True)
        cls.lib=c.CDLL(str(lib))
        signatures={
            "rx_init":([c.POINTER(Receiver),c.c_uint8,c.c_uint32],None),
            "rx_begin":([c.POINTER(Receiver),c.c_char_p,c.c_uint16],c.c_int),
            "rx_begin_single":([c.POINTER(Receiver),c.c_char_p,c.c_uint16,c.c_uint32],c.c_int),
            "rx_chunk":([c.POINTER(Receiver),c.c_char_p,c.c_uint16],c.c_int),
            "rx_verify":([c.POINTER(Receiver)],c.c_int),
            "rx_commit":([c.POINTER(Receiver)],c.c_uint8),
            "rx_abort":([c.POINTER(Receiver)],None),
            "slot_prepare":([c.c_uint8,c.c_uint16],c.c_uint8),
            "slot_commit":([c.c_uint8,c.POINTER(Record)],c.c_bool),
            "slot_check":([c.c_uint8,c.POINTER(Record)],c.c_bool),
            "slot_read":([c.c_uint8,c.POINTER(Record)],c.c_bool),
            "ti_OpenVar":([c.c_char_p,c.c_char_p,c.c_uint8],c.c_uint8),
            "ti_Write":([c.c_char_p,c.c_size_t,c.c_size_t,c.c_uint8],c.c_size_t),
            "mock_free_ram":([c.c_size_t],None),
            "updater_request":([c.c_uint8,c.c_uint32,c.c_bool],c.c_bool),
            "updater_take":([c.POINTER(c.c_uint8),c.POINTER(c.c_uint32),c.POINTER(c.c_bool)],c.c_bool),
            "updater_skip_auto":([],c.c_bool),
        }
        for name,(args,result) in signatures.items():
            f=getattr(cls.lib,name);f.argtypes=args;f.restype=result
        # Legacy receiver remains bounded at 48k; test its state machine
        # with a valid native token and deterministic old-size payload.
        cls.raw=b"\xef\x7b"+bytes(range(256))*180
        cls.single_raw=ti_payload((ROOT/"release/P84A.8xp").read_bytes(),0)
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def setUp(self):
        self.lib.mock_reset()
        self.r=Receiver();self.lib.rx_init(c.byref(self.r),0,0x401)
        self.source=self.put(0,0x401,b"\xef\x7bsource")
    def put(self,slot,version,raw):
        h=self.lib.slot_prepare(slot,len(raw));self.assertTrue(h)
        self.assertEqual(self.lib.ti_Write(raw,1,len(raw),h),len(raw))
        self.lib.ti_Close(h)
        rec=Record(version,len(raw),zlib.crc32(raw))
        self.assertTrue(self.lib.slot_commit(slot,c.byref(rec)));return rec
    def header(self,slot=1,version=VERSION,raw=None):
        raw=self.raw if raw is None else raw
        return struct.pack("<BIHI",slot,version,len(raw),zlib.crc32(raw))
    def begin(self,header=None):
        h=self.header() if header is None else header
        return self.lib.rx_begin(c.byref(self.r),h,len(h))
    def chunk(self,data):
        return self.lib.rx_chunk(c.byref(self.r),data,len(data))
    def assert_source(self):
        self.assertTrue(self.lib.slot_check(0,c.byref(self.source)))
    def test_low_ram_preserves_both_slots(self):
        backup=self.put(1,0x400,b"\xef\x7bbackup")
        self.lib.mock_free_ram(len(self.raw)+511)
        self.assertEqual(self.begin(),3)
        self.lib.rx_abort(c.byref(self.r))
        self.assert_source()
        self.assertTrue(self.lib.slot_check(1,c.byref(backup)))
        self.assertTrue(self.lib.slot_read(1,c.byref(Record())))
    def test_bad_header_and_already_stored(self):
        self.assertEqual(self.begin(self.header(slot=0)),1)
        self.assertEqual(self.begin(self.header(version=0x401)),1)
        self.assertEqual(self.begin(self.header(raw=b"\xef\x7b"+b"x"*48000)),1)
        newer=self.put(1,VERSION,self.raw)
        self.assertEqual(self.begin(),2)
        self.lib.rx_abort(c.byref(self.r))
        self.assertTrue(self.lib.slot_check(1,c.byref(newer)));self.assert_source()
    def test_corrupt_and_cancel(self):
        self.assertEqual(self.begin(),0)
        self.assertEqual(self.chunk(b"\x01\x00\xef\x7b"),5)
        self.assertEqual(self.lib.rx_verify(c.byref(self.r)),6)
        self.lib.rx_abort(c.byref(self.r))
        self.assertFalse(self.lib.ti_OpenVar(b"P84B",b"r",6))
        self.assertFalse(self.lib.slot_read(1,c.byref(Record())))
        self.assert_source()
    def test_full_real_payload_over_pty(self):
        self.lib.rx_init(c.byref(self.r),2,PREVIOUS)
        previous=self.put(1,PREVIOUS,b"\xef\x7bsource")
        with tempfile.TemporaryDirectory() as d, PTY(d) as link:
            link.send(p.UPDATE_CHECK,9,struct.pack("<BIB",1,PREVIOUS,17))
            header=link.receive(p.UPDATE_BEGIN,9).payload
            self.assertEqual(self.lib.rx_begin_single(c.byref(self.r),header,len(header),0),0)
            self.assertEqual(self.lib.rx_commit(c.byref(self.r)),3)
            link.ack(calc_ota.ACK_BEGIN)
            while self.r.received<len(self.single_raw):
                data=link.receive(p.UPDATE_DATA,9).payload
                self.assertEqual(self.chunk(data),0)
                link.ack(calc_ota.ACK_CHUNK,self.r.received)
            link.receive(p.UPDATE_END,9)
            self.assertEqual(self.lib.rx_verify(c.byref(self.r)),0)
            link.ack(calc_ota.ACK_VERIFIED,self.r.received)
            link.receive(p.UPDATE_READY,9)
            self.assertEqual(self.lib.rx_commit(c.byref(self.r)),2)
            self.lib.rx_abort(c.byref(self.r))
            self.assertTrue(self.lib.slot_read(0,c.byref(Record())))
            self.assertTrue(self.lib.slot_check(0,c.byref(self.r.offer)))
            # Legacy B is not erased during transfer; new app cleans it after launch.
            self.assertTrue(self.lib.slot_check(1,c.byref(previous)))
    def test_handoff_consumed_once(self):
        self.assertFalse(self.lib.updater_request(0,0x401,True))
        h=self.lib.ti_OpenVar(b"P84UPD",b"w",6);self.lib.ti_Write(b"\xef\x7bupdater",1,9,h);self.lib.ti_Close(h)
        self.assertTrue(self.lib.updater_request(0,0x401,True))
        a,b,m=c.c_uint8(),c.c_uint32(),c.c_bool()
        self.assertTrue(self.lib.updater_take(c.byref(a),c.byref(b),c.byref(m)))
        self.assertEqual((a.value,b.value,m.value),(0,0x401,True))
        self.assertFalse(self.lib.updater_take(c.byref(a),c.byref(b),c.byref(m)))
        self.lib.updater_set_skip()
        self.assertTrue(self.lib.updater_skip_auto());self.assertFalse(self.lib.updater_skip_auto())
    def test_probe_without_transfer_and_pending(self):
        with tempfile.TemporaryDirectory() as d, PTY(d) as link:
            self.assertTrue(link.receive(p.FEATURES,0).payload[0]&16)
            link.send(p.UPDATE_CHECK,9,struct.pack("<BIB",0,0x401,29))
            self.assertEqual(link.receive(p.UPDATE_NONE,9).payload,b"OFFER"+struct.pack("<I",VERSION))
            with self.assertRaises(AssertionError):link.receive(p.UPDATE_BEGIN,9,.15)
            link.send(p.UPDATE_CHECK,10,struct.pack("<BIB",0,VERSION,29))
            self.assertEqual(link.receive(p.UPDATE_NONE,10).payload,b"")
            with patch.object(update_assets,"PENDING",Path(d)/"pending"):
                update_assets.PENDING.touch()
                link.send(p.UPDATE_CHECK,11,struct.pack("<BIB",0,0x401,29))
                self.assertEqual(link.receive(p.UPDATE_NONE,11).payload,b"WAIT")
    def test_updater_bundle(self):
        data=base64.b64decode(UPDATER)
        self.assertEqual(data,(ROOT/"release/P84UPD.8xp").read_bytes())
        row=list(entries(data));self.assertEqual(len(row),1)
        self.assertEqual(row[0][:2],("P84UPD",6))
        self.assertLess(len(data),20000)
