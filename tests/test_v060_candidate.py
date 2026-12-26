"""Host-model boundary, recovery, SDK and UI protocol tests; no CE claims."""
import ctypes as c
import json
import os
import queue
import threading
import struct
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path
from collections import deque
from pi84 import recovery, community, protocol, calc_ota
from pi84.release_format import ti_payload

ROOT=Path(__file__).resolve().parents[1]
class Record(c.Structure):
    _fields_=[("version",c.c_uint32),("size",c.c_uint16),("crc",c.c_uint32)]
class Receiver(c.Structure):
    _fields_=[("source",c.c_uint8),("handle",c.c_uint8),("version",c.c_uint32),
             ("crc",c.c_uint32),("received",c.c_uint16),("offer",Record),
             ("created",c.c_bool),("verified",c.c_bool)]
def payload(size):
    return b"\xef\x7b"+bytes((i*17)%256 for i in range(size-2))
def xp(raw):
    data=struct.pack("<H",len(raw))+raw
    body=struct.pack("<HHB8sBBH",13,len(data),6,b"P84A\0\0\0\0",0,128,len(data))+data
    return b"**TI83F*\x1a\x0a\x00"+bytes(42)+struct.pack("<H",len(body))+body+struct.pack("<H",sum(body)&65535)
class ReceiverTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        path=Path(cls.tmp.name)/"receiver.so"
        subprocess.run(["cc","-shared","-fPIC","-Wall","-Wextra","-Werror","-I",str(ROOT/"tests/mocks"),"-o",str(path),
          *[str(ROOT/f) for f in ("calculator/src/slots.c","calculator/updater/src/receiver.c","tests/mocks/fileioc.c")]],check=True)
        cls.lib=c.CDLL(str(path))
        signatures={
            "rx_init":([c.POINTER(Receiver),c.c_uint8,c.c_uint32],None),
            "rx_begin_single":([c.POINTER(Receiver),c.c_char_p,c.c_uint16,c.c_uint32],c.c_int),
            "rx_chunk":([c.POINTER(Receiver),c.c_char_p,c.c_uint16],c.c_int),
            "rx_verify":([c.POINTER(Receiver)],c.c_int),"rx_commit":([c.POINTER(Receiver)],c.c_uint8),
            "rx_abort":([c.POINTER(Receiver)],None),"slot_check":([c.c_uint8,c.POINTER(Record)],c.c_bool),
            "slot_read":([c.c_uint8,c.POINTER(Record)],c.c_bool),"mock_free_ram":([c.c_size_t],None),
            "mock_fail_archive":([c.c_bool],None),
        }
        for name,(args,result) in signatures.items():
            f=getattr(cls.lib,name);f.argtypes=args;f.restype=result
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def setUp(self):self.lib.mock_reset();self.init()
    def init(self,version=0x503):
        self.r=Receiver();self.lib.rx_init(c.byref(self.r),2,version)
    def begin(self,raw,version=0x600,requested=0,slot=0):
        h=struct.pack("<BIHI",slot,version,len(raw),zlib.crc32(raw));return self.lib.rx_begin_single(c.byref(self.r),h,len(h),requested)
    def transfer(self,b):
        for i in range(0,len(b),512):
            data=struct.pack("<H",i)+b[i:i+512]
            self.assertEqual(self.lib.rx_chunk(c.byref(self.r),data,len(data)),0)
    def complete(self,raw,version=0x600,requested=0):
        self.assertEqual(self.begin(raw,version,requested),0);self.transfer(raw)
        self.assertEqual(self.lib.rx_verify(c.byref(self.r)),0)
        self.assertEqual(self.lib.rx_commit(c.byref(self.r)),2)
        self.assertTrue(self.lib.slot_check(0,c.byref(self.r.offer)))
        self.assertFalse(self.lib.slot_read(1,c.byref(Record())))
    def test_exact_60000_transfer_and_restore(self):
        self.complete(payload(60000));self.init(0x600)
        self.complete(payload(47700),0x503,0x503)
        self.init(0x503);self.complete(payload(47700),0x503,0x503)
    def test_real_python_sender_to_c_receiver_60000(self):
        outer=self
        raw=payload(60000)
        class Network:
            def status(self):return "READY"
        class Link:
            def __init__(self,folder):
                self.closed=threading.Event();self.update_acks=queue.Queue()
                self.ota_journal=calc_ota.Journal(Path(folder)/"status.json")
                self.network=Network();self.committed=False;self.data_frames=0
            def emit(self,kind,request=0,payload=b"",cancel=None):
                if isinstance(payload,str):payload=payload.encode()
                # Roundtrip real packet framing before simulated calculator handling.
                frame=protocol.Decoder().feed(protocol.encode(kind,request,payload))[0]
                if kind==protocol.UPDATE_BEGIN:
                    outer.assertEqual(outer.lib.rx_begin_single(c.byref(outer.r),frame.payload,len(frame.payload),0),0)
                    self.update_acks.put(struct.pack("<BH",0,0))
                elif kind==protocol.UPDATE_DATA:
                    outer.assertEqual(outer.lib.rx_chunk(c.byref(outer.r),frame.payload,len(frame.payload)),0)
                    self.data_frames+=1;self.update_acks.put(struct.pack("<BH",1,outer.r.received))
                elif kind==protocol.UPDATE_END:
                    outer.assertEqual(outer.lib.rx_verify(c.byref(outer.r)),0)
                    self.update_acks.put(struct.pack("<BH",2,len(raw)))
                elif kind==protocol.UPDATE_READY:
                    outer.assertEqual(outer.lib.rx_commit(c.byref(outer.r)),2);self.committed=True
        with tempfile.TemporaryDirectory() as d:
            link=Link(d);header=struct.pack("<BIHI",0,0x600,len(raw),zlib.crc32(raw))
            frame=protocol.Frame(protocol.UPDATE_CHECK,9,struct.pack("<BIB",0,0x503,17))
            calc_ota.send_program(link,frame,threading.Event(),header,raw,True)
            self.assertTrue(link.committed);self.assertEqual(link.data_frames,118)
            self.assertEqual(link.ota_journal.state["attempt"]["state"],"awaiting_install")
            link.ota_journal.running(0,0x600)
            self.assertEqual(link.ota_journal.state["attempt"]["state"],"running_confirmed")
    def test_oversize_and_invalid_target_rejected(self):
        self.assertEqual(self.begin(payload(60001)),1)
        self.assertEqual(self.begin(payload(60000),slot=1),1)
        self.assertEqual(self.begin(payload(60000),0x502),1)
        self.assertEqual(self.begin(payload(60000),0x502,0x503),1)
    def test_low_ram_preserves_old_program(self):
        self.complete(payload(47000));prior=self.r.offer
        self.init(0x600);self.lib.mock_free_ram(62047)
        self.assertEqual(self.begin(payload(60000),0x601),3)
        self.assertTrue(self.lib.slot_check(0,c.byref(prior)))
    def test_cancel_and_retry_after_overwrite(self):
        self.assertEqual(self.begin(payload(60000)),0)
        data=b"\x00\x00\xef\x7b"
        self.assertEqual(self.lib.rx_chunk(c.byref(self.r),data,len(data)),0)
        self.lib.rx_abort(c.byref(self.r));self.assertFalse(self.lib.slot_read(0,c.byref(Record())))
        self.init(0);self.complete(payload(60000),0x600,0x600)
    def test_crc_and_archive_failure_never_mark_success(self):
        raw=payload(60000);self.assertEqual(self.begin(raw),0)
        self.transfer(raw[:-1]+bytes([raw[-1]^1]))
        self.assertEqual(self.lib.rx_verify(c.byref(self.r)),6)
        self.lib.rx_abort(c.byref(self.r));self.init()
        self.assertEqual(self.begin(raw),0);self.transfer(raw)
        self.assertEqual(self.lib.rx_verify(c.byref(self.r)),0)
        self.lib.mock_fail_archive(True)
        self.assertEqual(self.lib.rx_commit(c.byref(self.r)),4)
        self.assertFalse(self.lib.slot_read(0,c.byref(Record())))
