"""Receiver-paced OTA wire, storage, reconnect, and manual GitHub bridge tests."""
import ctypes
import json
import os
from pathlib import Path
import pty
import queue
import select
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import zlib

import serial
from pi84 import __version__, protocol as p, calc_ota, remote_update, update_assets
from pi84.config import Config
from pi84.release_format import version_number, ti_payload
from pi84.service import Session

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"pi/bootstrap"))
import manual_ota
import ota

VERSION=version_number(__version__)

class Net:
    def status(self):return "READY\nGroq ready"

class PTY:
    def __init__(self,folder):
        self.master,self.slave=pty.openpty()
        self.port=serial.Serial(os.ttyname(self.slave),115200,timeout=.02,write_timeout=2)
        self.session=Session(Config(Path(folder)/"config.json"),Net())
        self.stop=threading.Event()
        self.worker=threading.Thread(target=self.session.run,args=(self.port,self.stop),daemon=True)
        self.decoder=p.Decoder()
        self.frames=[]
        self.worker.start()
        self.send(p.HELLO,0,b"PI84/1")
        self.receive(p.UPDATE_CAPS,0)
    def send(self,kind,rid,raw=b""):
        os.write(self.master,p.encode(kind,rid,raw))
    def ack(self,phase,offset=0,rid=9):
        self.send(p.UPDATE_ACK,rid,struct.pack("<BH",phase,offset))
    def receive(self,kind,rid,timeout=5):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            for i,f in enumerate(self.frames):
                if (f.kind,f.request)==(kind,rid):
                    return self.frames.pop(i)
            ready,_,_=select.select([self.master],[],[],min(.05,max(0,deadline-time.monotonic())))
            if ready:
                self.frames.extend(self.decoder.feed(os.read(self.master,8192)))
        raise AssertionError(f"Missing {kind}/{rid}; pending {[(f.kind,f.request) for f in self.frames]}")
    def close(self):
        self.stop.set()
        self.worker.join(3)
        self.port.close()
        os.close(self.master);os.close(self.slave)
    def __enter__(self):return self
    def __exit__(self,*_):self.close()

class Record(ctypes.Structure):
    _fields_=[("version",ctypes.c_uint32),("size",ctypes.c_uint16),("crc",ctypes.c_uint32)]

