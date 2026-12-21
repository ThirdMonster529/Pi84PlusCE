"""Cross-language appearance record, dashboard forms and serial round trips."""
import ctypes
import subprocess
import tempfile
import unittest
from pathlib import Path
from pi84 import appearance as a, protocol as p
from pi84.dashboard import appearance_page
from test_ota_v031 import PTY

ROOT=Path(__file__).resolve().parents[1]

def fields(i=0,title="Sunrise",preset=0):
    return {"slot":str(i),"name":title,"activate":"1",
            **{f"c{j}":a.hexcolor(c) for j,c in enumerate(a.PRESETS[preset])}}

class AppearanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        so=Path(cls.tmp.name)/"look.so"
        src=ROOT/"calculator/src";mock=ROOT/"tests/mocks"
        subprocess.run(["cc","-shared","-fPIC","-Wall","-Werror","-I",str(src),"-I",str(mock),
                        "-o",str(so),str(src/"look.c"),str(src/"ui.c"),str(mock/"fileioc.c")],check=True)
        cls.lib=ctypes.CDLL(str(so))
        cls.lib.look_decode.argtypes=[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_uint16]
        cls.lib.look_decode.restype=ctypes.c_bool
        cls.lib.look_save.argtypes=[ctypes.c_void_p];cls.lib.look_save.restype=ctypes.c_bool
        cls.lib.look_load.argtypes=[ctypes.c_void_p]
        cls.lib.look_encode.argtypes=[ctypes.c_void_p,ctypes.c_void_p]
        cls.lib.theme_save.argtypes=[ctypes.c_uint8];cls.lib.theme_save.restype=ctypes.c_bool
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def setUp(self):self.lib.mock_reset()
    def c_roundtrip(self,raw):
        record=ctypes.create_string_buffer(143)
        self.assertTrue(self.lib.look_decode(record,raw,len(raw)))
        self.assertTrue(self.lib.look_save(record))
        self.lib.look_load(record)
        encoded=ctypes.create_string_buffer(a.SIZE)
        self.lib.look_encode(record,encoded)
        self.assertEqual(encoded.raw,raw)
    def test_preset_palettes_match_calculator_and_are_readable(self):
        table=(((ctypes.c_uint8*3)*13)*12).in_dll(self.lib,"theme_rgb")
        self.assertEqual(len(a.PRESETS),12)
        for i,colors in enumerate(a.PRESETS):
            self.assertEqual(tuple(tuple(table[i][j]) for j in a.INDICES),colors)
            self.assertTrue(a.readable(colors))
    def test_presets_and_customs_persist(self):
        self.assertEqual(len(a.PRESETS),12)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)
            for i in range(4):
                raw=a.update(path,"theme_save",fields(i,f"Theme {i}",i))
                self.c_roundtrip(raw)
            raw=a.update(path,"appearance",{"active":"15","v0":"0","v1":"2","v2":"2","v3":"1","v4":"0","v5":"0"})
            self.c_roundtrip(raw)
            self.assertEqual(a.name(raw,15),"Theme 3")
            self.assertEqual(raw[5:11],bytes((0,2,2,1,0,0)))
            raw=a.update(path,"theme_delete",{"slot":"3","confirm":"1"})
            self.c_roundtrip(raw)
            self.assertEqual(raw[4],0)
            self.assertEqual(a.name(raw,15),"")
    def test_migration_preserves_old_appvar(self):
        self.assertTrue(self.lib.theme_save(4))
        l=ctypes.create_string_buffer(143)
        self.lib.look_load(l)
        self.assertEqual(l.raw[:7],bytes((4,1,1,0,0,1,1)))
        self.c_roundtrip(a.default())
        self.assertEqual(self.lib.theme_load(),4)
    def test_reject_bad_records_both_languages(self):
        out=ctypes.create_string_buffer(143)
        variants=[a.default()[:-1],bytes(a.SIZE)]
        for i,value in ((4,16),(5,3),(4,12),(10,2)):
            b=bytearray(a.default());b[i]=value;variants.append(a.seal(b))
        for bad in variants:
            with self.assertRaises(ValueError):a.validate(bad)
            self.assertFalse(self.lib.look_decode(out,bad,len(bad)))
    def test_bad_color_or_name_does_not_replace(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d);initial=a.update(path,"theme_save",fields())
            for bad in ({"c3":"#101319"},{"name":"<script>bad</script>"},{"c0":"red"}):
                with self.assertRaises(ValueError):
                    a.update(path,"theme_save",{**fields(),**bad})
                self.assertEqual(a.load(path),initial)
            content=appearance_page(path,"csrf")
            self.assertIn('type="color"',content)
            self.assertIn("Ocean blue",content)
            self.assertIn("Sunrise",content)
    def test_serial_sync_and_invalid_upload(self):
        with tempfile.TemporaryDirectory() as d,PTY(d) as link:
            self.assertEqual(link.receive(p.FEATURES,0).payload,b"\x7f")
            link.send(p.LOOK_GET,1);link.receive(p.ERROR,1)
            link.send(p.LOOK_SET,2,a.default());link.receive(p.DONE,2)
            raw=a.update(Path(d),"theme_save",fields())
            link.send(p.LOOK_GET,3)
            self.assertEqual(link.receive(p.LOOK_STATE,3).payload,raw)
            link.receive(p.DONE,3)
            link.send(p.LOOK_SET,4,b"bad");link.receive(p.ERROR,4)
            self.assertEqual(a.load(Path(d)),raw)
