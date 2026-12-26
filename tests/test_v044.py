"""Consent-only discovery, archived suppression, and rollback compatibility."""
import ctypes as c
import subprocess
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from test_ota_v031 import PTY
from pi84 import __version__, protocol as p, calc_ota, remote_update
from pi84.release_format import version_number

ROOT=Path(__file__).resolve().parents[1]
VERSION=version_number(__version__)
class PromptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        lib=Path(cls.temp.name)/"prompt.so"
        subprocess.run(["cc","-shared","-fPIC","-Wall","-Werror","-I",str(ROOT/"tests/mocks"),
            "-o",str(lib),str(ROOT/"calculator/src/update_prompt.c"),str(ROOT/"tests/mocks/fileioc.c")],check=True)
        cls.lib=c.CDLL(str(lib))
        for name,args,result in (
            ("update_offer_version",[c.c_char_p,c.c_uint16],c.c_uint32),
            ("update_offer_wanted",[c.c_uint32,c.c_uint32,c.c_uint32],c.c_bool),
            ("update_deferred_load",[],c.c_uint32),
            ("update_deferred_save",[c.c_uint32],c.c_bool),
            ("ti_Open",[c.c_char_p,c.c_char_p],c.c_uint8),
            ("ti_Write",[c.c_char_p,c.c_size_t,c.c_size_t,c.c_uint8],c.c_size_t),
            ("ti_IsArchived",[c.c_uint8],c.c_int),
        ):
            f=getattr(cls.lib,name);f.argtypes=args;f.restype=result
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def setUp(self):self.lib.mock_reset()
    def test_metadata_only_and_invalid_version(self):
        for raw,want in ((b"OFFER"+struct.pack("<I",VERSION),VERSION),(b"UPDATER",0),
                         (b"OFFER"+struct.pack("<I",0x1000000),0),(b"OFFER"+b"\0"*4,0),
                         (b"OFFER"+struct.pack("<I",VERSION)+b"x",0)):
            self.assertEqual(self.lib.update_offer_version(raw,len(raw)),want)
        self.assertTrue(self.lib.update_offer_wanted(0x403,0x404,0))
        self.assertFalse(self.lib.update_offer_wanted(0x404,0x404,0))
        self.assertFalse(self.lib.update_offer_wanted(0x404,0x403,0))
    def test_defer_persists_for_both_slots_and_next_version_prompts(self):
        self.assertTrue(self.lib.update_deferred_save(0x404))
        h=self.lib.ti_Open(b"P84DEFR",b"r");self.assertTrue(self.lib.ti_IsArchived(h));self.lib.ti_Close(h)
        # A new launch (or other slot) loads the same independent AppVar.
        self.assertEqual(self.lib.update_deferred_load(),0x404)
        for running in (0x402,0x403):
            self.assertFalse(self.lib.update_offer_wanted(running,0x404,self.lib.update_deferred_load()))
            self.assertTrue(self.lib.update_offer_wanted(running,0x405,self.lib.update_deferred_load()))
        self.assertTrue(self.lib.update_deferred_save(0x403))
        self.assertEqual(self.lib.update_deferred_load(),0x404)
    def test_invalid_record_and_archive_failure_safe(self):
        self.assertEqual(self.lib.update_deferred_load(),0)
        self.assertFalse(self.lib.update_deferred_save(0))
        h=self.lib.ti_Open(b"P84DEFR",b"w")
        self.lib.ti_Write(b"P84S\x04\x04\x00\x00",1,8,h);self.lib.ti_Close(h)
        self.assertEqual(self.lib.update_deferred_load(),0)
        self.lib.mock_fail_archive(True)
        self.assertFalse(self.lib.update_deferred_save(0x404))
        self.lib.mock_fail_archive(False)
        self.assertTrue(self.lib.update_deferred_save(0x404))

class ConsentWireTests(unittest.TestCase):
    def test_old_slot_no_auto_launch_manual_retry_preserved(self):
        with tempfile.TemporaryDirectory() as d, PTY(d) as link, patch.object(remote_update,"check",return_value=("current",None)):
            self.assertTrue(link.receive(p.FEATURES,0).payload[0]&32)
            for request,version,flags in ((9,0x402,5),(10,0x403,5),(11,0x403,7)):
                link.send(p.UPDATE_CHECK,request,struct.pack("<BIB",0,version,flags))
                self.assertEqual(link.receive(p.UPDATE_NONE,request).payload,b"")
                with self.assertRaises(AssertionError):link.receive(p.UPDATE_BEGIN,request,.15)
            link.send(p.UPDATE_CHECK,12,struct.pack("<BIB",0,0x403,3))
            self.assertIn(b"Install new P84UPD",link.receive(p.UPDATE_NONE,12).payload)
            link.send(p.UPDATE_CHECK,13,struct.pack("<BIB",0,0x403,19))
            header=link.receive(p.UPDATE_BEGIN,13).payload
            self.assertEqual(struct.unpack("<BIHI",header)[:2],(0,VERSION))
            link.send(p.UPDATE_ACK,13,b"\x03test cancel")
    def test_legacy_running_report_suppresses_automatic_transfer(self):
        with tempfile.TemporaryDirectory() as d, PTY(d) as link, patch.object(remote_update,"check",return_value=("current",None)):
            link.send(p.UPDATE_REPORT,0,calc_ota.REPORT.pack(0,0x401,0,0,0))
            link.receive(p.UPDATE_REPORT_OK,0)
            link.send(p.UPDATE_CHECK,9,struct.pack("<BIB",0,0x401,1))
            self.assertEqual(link.receive(p.UPDATE_NONE,9).payload,b"")
            with self.assertRaises(AssertionError):link.receive(p.UPDATE_BEGIN,9,.15)
            link.send(p.UPDATE_CHECK,10,struct.pack("<BIB",0,0x401,3))
            self.assertIn(b"Install new P84UPD",link.receive(p.UPDATE_NONE,10).payload)
            link.send(p.UPDATE_CHECK,11,struct.pack("<BIB",0,0x401,19))
            self.assertEqual(struct.unpack("<BIHI",link.receive(p.UPDATE_BEGIN,11).payload)[:2],(0,VERSION))
            link.send(p.UPDATE_ACK,11,b"\x03test cancel")
