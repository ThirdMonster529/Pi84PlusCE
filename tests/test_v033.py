"""Ordering/migration, USB move previews and calculator theme/scroll regressions."""
import ctypes
import sqlite3
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from pi84.history import History, LIST_SIZE
from pi84 import protocol as p
from test_ota_v031 import PTY

ROOT=Path(__file__).resolve().parents[1]

def ids(store):
    result=[];page=0
    while True:
        rows,more=store.list(page)
        result.extend(row[0] for row in rows)
        if not more:return result
        page+=1

class OrderingTests(unittest.TestCase):
    def test_migrate_existing_db_and_recover_old_runtime_inserts(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"old.sqlite"
            with sqlite3.connect(path) as db:
                db.execute("CREATE TABLE chats (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, updated REAL NOT NULL)")
                db.executemany("INSERT INTO chats(title,updated) VALUES(?,?)", [("one",5),("two",10),("three",10)])
            h=History(path)
            self.assertEqual(ids(h),[3,2,1])
            h.move(1,0,True)
            with sqlite3.connect(path) as db:
                db.execute("INSERT INTO chats(title,updated) VALUES('rollback-created',11)")
            self.assertEqual(ids(History(path)),[4,1,3,2])
            self.assertEqual(History(path).title(1),"one")

    def test_preview_commit_cancel_and_cross_page(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"db";h=History(path)
            for i in range(15):
                cid=h.new();h.rename(cid,f"Conversation {i}");h.append(cid,"prompt","reply",b"image")
            original=ids(h);moved=original[0]
            current=h.current()
            for i in range(1,len(original)):
                rows,more=h.move(moved,i)
                self.assertEqual(rows[i%LIST_SIZE][0],moved)
                self.assertEqual(more,((i//LIST_SIZE)+1)*LIST_SIZE<len(original))
                self.assertEqual(ids(h),original) # preview/cancel leaves storage unchanged
            expected=original[1:]+[moved]
            h.move(moved,14,True)
            self.assertEqual(ids(History(path)),expected)
            self.assertEqual(h.current(),current)
            self.assertEqual(len(h.page(moved,0)[0]),2)
            # Moving back across pages, rename, opening, replying and deleting
            # must not silently reorder the remaining items.
            h.move(moved,0,True);self.assertEqual(ids(h),original)
            h.select(original[-1]);h.append(original[-1],"again","ok")
            h.rename(original[-1],"New conversation")
            h.append(original[-1],"not a title","ok")
            self.assertEqual(h.title(original[-1]),"New conversation")
            self.assertEqual(ids(h),original)
            h.delete(original[3]);new=h.new()
            self.assertEqual(ids(h),[new]+[x for x in original if x!=original[3]])
            for bad in (-1, len(original), 0xffffffff):
                with self.assertRaises(ValueError):h.move(moved,bad,True)
            with self.assertRaises(ValueError):h.move(0xffffffff,0,True)

    def test_move_and_rename_real_serial_frames(self):
        with tempfile.TemporaryDirectory() as d,PTY(d) as link:
            self.assertEqual(link.receive(p.FEATURES,0).payload,b"\x01")
            link.send(p.CHAT_CURRENT,1);link.receive(p.DONE,1)
            h=link.session.store
            for i in range(12):h.new()
            original=ids(h);cid=original[0]
            def move(rid,index,commit):
                link.send(p.CHAT_MOVE,rid,struct.pack("<IIB",cid,index,commit))
                frame=link.receive(p.LIST_BEGIN,rid)
                page,more=struct.unpack("<HB",frame.payload)
                self.assertEqual(page,index//LIST_SIZE)
                rows=[struct.unpack_from("<I",link.receive(p.LIST_ROW,rid).payload)[0]
                      for _ in range(min(LIST_SIZE,len(original)-page*LIST_SIZE))]
                link.receive(p.DONE,rid)
                self.assertEqual(rows[index%LIST_SIZE],cid)
                return rows
            move(2,6,0);self.assertEqual(ids(h),original)
            move(3,12,0);self.assertEqual(ids(h),original)
            move(4,9,1);expected=original[1:10]+[cid]+original[10:]
            self.assertEqual(ids(h),expected)
            link.send(p.CHAT_RENAME,5,struct.pack("<I",cid)+b"Named by ALPHA")
            link.receive(p.DONE,5)
            self.assertEqual(h.title(cid),"Named by ALPHA")
            self.assertEqual(ids(h),expected)
            for rid,raw in enumerate([b"",struct.pack("<IIB",cid,0,2),struct.pack("<IIB",cid,999,1)],6):
                link.send(p.CHAT_MOVE,rid,raw);link.receive(p.ERROR,rid)
            self.assertEqual(ids(h),expected)

class Bar(ctypes.Structure):
    _fields_=[("offset",ctypes.c_uint16),("length",ctypes.c_uint16)]

class ThemeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        so=Path(cls.temp.name)/"ui.so"
        src=ROOT/"calculator/src";mock=ROOT/"tests/mocks"
        subprocess.run(["cc","-shared","-fPIC","-Wall","-Werror","-I",str(src),"-I",str(mock),"-o",str(so),
                        str(src/"ui.c"),str(mock/"fileioc.c")],check=True)
        cls.lib=ctypes.CDLL(str(so))
        cls.lib.theme_load.restype=ctypes.c_uint8
        cls.lib.theme_save.argtypes=[ctypes.c_uint8];cls.lib.theme_save.restype=ctypes.c_bool
        cls.lib.scrollbar_geometry.argtypes=[ctypes.c_uint16,ctypes.c_uint32,ctypes.c_uint32,ctypes.c_uint32]
        cls.lib.scrollbar_geometry.restype=Bar
        cls.lib.ti_Open.argtypes=[ctypes.c_char_p,ctypes.c_char_p];cls.lib.ti_Open.restype=ctypes.c_uint8
        cls.lib.ti_Write.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_size_t,ctypes.c_uint8]
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def setUp(self):self.lib.mock_reset()
    def test_themes_archive_and_readback(self):
        self.assertEqual(self.lib.theme_load(),0)
        for i in range(6):
            self.assertTrue(self.lib.theme_save(i))
            self.assertEqual(self.lib.theme_load(),i)
            f=self.lib.ti_Open(b"P84THEME",b"r")
            self.assertTrue(self.lib.ti_IsArchived(f));self.lib.ti_Close(f)
        self.assertFalse(self.lib.theme_save(255))
        self.assertEqual(self.lib.theme_load(),5)
        self.lib.mock_fail_archive(True)
        self.assertFalse(self.lib.theme_save(2))
        # Still readable in RAM, but persistence failure is reported.
        self.assertEqual(self.lib.theme_load(),2)
    def test_corrupt_or_unknown_theme_falls_back(self):
        for raw in [b"",b"P84T\x06\xf9",b"P84T\x02\x02",b"P84X\x01\xfe",b"P84T\x01\xfeextra"]:
            f=self.lib.ti_Open(b"P84THEME",b"w")
            self.lib.ti_Write(raw,1,len(raw),f);self.lib.ti_Close(f)
            self.assertEqual(self.lib.theme_load(),0)
    def test_scrollbar_clamps_and_tracks_content(self):
        for track,total,visible in [(165,12,6),(178,2000,184),(178,24000,184),(178,0,184),(178,20,184),(6,100,5)]:
            maximum=max(0,total-visible)
            offsets=[]
            for pos in [0,maximum//2,maximum,maximum+100]:
                b=self.lib.scrollbar_geometry(track,total,visible,pos)
                self.assertTrue(0<=b.offset<=track-b.length)
                self.assertTrue(0<b.length<=track)
                offsets.append(b.offset)
            self.assertEqual(offsets,sorted(offsets))
            last=self.lib.scrollbar_geometry(track,total,visible,maximum)
            self.assertEqual(last.offset+last.length,track)

if __name__=="__main__":unittest.main()
