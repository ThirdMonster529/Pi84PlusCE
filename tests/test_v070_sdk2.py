"""Virtual device and trust tests; no real phone, provider, or production key."""
import base64
import json
import shutil
import struct
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from pi84 import sdk2, community as c, official_apps as o, app_broker, phone_format, protocol as p

def example(**changes):
    app={"id":"test-notes","name":"Notes","version":1,"description":"Private notes","author":"Dev","publisher":"test-publisher","sdk":2,
         "icon":["00000000"]*8,"allocation":sdk2.DEFAULT_BYTES,"permissions":["private-data"],"pages":[{"id":"home","title":"Home","body":"A note.","actions":[{"label":"Write","op":"save","arg":"note"},{"label":"Read","op":"load","arg":"note"}]}],"assets":{}}
    app.update(changes);return app

class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.private=self.root/"test-key.pem";self.public=self.root/"community-public.pem"
        subprocess.run(["openssl","genpkey","-algorithm","ED25519","-out",str(self.private)],check=True)
        subprocess.run(["openssl","pkey","-in",str(self.private),"-pubout","-out",str(self.public)],check=True)
        self.repo=sdk2.Repository(self.root)
    def sign(self,raw):
        path=self.root/"source";path.write_bytes(raw);sig=self.root/"sig"
        subprocess.run(["openssl","pkeyutl","-sign","-inkey",str(self.private),"-rawin","-in",str(path),"-out",str(sig)],check=True)
        return sig.read_bytes()
    def install(self,app,**kw):
        raw=sdk2.encode(app);return self.repo.install(raw,self.sign(raw),**kw)
    def test_invalid_permissions_operations_and_ids(self):
        for changes in ({"id":"official-messages"},{"id":"dev-other"},{"publisher":"pi84-official"},{"permissions":["shell"]},{"permissions":[]},{"allocation":True},{"allocation":4_999_999},{"allocation":10_000_001},{"assets":{"../escape":"x"}}):
            with self.subTest(changes=changes),self.assertRaises(ValueError):sdk2.encode(example(**changes))
        for op in ("shell","open","http","exec","bluetooth","firmware"):
            app=example();app["pages"][0]["actions"][0]["op"]=op
            with self.assertRaises(ValueError):sdk2.encode(app)
    def test_standard_size_and_signed_large_exception(self):
        app=example(assets={"big":"x"*5_000_000})
        with self.assertRaises(ValueError):sdk2.encode(app)
        app["allocation"]=6_000_000;raw=sdk2.encode(app)
        self.assertGreater(len(raw),5_000_000)
        sig=self.sign(raw)
        with self.assertRaises(ValueError):self.repo.install(raw,sig,key=self.public.read_bytes(),allow_permissions=True)
        with patch("pi84.sdk2.shutil.disk_usage",return_value=shutil._ntuple_diskusage(8_000_000_000,2_000_000_000,6_000_000_000)):
            self.repo.install(raw,sig,allow_permissions=True)
            row=self.repo.list()["test-notes"];self.assertEqual(self.repo.load(row),app)
    def test_reserve_and_no_fixed_count(self):
        with patch("pi84.sdk2.shutil.disk_usage",return_value=shutil._ntuple_diskusage(8_000_000_000,7_500_000_000,500_000_000)):
            with self.assertRaises(ValueError):self.install(example(),allow_permissions=True)
        store=c.Store(self.root)
        for i in range(70):store.install(dict(c.CATALOG[0],id=f"game-{i}"))
        self.assertEqual(len(store.installed()),70)
    def test_update_preserves_state_and_failed_write(self):
        self.install(example(),allow_permissions=True)
        row=self.repo.list()["test-notes"];self.repo.save(row["data_id"],"note","keep me")
        with patch("pi84.sdk2.replace_synced",side_effect=OSError("simulated disk failure")):
            with self.assertRaises(OSError):self.install(example(version=2),allow_permissions=True)
        self.assertEqual(self.repo.load(row)["version"],1)
        self.install(example(version=2),allow_permissions=True);new=self.repo.list()["test-notes"]
        self.assertEqual(new["data_id"],row["data_id"]);self.assertEqual(self.repo.state(new["data_id"])[1]["note"],"keep me")
        with self.assertRaises(ValueError):self.install(example(version=1),allow_permissions=True)
        with self.assertRaises(ValueError):self.install(example(version=3,publisher="other-publisher"),allow_permissions=True)
        self.repo.remove(new);self.install(example(version=3),allow_permissions=True)
        self.assertEqual(self.repo.state(new["data_id"])[1]["note"],"keep me")
        self.repo.remove(self.repo.list()["test-notes"],keep_data=False)
        self.assertEqual(self.repo.state(new["data_id"])[1],{})
    def test_signed_permissions_and_tampering(self):
        with self.assertRaises(ValueError):self.install(example())
        self.install(example(),allow_permissions=True)
        with self.assertRaises(ValueError):self.install(example(version=2,permissions=["private-data","weather"]))
        row=self.repo.list()["test-notes"]
        path=self.repo._path("community","test-notes")
        path.write_bytes(path.read_bytes().replace(b"A note.",b"B note."))
        with self.assertRaises(ValueError):self.repo.load(row)
        raw=sdk2.encode(example(version=3));sig=self.sign(raw)
        with self.assertRaises(ValueError):self.repo.install(raw+b" ",sig,allow_permissions=True)
    def test_dev_separate_and_reject_relabel(self):
        raw=sdk2.encode(example());sig=self.sign(raw)
        self.repo.install(raw,sig,allow_permissions=True)
        key=self.public.read_bytes();developer=self.repo.install(raw,sig,key=key,allow_permissions=True)
        rows=self.repo.list()
        self.assertEqual(len(rows),2);self.assertNotEqual(rows[developer]["data_id"],rows["test-notes"]["data_id"])
        self.repo.save(rows[developer]["data_id"],"note","local")
        self.assertEqual(self.repo.state(rows["test-notes"]["data_id"])[1],{})
        source=self.repo._path("developer",developer);dest=self.repo._path("community","test-notes")
        dest.write_bytes(source.read_bytes())
        with self.assertRaises(ValueError):self.repo.load(rows["test-notes"])
        with self.assertRaises(ValueError):sdk2.validate_summary(sdk2.summary(example(id="official-weather")))
    def test_screen_and_wire(self):
        self.install(example(),allow_permissions=True)
        row=self.repo.list()["test-notes"]
        game=sdk2.Screen(self.repo.load(row),self.repo,row["data_id"])
        game.select(0);self.assertTrue(game.view()[3]);game.input("Hello");self.assertIn("Saved",game.view()[1]);game.select(0)
        game.select(1);self.assertEqual(game.view()[1],"Hello")
        class Session:
            reported_slot=(0,0x700)
            app_game=game
            def __init__(self):self.frames=[]
            def emit(self,*a):self.frames.append(a)
        session=Session();c.render_screen(session,p.Frame(p.TOOL_ACTION,2),threading.Event())
        self.assertEqual(session.frames[0][2],b"\x02\x00")
        self.assertIn(b"Hello",session.frames[-1][2])
    def test_real_phone_confirmation_and_no_duplicate(self):
        item=next(x for x in o.ITEMS if x["id"]=="official-messages")
        app=o.Official(item,self.root,self.repo)
        self.assertIn("BENV",phone_format.bmessage("+15551234567","Hello").decode())
        app.select(2);app.input("+15551234567");app.input("Hello")
        with patch.object(o,"phone",return_value=True) as call:
            call.assert_not_called();app.select(0);call.assert_called_once()
        self.assertIn("not confirmed",app.view()[1])
        self.assertEqual(self.repo.state("official-messages")[1]["sent"][0]["text"],"Hello")
        app.select(0);app.select(2);app.input("+15551234567");app.input("Hello")
        with patch.object(o,"phone",side_effect=ValueError("transfer failed")) as call:
            with self.assertRaises(ValueError):app.select(0)
            call.assert_called_once()
        self.assertEqual(len(self.repo.state("official-messages")[1]["sent"]),1)
    def test_fixed_network_broker(self):
        with patch.object(app_broker,"get_json",return_value={"pages":[{"title":"Example","excerpt":"<b>Text</b>"}]}) as get:
            self.assertEqual(app_broker.query("wikipedia","https://127.0.0.1"),"Example: Text")
            self.assertEqual(get.call_args.args[0],"https://en.wikipedia.org/w/rest.php/v1/search/page")
        with self.assertRaises(ValueError):app_broker.query("http","https://127.0.0.1")
    def test_official_store_local_only(self):
        store=c.Store(self.root);item=next(x for x in o.ITEMS if x["id"]=="official-weather")
        self.assertFalse(store.install_v2(item));self.assertEqual(store.official_installed()[item["id"]],item)
        with self.assertRaises(ValueError):store.set_official(dict(item,name="Fake"),True)

if __name__=="__main__":unittest.main()