class CalcOTATests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        libfile=Path(cls.temp.name)/"slots.so"
        subprocess.run(["cc","-shared","-fPIC","-Wall","-Werror","-I",str(ROOT/"tests/mocks"),
                       "-o",str(libfile),str(ROOT/"calculator/src/slots.c"),str(ROOT/"tests/mocks/fileioc.c")],check=True)
        cls.lib=ctypes.CDLL(str(libfile))
        cls.lib.slot_prepare.argtypes=[ctypes.c_uint8,ctypes.c_uint16];cls.lib.slot_prepare.restype=ctypes.c_uint8
        for name in ("slot_check","slot_commit","slot_read","slot_commit_detail"):
            fn=getattr(cls.lib,name);fn.argtypes=[ctypes.c_uint8,ctypes.POINTER(Record)]
            fn.restype=ctypes.c_uint8 if name=="slot_commit_detail" else ctypes.c_bool
        cls.lib.ti_Write.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_size_t,ctypes.c_uint8];cls.lib.ti_Write.restype=ctypes.c_size_t
        cls.lib.slot_receipt_write.argtypes=[ctypes.c_uint8,ctypes.c_uint8,ctypes.c_uint32];cls.lib.slot_receipt_write.restype=ctypes.c_bool
        cls.lib.slot_receipt_read.argtypes=[ctypes.POINTER(ctypes.c_uint8),ctypes.POINTER(ctypes.c_uint8),ctypes.POINTER(ctypes.c_uint32)];cls.lib.slot_receipt_read.restype=ctypes.c_bool
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def setUp(self):self.lib.mock_reset()
    def status(self,d):
        return json.loads((Path(d)/"calculator-ota.json").read_text())
    def request(self,link,running=0x301,flags=1):
        link.send(p.UPDATE_CHECK,9,struct.pack("<BIB",0,running,flags|16))
        payload=link.receive(p.UPDATE_BEGIN,9).payload
        slot,v,size,crc=struct.unpack("<BIHI",payload)
        self.assertEqual((slot,v),(0,VERSION))
        return Record(v,size,crc)
    def transfer(self,link,record):
        # Use actual C slot storage helper with mock fileioc, and real compiled
        # calculator binary over Linux PTY. Python simulates on-device ACKs.
        h=self.lib.slot_prepare(0,record.size)
        self.assertTrue(h)
        link.ack(calc_ota.ACK_BEGIN)
        offset=0
        while offset<record.size:
            f=link.receive(p.UPDATE_DATA,9)
            start=struct.unpack_from("<H",f.payload)[0]
            data=f.payload[2:]
            self.assertEqual(start,offset)
            self.assertLessEqual(len(data),calc_ota.CHUNK_SIZE)
            self.assertEqual(self.lib.ti_Write(data,1,len(data),h),len(data))
            offset+=len(data)
            link.ack(calc_ota.ACK_CHUNK,offset)
        link.receive(p.UPDATE_PROGRESS,9)
        link.receive(p.UPDATE_END,9)
        link.receive(p.STATUS,0)
        self.lib.ti_Close(h)
        self.assertTrue(self.lib.slot_check(0,ctypes.byref(record)))
        link.ack(calc_ota.ACK_VERIFIED,offset)
        link.receive(p.UPDATE_READY,9)
    def test_full_transfer_commit_and_reconnect_confirmation(self):
        with tempfile.TemporaryDirectory() as d:
            with PTY(d) as link:
                record=self.request(link,running=version_number(json.loads((ROOT/"calculator/release_notes.json").read_text())["previous"]))
                # Sender MUST not transmit data before destination allocation ack.
                with self.assertRaises(AssertionError):link.receive(p.UPDATE_DATA,9,.15)
                self.transfer(link,record)
                self.assertEqual(self.status(d)["attempt"]["state"],"awaiting_install")
                self.assertTrue(self.lib.slot_receipt_write(1,0,VERSION))
                self.assertEqual(self.lib.slot_commit_detail(0,ctypes.byref(record)),2)
                self.assertTrue(self.lib.slot_receipt_write(2,0,VERSION))
            state,slot,version=ctypes.c_uint8(),ctypes.c_uint8(),ctypes.c_uint32()
            self.assertTrue(self.lib.slot_receipt_read(ctypes.byref(state),ctypes.byref(slot),ctypes.byref(version)))
            with PTY(d) as link:
                link.send(p.UPDATE_REPORT,0,calc_ota.REPORT.pack(0,VERSION,state.value,slot.value,version.value))
                link.receive(p.UPDATE_REPORT_OK,0)
                self.assertEqual(self.status(d)["attempt"]["state"],"running_confirmed")
                self.assertEqual(self.status(d)["running"]["version"],__version__)
    def test_archive_failure_receipt_not_claimed_success(self):
        with tempfile.TemporaryDirectory() as d:
            with PTY(d) as link:
                rec=self.request(link);self.transfer(link,rec)
                self.lib.mock_fail_archive(True)
                result=self.lib.slot_commit_detail(0,ctypes.byref(rec))
                self.assertEqual(result,4)
                self.assertTrue(self.lib.slot_receipt_write(result,0,VERSION))
                absent=Record()
                self.assertFalse(self.lib.slot_read(0,ctypes.byref(absent)))
            with PTY(d) as link:
                link.send(p.UPDATE_REPORT,0,calc_ota.REPORT.pack(1,0x301,4,0,VERSION))
                link.receive(p.UPDATE_REPORT_OK,0)
                self.assertEqual(self.status(d)["attempt"]["state"],"program_archive_failed")
    def test_preallocation_failure_and_marker_failure_preserve_active_slot(self):
        raw=ti_payload((ROOT/"release/P84A.8xp").read_bytes(),0)
        old=Record(0x301,len(raw),zlib.crc32(raw)&0xffffffff)
        h=self.lib.slot_prepare(0,len(raw));self.assertTrue(h)
        self.assertEqual(self.lib.ti_Write(raw,1,len(raw),h),len(raw));self.lib.ti_Close(h)
        self.assertTrue(self.lib.slot_commit(0,ctypes.byref(old)))
        new_raw=ti_payload((ROOT/"release/P84B.8xp").read_bytes(),1)
        new=Record(VERSION,len(new_raw),zlib.crc32(new_raw)&0xffffffff)
        self.lib.mock_fail_resize(True)
        self.assertFalse(self.lib.slot_prepare(1,len(new_raw)))
        self.assertTrue(self.lib.slot_check(0,ctypes.byref(old)))
        self.lib.mock_fail_resize(False)
        h=self.lib.slot_prepare(1,len(new_raw));self.assertTrue(h)
        self.assertEqual(self.lib.ti_Write(new_raw,1,len(new_raw),h),len(new_raw));self.lib.ti_Close(h)
        self.lib.mock_fail_archive_type(21)
        self.assertEqual(self.lib.slot_commit_detail(1,ctypes.byref(new)),5)
        self.assertFalse(self.lib.slot_read(1,ctypes.byref(Record())))
        self.assertTrue(self.lib.slot_read(0,ctypes.byref(Record())))
        self.assertTrue(self.lib.slot_check(0,ctypes.byref(old)))

    def test_nack_before_data_stops_transfer(self):
        with tempfile.TemporaryDirectory() as d,PTY(d) as link:
            self.request(link)
            link.send(p.UPDATE_ACK,9,b"\x03Not enough free RAM")
            self.assertIn(b"Not enough free RAM",link.receive(p.ERROR,9).payload)
            self.assertEqual(self.status(d)["attempt"]["state"],"transfer_failed")
            self.assertFalse(any(f.kind==p.UPDATE_DATA for f in link.frames))
    def test_wrong_offset_stops_before_commit(self):
        with tempfile.TemporaryDirectory() as d,PTY(d) as link:
            self.request(link);link.ack(calc_ota.ACK_BEGIN)
            link.receive(p.UPDATE_DATA,9)
            link.ack(calc_ota.ACK_CHUNK,17)
            self.assertIn(b"Unexpected",link.receive(p.ERROR,9).payload)
            self.assertEqual(self.status(d)["attempt"]["state"],"transfer_failed")
    def test_missing_ack_times_out_and_does_not_send_data(self):
        with patch.object(calc_ota,"ACK_BEGIN_TIMEOUT",.15), tempfile.TemporaryDirectory() as d,PTY(d) as link:
            self.request(link)
            self.assertIn(b"timed out",link.receive(p.ERROR,9).payload)
            self.assertEqual(self.status(d)["attempt"]["state"],"transfer_failed")
    def test_disconnect_mid_transfer_no_success(self):
        with tempfile.TemporaryDirectory() as d:
            with PTY(d) as link:
                self.request(link);link.ack(calc_ota.ACK_BEGIN);link.receive(p.UPDATE_DATA,9)
            self.assertEqual(self.status(d)["attempt"]["state"],"transfer_failed")
    def test_legacy_running_version_confirms_later_reconnect(self):
        with tempfile.TemporaryDirectory() as d:
            j=calc_ota.Journal(Path(d)/"calculator-ota.json")
            j.start(0x300,1,VERSION,150,False);j.phase("sent_unconfirmed")
            j.running(0,0x300)
            self.assertEqual(self.status(d)["attempt"]["state"],"not_confirmed")
            j=calc_ota.Journal(Path(d)/"calculator-ota.json")
            j.running(1,VERSION)
            self.assertEqual(self.status(d)["attempt"]["state"],"running_confirmed")
    def test_manual_check_current_and_restart_ack_gate(self):
        with tempfile.TemporaryDirectory() as d,PTY(d) as link,patch("pi84.remote_update.check",return_value=("ready",(Path(d),"token"))),patch("pi84.remote_update.apply") as apply:
            link.send(p.UPDATE_CHECK,9,struct.pack("<BIB",0,VERSION,19))
            self.assertEqual(link.receive(p.UPDATE_NONE,9).payload,b"RESTART")
            apply.assert_not_called()
            link.ack(calc_ota.ACK_RESTART)
            deadline=time.monotonic()+2
            while not apply.called and time.monotonic()<deadline:time.sleep(.02)
            apply.assert_called_once_with((Path(d),"token"))
    def test_manual_older_calculator_prefers_newer_signed_pi(self):
        with tempfile.TemporaryDirectory() as d,PTY(d) as link,patch("pi84.remote_update.check",return_value=("ready",(Path(d),"token"))) as check,patch("pi84.remote_update.apply") as apply:
            link.send(p.UPDATE_CHECK,9,struct.pack("<BIB",0,0x303,19))
            self.assertEqual(link.receive(p.UPDATE_NONE,9).payload,b"RESTART")
            self.assertFalse(any(f.kind==p.UPDATE_BEGIN for f in link.frames))
            link.ack(calc_ota.ACK_RESTART)
            deadline=time.monotonic()+2
            while not apply.called and time.monotonic()<deadline:time.sleep(.02)
            check.assert_called_once();apply.assert_called_once_with((Path(d),"token"))
    def test_manual_older_calculator_falls_back_to_local_if_offline(self):
        with tempfile.TemporaryDirectory() as d,PTY(d) as link,patch("pi84.remote_update.check",return_value=("offline",None)) as check:
            self.request(link,running=0x303,flags=3)
            check.assert_called_once()
            link.send(p.CANCEL,9)
    def test_auto_no_remote_and_manual_not_configured(self):
        with tempfile.TemporaryDirectory() as d,PTY(d) as link,patch("pi84.remote_update.check",return_value=("disabled",None)) as check:
            link.send(p.UPDATE_CHECK,9,struct.pack("<BIB",0,VERSION,17))
            self.assertEqual(link.receive(p.UPDATE_NONE,9).payload,b"")
            check.assert_not_called()
            # Allow terminal worker cleanup before next independent request.
            until=time.monotonic()+1
            while link.session.active and time.monotonic()<until:time.sleep(.01)
            link.send(p.UPDATE_CHECK,10,struct.pack("<BIB",0,VERSION,19))
            self.assertIn(b"not configured",link.receive(p.UPDATE_NONE,10).payload)
            check.assert_called_once()

