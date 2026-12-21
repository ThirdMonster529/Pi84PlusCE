import ctypes
import io
import json
import os
import pty
import random
import re
import select
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import urllib.parse
import requests
from PIL import Image
import serial

from pi84 import protocol as p, groq, camera, portal
from pi84.config import Config
from pi84.service import Session
from pi84.network import split_nm, Network

ROOT = Path(__file__).resolve().parents[1]


class WireTests(unittest.TestCase):
    def test_split_and_combined(self):
        packets = [p.Frame(p.HELLO, 0, b"PI84/1"),
                   p.Frame(p.CHAT, 96, bytes(range(256))*4),
                   p.Frame(p.DONE, 96)]
        wire = b"garbage" + b"".join(p.encode(f.kind, f.request, f.payload) for f in packets)
        decoder = p.Decoder()
        got = []
        for i in range(0, len(wire), 7):
            got += decoder.feed(wire[i:i+7])
        self.assertEqual(got, packets)

    def test_crc_corruption(self):
        bad = bytearray(p.encode(p.CHUNK, 17, b"broken"))
        bad[-1] ^= 55
        d = p.Decoder()
        self.assertEqual(d.feed(bad + p.encode(p.DONE, 17)), [p.Frame(p.DONE, 17)])
        with self.assertRaises(ValueError):
            p.encode(p.CHAT, 1, b"x"*1025)

    def test_cross_language_crc_and_decode(self):
        with tempfile.TemporaryDirectory() as path:
            libpath = Path(path) / "wire.so"
            subprocess.run(["cc", "-shared", "-fPIC", "-Wall", "-Werror", "-o", str(libpath),
                            str(ROOT/"calculator/src/protocol.c")], check=True)
            lib = ctypes.CDLL(str(libpath))
            class Parser(ctypes.Structure):
                _fields_ = [("buf", ctypes.c_uint8 * 1035), ("used", ctypes.c_uint16)]
            CALLBACK = ctypes.CFUNCTYPE(None, ctypes.c_uint8, ctypes.c_uint16,
                                        ctypes.POINTER(ctypes.c_uint8), ctypes.c_uint16)
            lib.packet_encode.argtypes = [ctypes.c_void_p, ctypes.c_uint8, ctypes.c_uint16,
                                          ctypes.c_void_p, ctypes.c_uint16]
            lib.packet_encode.restype = ctypes.c_uint16
            lib.parser_feed.argtypes = [ctypes.POINTER(Parser), ctypes.c_void_p, ctypes.c_size_t, CALLBACK]
            rng = random.Random(84)
            frames = [p.Frame(rng.randrange(1, 256), rng.randrange(65536), rng.randbytes(n))
                      for n in [0, 1, 3, 64, 511, 1024, 8, 43]]
            state, received = Parser(), []
            callback = CALLBACK(lambda kind, ident, data, length: received.append(
                p.Frame(kind, ident, ctypes.string_at(data,length))))
            for f in frames:
                out = ctypes.create_string_buffer(1035)
                size = lib.packet_encode(out, f.kind, f.request, f.payload, len(f.payload))
                self.assertEqual(out.raw[:size], p.encode(f.kind, f.request, f.payload))
                encoded = p.encode(f.kind, f.request, f.payload)
                for i in range(0, len(encoded), 13):
                    part = encoded[i:i+13]
                    lib.parser_feed(ctypes.byref(state), part, len(part), callback)
            self.assertEqual(received, frames)


class KeyboardTests(unittest.TestCase):
    def test_full_alphabet_matches_physical_ti84_labels(self):
        # TI-84 Plus CE keyboard mapping, TI online calculator guide pp. 62–63.
        source = (ROOT / "calculator/src/main.c").read_text()
        table = source.split("static const keymap_t keys[]={", 1)[1].split("};", 1)[0]
        actual = dict(re.findall(r"\{kb_Key(\w+),'([a-z])',", table))
        expected = dict(zip(
            "Math Apps Prgm Recip Sin Cos Tan Power Square Comma LParen RParen Div Log 7 8 9 Mul Ln 4 5 6 Sub Sto 1 2".split(),
            "abcdefghijklmnopqrstuvwxyz"))
        self.assertEqual(actual, expected)
        self.assertIn("{kb_KeyVars,0,", table)


