import base64
import io
import json
import os
from pathlib import Path
import pty
import select
import struct
import tempfile
import threading
import time
import unittest
from unittest.mock import patch,MagicMock

import serial
from PIL import Image
from pi84 import camera, groq, native_usb as native, preferences as pref, protocol as p, __version__
from pi84.release_format import version_number
from pi84.history import History, PAGE_SIZE
from pi84.config import Config
from pi84.service import Session
from pi84.network import Network

ROOT=Path(__file__).resolve().parents[1]


class StorageTests(unittest.TestCase):
    def test_prefs_defaults_migration_and_validation(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"config.json"
            cfg=Config(path)
            self.assertEqual(pref.read(cfg),pref.DEFAULT)
            self.assertEqual(pref.decode(pref.encode(cfg)),pref.DEFAULT)
            self.assertRaises(ValueError,pref.decode,struct.pack("<BBHB",0,0,1024,1))
            self.assertRaises(ValueError,pref.decode,struct.pack("<BBHB",1,3,8192,1))
            wanted=dict(model=pref.QWEN,reasoning_effort="none",max_completion_tokens=4096,response_length="detailed")
            cfg.update(**wanted)
            self.assertEqual(pref.read(Config(path)),wanted)

    def test_legacy_settings_preserved(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"config.json"
            path.write_text(json.dumps({"model":pref.QWEN,"api_key":"gsk_example","setup_password":"custom-password","setup_ssid":"Test"}))
            cfg=Config(path)
            self.assertEqual(cfg.get("model"),pref.QWEN)
            self.assertEqual(cfg.get("api_key"),"gsk_example")
            self.assertEqual(cfg.get("setup_password"),"custom-password")
            self.assertEqual(cfg.get("max_completion_tokens"),1024)

    def test_saved_chats_photo_edit_and_delete(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"history.sqlite"
            db=History(path)
            a=db.current()
            self.assertEqual(a,db.current())
            db.append(a,"First","Answer",b"jpeg")
            db.append(a,"Second","Another answer")
            self.assertEqual(path.stat().st_mode&0o777,0o600)
            restart=History(path)
            self.assertEqual(restart.current(),a)
            messages,_=restart.page(a,0)
            photo=messages[0][0]
            self.assertEqual(restart.editable(a,photo),("First",b"jpeg"))
            self.assertEqual(restart.context(a,before=photo),[])
            b=restart.append(a,"Edited","New result",b"jpeg",before=photo)
            self.assertNotEqual(a,b)
            self.assertEqual(restart.current(),b)
            self.assertEqual(restart.editable(b,restart.page(b,0)[0][0][0]),("Edited",b"jpeg"))
            self.assertEqual(len(restart.page(a,0)[0]),4)
            restart.rename(b,"  My    chat ")
            self.assertEqual(restart.title(b),"My chat")
            restart.delete(b)
            self.assertEqual(len(restart.list(0)[0]),1)
            self.assertNotEqual(restart.current(),b)

    def test_long_reply_pagination_and_context_budget(self):
        with tempfile.TemporaryDirectory() as d:
            db=History(Path(d)/"db")
            chat=db.current()
            original="a"*17000
            db.append(chat,"hi",original)
            newest,more=db.page(chat,0)
            self.assertTrue(more)
            older,more=db.page(chat,1)
            self.assertFalse(more)
            self.assertLessEqual(len(newest),PAGE_SIZE)
            self.assertEqual("".join(x[3] for x in older+newest if x[1]),original)
            for i in range(10):db.append(chat,"question "*40,"answer "*500)
            context=db.context(chat)
            self.assertLessEqual(sum(len(x["content"]) for x in context),4500)
            self.assertEqual(context[-1]["role"],"assistant")

    def test_usage_is_model_specific_and_retry_persistent(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"db"
            db=History(path)
            db.record(pref.GPT,100,200,True)
            db.record(pref.GPT,200,400,False)
            db.record(pref.QWEN,2048,100,True)
            db.retry(pref.GPT,60)
            minute,day,last,retry=History(path).usage(pref.GPT)
            self.assertEqual(minute,(2,900,0))
            self.assertEqual(day,minute)
            self.assertEqual(last,(200,400,0))
            self.assertGreater(retry,0)
            self.assertEqual(db.usage(pref.QWEN)[0],(1,2148,1))


class GroqSettingsTests(unittest.TestCase):
    def test_request_parameters_and_usage(self):
        class Response:
            ok=True
            headers={}
            def __enter__(self):return self
            def __exit__(self,*_):pass
            def iter_lines(self,**_):
                yield b'data: {"choices":[{"delta":{"content":"Hello"}}]}'
                yield b'data: {"choices":[{"delta":{},"finish_reason":"stop"}],"x_groq":{"usage":{"prompt_tokens":321,"completion_tokens":123}}}'
                yield b'data: [DONE]'
        settings=dict(pref.DEFAULT,reasoning_effort="high",max_completion_tokens=2048,response_length="concise")
        usage={}
        with patch("pi84.groq.requests.post",return_value=Response()) as mock:
            self.assertEqual("".join(groq.stream("key",pref.GPT,[],"hi",None,threading.Event(),settings,usage)),"Hello")
            sent=mock.call_args.kwargs["json"]
            self.assertEqual(sent["reasoning_effort"],"high")
            self.assertEqual(sent["max_completion_tokens"],2048)
            self.assertFalse(sent["include_reasoning"])
            self.assertIn("brief",sent["messages"][0]["content"])
            self.assertEqual(usage,dict(input=321,output=123,exact=True))
        with patch("pi84.groq.requests.post") as mock:
            with self.assertRaisesRegex(groq.APIError,"text only"):
                list(groq.stream("key",pref.GPT,[],"hi",b"jpeg",threading.Event(),settings,{}))
            mock.assert_not_called()

    def test_429_retry_header(self):
        mock=MagicMock()
        mock.__enter__.return_value.ok=False
        mock.__enter__.return_value.status_code=429
        mock.__enter__.return_value.headers={"retry-after":"12.2"}
        with patch("pi84.groq.requests.post",return_value=mock):
            with self.assertRaises(groq.APIError) as exc:
                list(groq.stream("key",pref.GPT,[],"hi",None,threading.Event()))
            self.assertEqual(exc.exception.retry,13)
            self.assertIn("13s",str(exc.exception))


class NetworkSecurityTests(unittest.TestCase):
    def test_access_point_forces_rsn_ccmp(self):
        with tempfile.TemporaryDirectory() as d:
            net=Network(Config(Path(d)/"config"))
            fake=MagicMock()
            fake.poll.return_value=None
            with patch.object(net,"scan",return_value=[]),patch("pi84.network.nm") as nm,patch("pi84.network.subprocess.Popen",return_value=fake),patch("pi84.network.Portal"),patch("pi84.network.time.sleep"):
                net.start_ap()
                args=next(call.args for call in nm.call_args_list if call.args[:2]==("con","add"))
                for key,val in [("proto","rsn"),("pairwise","ccmp"),("group","ccmp")]:
                    self.assertEqual(args[args.index("802-11-wireless-security."+key)+1],val)


class NativeTests(unittest.TestCase):
    def test_bundle_entries_checksums(self):
        from pi84.native_assets import LAUNCHER,CLIBS
        self.assertEqual(base64.b64decode(LAUNCHER),(ROOT/"release/PI84.8xp").read_bytes())
        libs=list(native.entries(base64.b64decode(CLIBS)))
        self.assertEqual(set(x[0] for x in libs),set(native.LIBS))
        x=bytearray(base64.b64decode(LAUNCHER));x[100]^=1
        with self.assertRaises(ValueError):list(native.entries(x))

    def test_native_plan_install_upgrade_and_preserve(self):
        class MockLink:
            def __init__(self):
                self.data={("Unrelated",6):b"original",("GRAPHX",21):b"existing shared library"}
                self.writes=[]
            def list(self):return {k:len(v) for k,v in self.data.items()}
            def read(self,name,typ):return self.data[(name,typ)]
            def send(self,blob):
                name,typ,data,_=list(native.entries(blob))[0]
                self.data[(name,typ)]=data
                self.writes.append(name)
        link=MockLink()
        native.sync(link,ROOT/"pi",lambda *_:None)
        self.assertEqual(link.data[("Unrelated",6)],b"original")
        self.assertEqual(link.data[("GRAPHX",21)],b"existing shared library")
        self.assertEqual(link.writes[-1],"PI84")
        self.assertIn("P84A",link.writes)
        self.assertEqual(native.valid_marker(link.data[("P84MA",21)][2:],link.data[("P84A",6)][2:]),version_number(__version__))
        link.writes.clear()
        native.sync(link,ROOT/"pi",lambda *_:None)
        self.assertEqual(link.writes,[])
        # Corrupt active marker -> preserve A fallback and populate B.
        link.data[("P84MA",21)]=b"broken"
        native.sync(link,ROOT/"pi",lambda *_:None)
        self.assertEqual(link.writes,["P84B","P84MB"])
        self.assertEqual(native.valid_marker(link.data[("P84MB",21)][2:],link.data[("P84B",6)][2:]),version_number(__version__))
        # A write failure before the marker keeps the previous valid slot.
        link.data[("P84MB",21)]=b"broken"
        link.writes.clear()
        original_send=link.send
        def interrupted(blob):
            if list(native.entries(blob))[0][0]=="P84B":
                raise RuntimeError("disconnected")
            original_send(blob)
        link.send=interrupted
        with self.assertRaisesRegex(RuntimeError,"disconnected"):
            native.sync(link,ROOT/"pi",lambda *_:None)
        self.assertNotIn("P84MB",link.writes)
        self.assertNotIn("PI84",link.writes)


class ModernPTYTests(unittest.TestCase):
    def test_end_to_end_preferences_history_edit_camera_and_rate_limit(self):
        class Net:
            def status(self):return "READY\nGroq ready"
            def ready(self):return True
        class Live:
            closed=0
            def __init__(self,cfg):pass
            def frame(self,cancel):return bytes([16,17,18,19])*4800
            def close(self):Live.closed+=1
        def fake_stream(key,model,history,prompt,image,cancel,settings=None,usage=None):
            if prompt=="limit":raise groq.APIError("Rate limit. Retry in 5s.",5)
            usage.update(input=234,output=100,exact=True)
            yield "Response to "+prompt
        with tempfile.TemporaryDirectory() as d:
            cfg=Config(Path(d)/"config")
            cfg.update(api_key="gsk_test")
            session=Session(cfg,Net())
            master,slave=pty.openpty()
            port=serial.Serial(os.ttyname(slave),115200,timeout=.03,write_timeout=2)
            stop=threading.Event()
            worker=threading.Thread(target=session.run,args=(port,stop),daemon=True)
            decoder=p.Decoder()
            event=[]
            def send(kind,rid,raw=b""):
                os.write(master,p.encode(kind,rid,raw))
            def receive(kind,rid):
                deadline=time.monotonic()+5
                while time.monotonic()<deadline:
                    if any(x.kind==kind and x.request==rid for x in event):
                        return [x for x in event if x.request==rid]
                    ready,_,_=select.select([master],[],[],.1)
                    if ready:event.extend(decoder.feed(os.read(master,4096)))
                self.fail(f"Missing {kind}/{rid}: {event[-4:]}")
            def exchange(kind,rid,raw=b"",final=p.DONE):
                send(kind,rid,raw);return receive(final,rid)
            try:
                with patch("pi84.groq.stream",side_effect=fake_stream) as mocked,patch("pi84.camera.LiveCamera",Live),patch("pi84.camera.capture",return_value=(b"jpeg",bytes([16])*19200)),patch("pi84.camera.preview",return_value=bytes([17])*19200):
                    worker.start()
                    send(p.HELLO,0,b"PI84/1")
                    receive(p.PREF_STATE,0)
                    exchange(p.CHAT_CURRENT,1)
                    old=session.chat
                    exchange(p.LIVE_FRAME,2,final=p.ERROR)
                    mocked.assert_not_called()
                    exchange(p.PREF_SET,3,struct.pack("<BBHB",1,0,2048,0))
                    self.assertEqual(cfg.get("model"),pref.QWEN)
                    frames=exchange(p.LIVE_FRAME,4,final=p.LIVE_END)
                    self.assertEqual(sum(len(f.payload)-2 for f in frames if f.kind==p.PREVIEW_DATA),19200)
                    exchange(p.LIVE_FRAME,5,final=p.LIVE_END)
                    exchange(p.CAPTURE,6,final=p.PREVIEW_END)
                    self.assertEqual(Live.closed,1)
                    exchange(p.PREF_SET,7,struct.pack("<BBHB",0,1,1024,1),final=p.ERROR)
                    exchange(p.IMAGE_CHAT,8,b"photo")
                    self.assertEqual(mocked.call_args.args[4],b"jpeg")
                    rows=exchange(p.CHAT_CURRENT,9)
                    uid=next(struct.unpack_from("<I",f.payload)[0] for f in rows if f.kind==p.MESSAGE_BEGIN and f.payload[4]==0)
                    saved=exchange(p.SAVED_PHOTO,18,struct.pack("<I",uid),final=p.PREVIEW_END)
                    self.assertEqual(sum(len(f.payload)-2 for f in saved if f.kind==p.PREVIEW_DATA),19200)
                    self.assertEqual(session.image,None)
                    exchange(p.EDIT_CHAT,10,struct.pack("<I",uid)+b"revised")
                    self.assertNotEqual(session.chat,old)
                    self.assertEqual(mocked.call_args.args[4],b"jpeg")
                    self.assertEqual(len(session.store.list(0)[0]),2)
                    exchange(p.CHAT_RENAME,11,struct.pack("<I",session.chat)+b"My branch")
                    rows=exchange(p.CHAT_LIST,12,struct.pack("<H",0))
                    self.assertTrue(any(b"My branch" in f.payload for f in rows if f.kind==p.LIST_ROW))
                    exchange(p.CHAT_DELETE,13,struct.pack("<I",old))
                    exchange(p.PREF_SET,14,struct.pack("<BBHB",0,1,1024,1))
                    exchange(p.CHAT,15,b"limit",final=p.ERROR)
                    self.assertGreater(session.store.usage(pref.GPT)[3],0)
                    before=mocked.call_count
                    exchange(p.CHAT,16,b"again",final=p.ERROR)
                    self.assertEqual(mocked.call_count,before)
                    usage=exchange(p.USAGE_GET,17)
                    self.assertEqual(len(next(f.payload for f in usage if f.kind==p.USAGE_STATE)),29)
            finally:
                stop.set();worker.join(3);port.close();os.close(master);os.close(slave)


if __name__=="__main__":unittest.main()