class RecoveryTest(unittest.TestCase):
    def test_file_format_boundary(self):
        self.assertEqual(ti_payload(xp(payload(60000)),0),payload(60000))
        with self.assertRaises(ValueError):ti_payload(xp(payload(60001)),0)
    def test_local_history_and_exact_restore(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for version,size in (("0.5.3",48000),("0.6.0",60000),("0.6.1",60000)):
                folder=root/version; (folder/"calculator").mkdir(parents=True)
                (folder/"VERSION").write_text(version)
                (folder/"calculator/P84A.8xp").write_bytes(xp(payload(size)))
            active=root/"0.6.0"
            query=struct.pack("<BIB",0,0x600,33)
            self.assertEqual(recovery.offer(query,active,root),b"HIST"+struct.pack("<II",0x600,0x503))
            h,raw=recovery.offer(struct.pack("<BIBI",0,0x600,35,0x503),active,root)
            self.assertEqual(struct.unpack("<BIHI",h)[:3],(0,0x503,48000))
            self.assertEqual(len(raw),48000)
            with self.assertRaises(ValueError):recovery.offer(struct.pack("<BIBI",0,0x600,35,0x601),active,root)
            (root/"0.5.3/calculator/P84A.8xp").chmod(0o666)
            self.assertNotIn(0x503,recovery.versions(active,root))
class CommunityTest(unittest.TestCase):
    def test_manifest_rejects_executable_and_traversal(self):
        item=dict(community.CATALOG[0])
        for bad in (dict(item,id="../etc"),dict(item,script="import os"),dict(item,icon=["A"]*8),dict(item,sdk=True)):
            with self.assertRaises(ValueError):community.validate(bad)
        with self.assertRaises(ValueError):community.decode(b'{"id":"a","id":"b"}')
    def test_game_both_solvable(self):
        for item in community.CATALOG:
            game=community.Game(item);start=game.position
            # BFS visits all star destinations before finding goal.
            stars=frozenset(i for i,t in enumerate(game.tiles) if t=="*")
            todo=deque([(start,stars,[])])
            seen={(start,stars)}
            while todo:
                i,left,path=todo.popleft()
                if game.tiles[i]=="G" and not left:break
                for k,(dx,dy) in enumerate(((0,-1),(0,1),(-1,0),(1,0))):
                    x,y=i%10+dx,i//10+dy;j=y*10+x
                    if not(0<=x<10 and 0<=y<8) or game.tiles[j]=="#":continue
                    state=j,left-{j}
                    if state in seen:continue
                    seen.add(state);todo.append((state[0],state[1],path+[k]))
            else:self.fail("No solution to "+item["name"])
            for k in path:game.step(k)
            self.assertTrue(game.won);self.assertEqual(len(game.frame()),83)
    def test_install_reopen_uninstall(self):
        with tempfile.TemporaryDirectory() as d:
            s=community.Store(d);item=community.CATALOG[0]
            s.install(item);self.assertEqual(community.Store(d).installed()[item["id"]],item)
            s.uninstall(item);self.assertFalse(s.installed())
    def test_catalog_wire_and_remote_trust(self):
        from unittest.mock import patch
        class Config:
            def __init__(self,d):self.path=Path(d)/"config.json"
        class Session:
            def __init__(self,d):self.cfg=Config(d);self.frames=[]
            def emit(self,kind,req,payload,cancel):self.frames.append(protocol.Frame(kind,req,payload))
        with tempfile.TemporaryDirectory() as d:
            session=Session(d);cancel=threading.Event()
            official=community.CATALOG[0]
            fake=dict(official,id="unsigned-new")
            rows=[{"package":official,"downloads":12,"rating":4.5,"ratings":2},
                  {"package":fake,"raw":"{}", "signature":"bad"}]
            with patch.object(community,"remote_catalog",return_value=rows):
                community.panel(session,protocol.Frame(protocol.TOOL_LIST,2),cancel,community.POPULAR,0)
            self.assertEqual(len(session.app_rows),2)
            self.assertNotIn("unsigned-new",session.community.catalog)
            self.assertIn(b"12 DL",session.frames[1].payload)
            item_id=struct.pack("<I",1)
            for action in (community.DETAIL,community.INSTALL,community.RUN):
                session.frames.clear()
                community.action(session,protocol.Frame(protocol.TOOL_ACTION,3),cancel,action,item_id)
                self.assertEqual(session.frames[0].kind,protocol.APP_VIEW)
            self.assertEqual(session.frames[0].payload[:3],bytes([1,10,8]))
            community.action(session,protocol.Frame(protocol.TOOL_ACTION,4),cancel,community.MOVE,b"\x03")
            self.assertEqual(session.app_game.moves,1)
            community.action(session,protocol.Frame(protocol.TOOL_ACTION,5),cancel,community.REMOVE,item_id)
            self.assertFalse(session.community.installed())
    def test_signature_tamper(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d);priv=path/"private.pem";pub=path/"public.pem"
            subprocess.run(["openssl","genpkey","-algorithm","ED25519","-out",str(priv)],check=True)
            subprocess.run(["openssl","pkey","-in",str(priv),"-pubout","-out",str(pub)],check=True)
            raw=community.encode(community.CATALOG[0]);(path/"app").write_bytes(raw)
            subprocess.run(["openssl","pkeyutl","-sign","-inkey",str(priv),"-rawin","-in",str(path/"app"),"-out",str(path/"sig")],check=True)
            signature=(path/"sig").read_bytes()
            self.assertEqual(community.verify_community(raw,signature,pub),community.CATALOG[0])
            with self.assertRaises(ValueError):community.verify_community(raw+b" ",signature,pub)
if __name__=="__main__":unittest.main()