class WrapTests(unittest.TestCase):
    def test_native_wrapping(self):
        with tempfile.TemporaryDirectory() as directory:
            libfile = Path(directory)/"text.so"
            subprocess.run(["cc", "-shared", "-fPIC", "-Wall", "-Werror", "-o", str(libfile),
                            str(ROOT/"calculator/src/text.c")], check=True)
            lib = ctypes.CDLL(str(libfile))
            class Line(ctypes.Structure):
                _fields_ = [(k,ctypes.c_uint16) for k in ("start","end","next","width")]
            WIDTH = ctypes.CFUNCTYPE(ctypes.c_uint16, ctypes.c_char)
            size = WIDTH(lambda _: 6)
            lib.text_line.argtypes = [ctypes.c_char_p, ctypes.c_uint16, ctypes.c_uint16,
                                      ctypes.c_uint16, WIDTH]
            lib.text_line.restype = Line
            def wrap(text, maxpx):
                text = text.encode()
                lines, pos = [], 0
                while pos < len(text):
                    line = lib.text_line(text, len(text), pos, maxpx, size)
                    self.assertGreater(line.next,pos)
                    self.assertLessEqual(line.width,maxpx)
                    lines.append(text[line.start:line.end].decode())
                    pos = line.next
                return lines
            self.assertEqual(wrap("one two three", 42), ["one two","three"])
            self.assertEqual(wrap("a\nb\n\nc",42), ["a","b","","c"])
            self.assertEqual(wrap("abcdefghijk", 24), ["abcd","efgh","ijk"])
            self.assertEqual(wrap("words and    spaces",54), ["words and","spaces"])
            # Random long text with varying words and spaces never stalls or exceeds field.
            rng=random.Random(84)
            wrap("".join(rng.choice("abcdef    \n") for _ in range(3000)),238)


class AssetTests(unittest.TestCase):
    def test_preview_palette_and_letterbox(self):
        out=io.BytesIO()
        Image.new("RGB",(320,100),(255,0,0)).save(out,format="JPEG")
        preview=camera.preview(out.getvalue())
        self.assertEqual(len(preview),19200)
        self.assertEqual(preview[0],16) # black letterbox
        self.assertEqual(preview[60*160+80],196) # red (5,0,0)
        self.assertTrue(all(16<=c<=231 for c in preview))

    def test_ascii(self):
        self.assertEqual(groq.ascii_text("π × 2 ≤ √9 — café"),"pi * 2 <= sqrt9 - cafe")