class BridgeTests(unittest.TestCase):
    def test_staged_activation_requires_matching_apply_and_no_probation(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);old=root/"old";old.mkdir();(old/"VERSION").write_text("0.3.0")
            new=root/"new";new.mkdir();(new/"VERSION").write_text("0.3.1")
            cfg=root/"ota.json";cfg.write_text('{"repo":"owner/project"}')
            key=root/"public.pem";key.touch()
            bridge=manual_ota.ManualOTA(old,root/"bridge")
            token="1"*32
            with patch.object(ota,"CONFIG",cfg),patch.object(ota,"PUBLIC",key),patch.object(ota,"load_trust",return_value=("owner/project",b"mock-only")),patch.object(ota,"wifi_available",return_value=True),patch.object(ota,"stage",return_value=new) as stage:
                ota.atomic_json(bridge.request,{"id":token,"action":"check"})
                self.assertIsNone(bridge.poll(probation=True));stage.assert_not_called()
                self.assertEqual(ota.read_json(bridge.response)["state"],"busy")
                token="2"*32
                ota.atomic_json(bridge.request,{"id":token,"action":"check"})
                self.assertIsNone(bridge.poll())
                self.assertEqual(ota.read_json(bridge.response)["state"],"ready")
                self.assertIsNone(bridge.poll())
                ota.atomic_json(bridge.request,{"id":"3"*32,"action":"apply"})
                self.assertIsNone(bridge.poll())
                ota.atomic_json(bridge.request,{"id":token,"action":"apply"})
                self.assertEqual(bridge.poll(),new)
                self.assertIsNone(bridge.poll())
    def test_boot_manual_activation_then_failed_probation_recovers(self):
        import boot
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            old=root/"0.3.0";old.mkdir();(old/"VERSION").write_text("0.3.0")
            new=root/"0.3.1";new.mkdir();(new/"VERSION").write_text("0.3.1")
            current=root/"current";current.symlink_to(old)
            pending=root/"pending.json";failed=root/"failed.json"
            runs=[]
            def fake_run(runtime,probation):
                runs.append((Path(runtime),probation))
                if len(runs)==1:return 0,False,new
                if len(runs)==2:return 1,False,None
                return 0,False,None
            original_recover=ota.recover_pending
            def recover():original_recover(current,root,pending,failed)
            original_mark=ota.mark_pending
            original_activate=ota.activate
            # recover_pending internally invokes ota.activate with two arguments.
            with patch.object(boot,"stopping",False),patch.object(boot,"require_persistent"),patch.object(boot,"run_backend",side_effect=fake_run),patch.object(boot.signal,"signal"),patch.object(ota,"CURRENT",current),patch.object(ota,"check_configured_update",return_value=None),patch.object(ota,"recover_pending",side_effect=recover),patch.object(ota,"mark_pending",side_effect=lambda a,b:original_mark(a,b,pending)),patch.object(ota,"activate",side_effect=lambda path,link=current:original_activate(path,link)):
                self.assertEqual(boot.main(),0)
                self.assertEqual(runs,[(old,False),(new,True),(old,False)])
                self.assertEqual(current.resolve(),old)
                self.assertEqual(json.loads(failed.read_text())["version"],"0.3.1")

    def test_runtime_bridge_matches_response_id(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d);stop=threading.Event();results=[]
            worker=threading.Thread(target=lambda:results.append(remote_update.check(stop,lambda:None,path)),daemon=True)
            worker.start()
            deadline=time.monotonic()+2
            while not (path/"request.json").exists() and time.monotonic()<deadline:time.sleep(.01)
            token=calc_ota.read_json(path/"request.json")["id"]
            calc_ota.atomic_json(path/"response.json",{"id":"f"*32,"state":"ready"})
            time.sleep(.25)
            self.assertEqual(results,[])
            calc_ota.atomic_json(path/"response.json",{"id":token,"state":"ready"})
            worker.join(2)
            self.assertEqual(results,[("ready",(path,token))])
            remote_update.apply(results[0][1])
            self.assertEqual(calc_ota.read_json(path/"request.json"),{"id":token,"action":"apply"})

if __name__=="__main__":unittest.main()
