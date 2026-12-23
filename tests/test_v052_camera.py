"""Viewfinder speed, bounded buffering and unchanged USB wire compatibility."""
import ctypes
import io
import importlib.util
import struct
import random
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from pi84 import camera, protocol, system_info

ROOT=Path(__file__).resolve().parents[1]


def jpeg(color=(120,60,30)):
    out=io.BytesIO()
    Image.new("RGB",(160,120),color).save(out,"JPEG",quality=95)
    return out.getvalue()


class Camera(unittest.TestCase):
    def test_sizes_palette_and_still(self):
        raw=jpeg()
        for fast,size in ((False,19200),(True,4800)):
            for zoom in (False,True):
                pixels=camera.live_preview(raw,fast,zoom)
                self.assertEqual(len(pixels),size)
                self.assertTrue(all(16<=x<=231 for x in pixels))
        self.assertEqual(len(camera.preview(raw)),19200)
    def test_zoom_crops_edges_not_still(self):
        im=Image.new("RGB",(160,120),"red")
        im.paste("blue",(40,30,120,90))
        b=io.BytesIO();im.save(b,"JPEG",quality=100)
        raw=b.getvalue()
        self.assertNotEqual(camera.live_preview(raw,True)[0],camera.live_preview(raw,True,True)[0])
        self.assertEqual(camera.live_preview(raw,True,True)[5*80+5],camera.live_preview(raw,True,True)[40*80+40])
    def test_mjpeg_partial_and_newest(self):
        parser=camera.MJPEGFrames()
        one,two=jpeg((255,0,0)),jpeg((0,255,0))
        self.assertIsNone(parser.feed(b"junk"+one[:1]))
        self.assertEqual(parser.feed(one[1:]+two[:50]),one)
        self.assertEqual(parser.feed(two[50:]+one+two),two)
        self.assertEqual(parser.feed(b"\xff\xd8junk"+one),one)
        self.assertIsNone(parser.feed(b"\xff\xd8"+b"x"*(camera.MAX_FRAME+1)))
        self.assertLessEqual(len(parser.buffer),1)
        self.assertEqual(parser.feed(two),two)
    def test_latest_only_and_cancel(self):
        live=camera.LiveCamera.__new__(camera.LiveCamera)
        live.changed=threading.Condition();live.stop=threading.Event()
        live.sequence=4;live.delivered=1;live.latest=jpeg();live.error=None
        cancel=threading.Event()
        self.assertEqual(len(live.frame(cancel,True)),4800)
        self.assertEqual(live.delivered,4)
        cancel.set()
        with self.assertRaises(camera.CameraError):live.frame(cancel)
    def test_oversize_image_dimensions_rejected(self):
        b=io.BytesIO();Image.new("RGB",(641,120)).save(b,"JPEG")
        with self.assertRaises(camera.CameraError):camera.live_preview(b.getvalue())
    def test_storage(self):
        total,free=system_info.storage("/")
        self.assertGreater(total,0);self.assertGreaterEqual(total,free)
        self.assertIsNone(system_info.storage("/no-such-directory-pi84"))
    def test_palette_matches_original_formula(self):
        r=random.Random(12)
        im=Image.frombytes("RGB",(100,1),bytes(r.randrange(256) for _ in range(300)))
        expected=bytes(16+36*((a*5+127)//255)+6*((b*5+127)//255)+((c*5+127)//255) for a,b,c in im.getdata())
        self.assertEqual(camera.palette(im),expected)


@unittest.skipUnless(shutil.which("cc"),"host C compiler required")
class Wire(unittest.TestCase):
    def test_c_decoder_and_encoder_match_python(self):
        # Compare the actual calculator C protocol implementation, including
        # one-byte fragmentation, split magic, multiple packets and CRC damage.
        with tempfile.TemporaryDirectory() as d:
            so=Path(d)/"protocol.so"
            subprocess.run(["cc","-shared","-fPIC","-O2","-Wall","-Wextra","-Werror",str(ROOT/"calculator/src/protocol.c"),"-o",str(so)],check=True)
            lib=ctypes.CDLL(str(so))
            class Parser(ctypes.Structure):
                _fields_=[("buf",ctypes.c_uint8*1035),("used",ctypes.c_uint16)]
            cbtype=ctypes.CFUNCTYPE(None,ctypes.c_uint8,ctypes.c_uint16,ctypes.c_void_p,ctypes.c_uint16)
            lib.parser_feed.argtypes=[ctypes.POINTER(Parser),ctypes.c_char_p,ctypes.c_size_t,cbtype]
            lib.packet_encode.argtypes=[ctypes.c_void_p,ctypes.c_uint8,ctypes.c_uint16,ctypes.c_char_p,ctypes.c_uint16]
            lib.packet_encode.restype=ctypes.c_uint16
            rng=random.Random(528)
            packets=[];expected=[]
            for i in range(60):
                payload=rng.randbytes(rng.choice([0,1,2,30,511,1024]))
                kind=rng.randrange(256);wire=protocol.encode(kind,i,payload)
                out=ctypes.create_string_buffer(1035)
                length=lib.packet_encode(out,kind,i,payload,len(payload))
                self.assertEqual(out.raw[:length],wire)
                expected.append((kind,i,payload));packets.append(wire)
            damaged=bytearray(protocol.encode(2,65000,b"not valid"));damaged[-1]^=1
            stream=b"garbage"+bytes(damaged)+b"\x00\x00".join(packets)
            for fragment in (1,3,9,73,4096):
                parser=Parser();result=[]
                cb=cbtype(lambda k,i,p,n:result.append((k,i,ctypes.string_at(p,n))))
                for off in range(0,len(stream),fragment):
                    chunk=stream[off:off+fragment]
                    lib.parser_feed(ctypes.byref(parser),chunk,len(chunk),cb)
                self.assertEqual(result,expected)
                self.assertEqual(parser.used,0)


@unittest.skipUnless(importlib.util.find_spec("serial"),"pyserial required")
class ViewfinderIntegration(unittest.TestCase):
    def test_negotiated_speed_detail_zoom_and_legacy(self):
        from test_ota_v031 import PTY
        p=protocol
        size_calls=[]
        class Live:
            def __init__(self,cfg):pass
            def frame(self,cancel,fast=False,zoom=False):
                size_calls.append((fast,zoom))
                return bytes([16])*(4800 if fast else 19200)
            def close(self):pass
        def frame(link,rid,request,width,height):
            link.send(p.LIVE_FRAME,rid,request)
            self.assertEqual(link.receive(p.PREVIEW_BEGIN,rid).payload,bytes([width,height]))
            got=0
            while got<width*height:
                packet=link.receive(p.PREVIEW_DATA,rid).payload
                self.assertEqual(int.from_bytes(packet[:2],"little"),got)
                got+=len(packet)-2
            self.assertEqual(got,width*height)
            link.receive(p.LIVE_END,rid)
        with tempfile.TemporaryDirectory() as d, patch("pi84.camera.LiveCamera",Live), PTY(d) as link:
            link.send(p.LIVE_FRAME,1,b"\x01\x01\x00")
            self.assertIn(b"Invalid calculator request",link.receive(p.ERROR,1).payload)
            frame(link,2,b"\x01",160,120)
            link.send(p.UPDATE_REPORT,0,struct.pack("<BIBBI",0,0x502,0,0,0))
            link.receive(p.UPDATE_REPORT_OK,0)
            self.assertEqual(link.receive(p.CAMERA_CAPS,0).payload,b"\x01")
            frame(link,3,b"\x01\x01\x00",80,60)
            frame(link,4,b"\x01\x00\x01",160,120)
            link.send(p.LIVE_FRAME,5,b"\x01\x02\x00")
            self.assertIn(b"Invalid calculator request",link.receive(p.ERROR,5).payload)
        self.assertEqual(size_calls,[(False,False),(True,False),(False,True)])


if __name__=="__main__":
    unittest.main()