class ConfigPortalTests(unittest.TestCase):
    def test_fresh_setup_defaults_and_custom_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "config.json"
            cfg = Config(file)
            self.assertEqual(cfg.get("setup_ssid"), "Pi84PlusCE")
            self.assertEqual(cfg.get("setup_password"), "rasberryti")
            saved = json.loads(file.read_text())
            self.assertEqual(saved["setup_ssid"], "Pi84PlusCE")
            self.assertEqual(saved["setup_password"], "rasberryti")
            cfg.update(setup_ssid="MyPi84", setup_password="custom-passphrase")
            reopened = Config(file)
            self.assertEqual(reopened.get("setup_ssid"), "MyPi84")
            self.assertEqual(reopened.get("setup_password"), "custom-passphrase")

    def test_private_persisted_config(self):
        with tempfile.TemporaryDirectory() as directory:
            file=Path(directory)/"config.json"
            cfg=Config(file)
            cfg.update(api_key="gsk_test",model="qwen/test")
            self.assertEqual(file.stat().st_mode & 0o777,0o600)
            cfg2=Config(file)
            self.assertEqual(cfg.get("setup_password"),cfg2.get("setup_password"))
            self.assertEqual(cfg2.get("api_key"),"gsk_test")

    def test_portal_validation_and_http(self):
        with tempfile.TemporaryDirectory() as directory:
            cfg=Config(Path(directory)/"config.json")
            got=[]
            server=portal.Portal(cfg,["Safe WiFi","<script>"],got.append,address="127.0.0.1",port=0)
            # Port 0 allocated for test. Probe redirect path explicitly.
            addr="http://127.0.0.1:"+str(server.server.server_address[1])
            try:
                response=requests.get(addr+"/",timeout=3)
                self.assertEqual(response.status_code,200)
                self.assertIn("&lt;script&gt;",response.text)
                self.assertNotIn("gsk_test",response.text)
                token=re.search('name="token" value="([^"]+)"',response.text).group(1)
                probe=requests.get(addr+"/generate_204",allow_redirects=False,timeout=3)
                self.assertEqual(probe.status_code,302)
                data=dict(token="bad",ssid="Safe WiFi",password="password1",key="gsk_test",model="qwen/test")
                self.assertEqual(requests.post(addr+"/configure",data=data,timeout=3).status_code,400)
                self.assertFalse(got)
                data["token"]=token
                data["password"]="short"
                self.assertEqual(requests.post(addr+"/configure",data=data,timeout=3).status_code,400)
                data["password"]="correct-password"
                self.assertEqual(requests.post(addr+"/configure",data=data,timeout=3).status_code,200)
                for _ in range(20):
                    if got:break
                    time.sleep(.02)
                self.assertEqual(got[0]["ssid"],"Safe WiFi")
                self.assertEqual(got[0]["key"],"gsk_test")
            finally: server.stop()

    def test_nmcli_escaping(self):
        self.assertEqual(split_nm(r"SSID:My\:network\\name"),["SSID","My:network\\name"])

    def test_network_station_state(self):
        with tempfile.TemporaryDirectory() as directory:
            cfg=Config(Path(directory)/"config.json")
            net=Network(cfg)
            class Result:
                stdout="GENERAL.STATE:100 (connected)\nGENERAL.CONNECTION:Home\nIP4.ADDRESS[1]:192.168.1.4/24\n"
            with patch("pi84.network.nm",return_value=Result()):
                self.assertTrue(net.station())
            Result.stdout="GENERAL.STATE:100 (connected)\nGENERAL.CONNECTION:pi84-setup-ap\nIP4.ADDRESS[1]:10.42.0.1/24\n"
            with patch("pi84.network.nm",return_value=Result()):
                self.assertFalse(net.station())

    def test_network_fallback_invalid_wifi_then_success(self):
        class FakeDNS:
            def poll(self): return None
        class FakeNetwork(Network):
            connected=False
            tries=0
            def station(self): return self.connected
            def start_ap(self):
                self.portal=object();self.dns=FakeDNS();self.set("SETUP")
            def stop_ap(self):
                self.portal=self.dns=None
            def join(self,form):
                self.tries+=1
                if self.tries==1:
                    self.setup_error="Bad password"
                    return False
                self.connected=True
                self.cfg.update(api_key="gsk_test",model="qwen/test")
                return True
        def until(pred):
            deadline=time.monotonic()+5
            while time.monotonic()<deadline:
                if pred():return
                time.sleep(.025)
            self.fail("Network state transition timed out")
        with tempfile.TemporaryDirectory() as directory:
            cfg=Config(Path(directory)/"config.json")
            cfg.update(setup_after=0)
            net=FakeNetwork(cfg)
            with patch("pi84.network.verify",return_value="ready"):
                net.start()
                try:
                    until(lambda:net.status().startswith("SETUP"))
                    net.submit({"ssid":"test"})
                    until(lambda:net.tries==1 and net.status().startswith("SETUP"))
                    net.submit({"ssid":"test"})
                    until(net.ready)
                    self.assertEqual(net.tries,2)
                    net.request_setup()
                    until(lambda:net.status().startswith("SETUP"))
                finally:
                    net.stop()


