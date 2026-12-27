"""Host regression tests for the calculator's offline documentation layout."""
import ctypes
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from datetime import date
from pi84 import __version__
from pi84.release_format import version_number

ROOT=Path(__file__).resolve().parents[1]

class GuideTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        so=Path(cls.temp.name)/"guide.so"
        src=ROOT/"calculator/src"
        subprocess.run(["cc","-shared","-fPIC","-Wall","-Werror","-I",str(src),
                        "-o",str(so),str(src/"guide.c"),str(src/"text.c")],check=True)
        cls.lib=ctypes.CDLL(str(so))
        cls.lib.guide_count.restype=ctypes.c_uint8
        for name in ("guide_title","guide_body"):
            f=getattr(cls.lib,name);f.argtypes=[ctypes.c_uint8];f.restype=ctypes.c_char_p
        cls.Width=ctypes.CFUNCTYPE(ctypes.c_uint16,ctypes.c_char)
        for name in ("document_lines","document_max_scroll"):
            f=getattr(cls.lib,name);f.argtypes=[ctypes.c_char_p,cls.Width];f.restype=ctypes.c_uint16
        cls.lib.document_move.argtypes=[ctypes.c_uint16,ctypes.c_int,ctypes.c_uint16]
        cls.lib.document_move.restype=ctypes.c_uint16
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def test_all_topics_have_readable_bounded_documents(self):
        width=self.Width(lambda c:8) # conservative fixed-width glyphs
        self.assertEqual(self.lib.guide_count(),35)
        titles=set()
        for i in range(self.lib.guide_count()):
            title=self.lib.guide_title(i).decode()
            body=self.lib.guide_body(i)
            self.assertNotIn(title,titles);titles.add(title)
            self.assertTrue(body.decode("ascii"))
            lines=self.lib.document_lines(body,width)
            self.assertGreater(lines,0)
            self.assertEqual(self.lib.document_max_scroll(body,width),max(0,lines-12))
            self.assertLessEqual(len(title)*8,248)
        self.assertIn("Music Remote",titles)
        self.assertEqual(self.lib.guide_body(255),self.lib.guide_body(0))
    def test_scroll_long_notes_no_negative_or_overrun(self):
        width=self.Width(lambda c:8)
        notes=json.loads((ROOT/"calculator/release_notes.json").read_text())
        body="\n\n".join("- "+c for c in notes["changes"]).encode("ascii")
        # A small OTA-only release may fit on one screen. Test its real
        # layout, then use a genuinely long fixture for scroll saturation.
        actual=self.lib.document_max_scroll(body,width)
        self.assertEqual(actual,max(0,self.lib.document_lines(body,width)-12))
        self.assertEqual(self.lib.document_move(0,-1,actual),0)
        body=(b"Release note: scroll through each long paragraph and stop at the end.\n\n"*20)
        maximum=self.lib.document_max_scroll(body,width)
        self.assertGreater(maximum,0)
        self.assertEqual(self.lib.document_move(0,-1,maximum),0)
        cur=0
        for _ in range(maximum+10):cur=self.lib.document_move(cur,1,maximum)
        self.assertEqual(cur,maximum)
        self.assertEqual(self.lib.document_move(65535,1,maximum),maximum)
        for _ in range(maximum+10):cur=self.lib.document_move(cur,-1,maximum)
        self.assertEqual(cur,0)
    def test_release_metadata_matches_running_version_and_generated_header(self):
        notes=json.loads((ROOT/"calculator/release_notes.json").read_text())
        self.assertEqual(notes["version"],__version__)
        self.assertLess(version_number(notes["previous"]),version_number(__version__))
        self.assertEqual(date.fromisoformat(notes["date"]).isoformat(),notes["date"])
        header=(ROOT/"calculator/src/release_notes.h").read_text()
        self.assertIn('#define PI84_RELEASE_DATE '+json.dumps(notes["date"]),header)
        self.assertIn('#define PI84_PREVIOUS_VERSION '+json.dumps(notes["previous"]),header)
        expected=json.dumps("\n\n".join("- "+c for c in notes["changes"]))
        self.assertIn('#define PI84_RELEASE_CHANGES '+expected,header)
        version_header=(ROOT/"calculator/src/version.h").read_text()
        self.assertIn('#define PI84_VERSION_STR "'+__version__+'"',version_header)
        # Every release must keep the two actual menu entries and their actions.
        # Requiring literal feature names in release-note prose would reject
        # unrelated updates even though both screens remain available.
        main=(ROOT/"calculator/src/main.c").read_text()
        for label,action in (("User guide","MENU_GUIDE"),("Latest update","MENU_LATEST")):
            self.assertIn('"'+label+'"',main)
            self.assertIn("case "+action+":",main)

if __name__=="__main__":unittest.main()