class GroqTests(unittest.TestCase):
    def test_stream_mock_api(self):
        class Response:
            ok=True
            status_code=200
            def __enter__(self):return self
            def __exit__(self,*_):pass
            def iter_lines(self,**_):
                for text in ["Hello ","world!"]:
                    yield b"data: "+json.dumps({"choices":[{"delta":{"content":text}}]}).encode()
                yield b"data: [DONE]"
        with patch("pi84.groq.requests.post",return_value=Response()) as call:
            answer="".join(groq.stream("gsk_fake","qwen/test",[],"hi",b"jpeg",threading.Event()))
            self.assertEqual(answer,"Hello world!")
            body=call.call_args.kwargs["json"]
            self.assertEqual(body["messages"][-1]["content"][1]["image_url"]["url"],"data:image/jpeg;base64,anBlZw==")
            self.assertTrue(body["stream"])
        Response.ok=False
        Response.status_code=429
        with patch("pi84.groq.requests.post",return_value=Response()):
            with self.assertRaisesRegex(groq.APIError,"rate limit"):
                list(groq.stream("gsk_fake","qwen/test",[],"hello",None,threading.Event()))


class IntegrationTests(unittest.TestCase):
    def test_usb_pty_chat_capture_and_reset(self):
        class FakeNet:
            setup=False
            def ready(self):return True
            def status(self):return "READY\nGroq ready"
            def request_setup(self):self.setup=True
        with tempfile.TemporaryDirectory() as directory:
            cfg=Config(Path(directory)/"config.json")
            cfg.update(api_key="gsk_test",model="qwen/test")
            net=FakeNet(); session=Session(cfg,net)
            master,slave=pty.openpty()
            port=serial.Serial(os.ttyname(slave),115200,timeout=.03,write_timeout=2)
            stop=threading.Event()
            worker=threading.Thread(target=session.run,args=(port,stop),daemon=True)
            decoder=p.Decoder()
            events=[]
            def send(kind,id,payload=b""):
                os.write(master,p.encode(kind,id,payload))
            def read_until(kind,id):
                deadline=time.monotonic()+5
                while time.monotonic()<deadline:
                    ready,_,_=select.select([master],[],[],.1)
                    if ready:
                        events.extend(decoder.feed(os.read(master,4096)))
                        if any(f.kind==kind and f.request==id for f in events):
                            return [f for f in events if f.request==id]
                self.fail(f"Missing response {kind}/{id}: {events[-3:]}")
            def fake_stream(key,model,history,prompt,image,cancel):
                yield "Hello "
                yield "from Pi84"
            preview=bytes([16,17,18,19])*4800
            try:
                with patch("pi84.groq.stream",side_effect=fake_stream) as mocked, patch("pi84.camera.capture",return_value=(b"jpeg",preview)):
                    worker.start()
                    send(p.HELLO,0,b"PI84/1")
                    self.assertEqual(next(f.payload for f in read_until(p.STATUS,0) if f.kind==p.STATUS),b"READY\nGroq ready")
                    send(p.CHAT,1,b"hello")
                    frames=read_until(p.DONE,1)
                    self.assertEqual(b"".join(f.payload for f in frames if f.kind==p.CHUNK),b"Hello from Pi84")
                    send(p.CAPTURE,2)
                    frames=read_until(p.PREVIEW_END,2)
                    self.assertEqual(frames[0].payload,bytes([160,120]))
                    chunks=[f for f in frames if f.kind==p.PREVIEW_DATA]
                    expected=0
                    for f in chunks:
                        self.assertEqual(int.from_bytes(f.payload[:2],"little"),expected)
                        expected+=len(f.payload)-2
                    self.assertEqual(b"".join(f.payload[2:] for f in chunks),preview)
                    send(p.IMAGE_CHAT,3,b"what is this?")
                    read_until(p.DONE,3)
                    self.assertEqual(mocked.call_args.args[4],b"jpeg")
                    self.assertEqual(len(mocked.call_args.args[2]),2)
                    send(p.NEW_CHAT,4);read_until(p.DONE,4)
                    self.assertEqual(session.history,[])
                    send(p.IMAGE_CHAT,5,b"missing image");read_until(p.ERROR,5)
                    send(p.SETUP,6);read_until(p.DONE,6);self.assertTrue(net.setup)
            finally:
                stop.set();worker.join(3);port.close();os.close(master);os.close(slave)


if __name__=="__main__":
    unittest.main()
