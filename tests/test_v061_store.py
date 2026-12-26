"""App transport and progress regression tests; no network or production keys."""
import base64
import hashlib
import json
import struct
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from pi84 import community as c,protocol as p

class StoreTests(unittest.TestCase):
    def test_actual_transfer_bytes_and_truncation(self):
        class Response:
            status_code=200
            headers={"Content-Length":"5"}
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def iter_content(self,*a):yield b"ab";yield b"cde"
        events=[]
        with patch("requests.get",return_value=Response()) as get:
            raw,_=c.fetch_bytes("https://example.invalid/app",8,c.PACKAGE_RECEIVE,lambda *x:events.append(x))
            self.assertEqual(raw,b"abcde")
            self.assertFalse(get.call_args.kwargs["allow_redirects"])
            self.assertEqual(events[-1][:3],(c.PACKAGE_RECEIVE,5,5))
            self.assertGreater(events[-1][3],0)
            Response.headers={"Content-Length":"6"}
            with self.assertRaises(ValueError):c.fetch_bytes("https://example.invalid/app",8,c.PACKAGE_RECEIVE)
    def test_signed_refetch_rejects_tampering(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);priv=root/"priv.pem";pub=root/"community-public.pem"
            subprocess.run(["openssl","genpkey","-algorithm","ED25519","-out",str(priv)],check=True)
            subprocess.run(["openssl","pkey","-in",str(priv),"-pubout","-out",str(pub)],check=True)
            (root/"community-catalog.json").write_text('{"url":"https://example.invalid"}')
            item=dict(c.CATALOG[0],id="new-game")
            raw=c.encode(item);(root/"app").write_bytes(raw)
            subprocess.run(["openssl","pkeyutl","-sign","-inkey",str(priv),"-rawin","-in",str(root/"app"),"-out",str(root/"sig")],check=True)
            sig=(root/"sig").read_bytes();enc=base64.b64encode(sig).decode()
            row={"package":item,"raw":raw.decode(),"signature":enc}
            store=c.Store(root)
            with patch.object(c,"remote_catalog",return_value=[row]):store.refresh()
            self.assertIn("new-game",store.catalog)
            headers={"X-Pi84-SHA256":hashlib.sha256(raw).hexdigest(),"X-Pi84-Signature":enc}
            with patch.object(c,"fetch_bytes",return_value=(raw,headers)) as fetch:
                self.assertEqual(store.download(item),(item,True))
                self.assertIn("/api/apps/new-game/package?version=1",fetch.call_args.args[0])
            with patch.object(c,"fetch_bytes",return_value=(raw+b" ",headers)):
                with self.assertRaises(ValueError):store.download(item)
            with patch.object(c,"fetch_bytes",return_value=(raw,{**headers,"X-Pi84-Signature":"bad"})):
                with self.assertRaises(ValueError):store.download(item)
            with patch.object(c,"fetch_bytes",side_effect=OSError("offline")):
                with self.assertRaises(OSError):store.download(item)
            self.assertFalse(store.installed())
    def test_official_public_key_matches_deployed_worker(self):
        import tomllib
        repo=Path(__file__).resolve().parents[1]
        config=tomllib.loads((repo/"appstore"/"wrangler.toml").read_text())
        self.assertEqual(c.OFFICIAL_COMMUNITY_KEY,config["vars"]["APP_PUBLIC_KEY_BASE64"])
        self.assertEqual(len(base64.b64decode(c.OFFICIAL_COMMUNITY_KEY,validate=True)),32)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/"community-catalog.json").write_text(json.dumps({"url":c.DEFAULT_CATALOG}))
            self.assertIn(b"BEGIN PUBLIC KEY",c.verification_key(root))
    def test_real_signed_alien_escape_with_builtin_key(self):
        # Exact public catalog bytes and owner's detached signature (Dec 26).
        raw=b'{"author":"Pi84","board":["##########","#S..*..*.#","#.####.#.#","#..#..#..#","#.##.#.*.#","#*..#..*.#","#..#..G..#","##########"],"description":"Escape the alien ship by collecting 5 energy crystals before reaching the exit","icon":["00000000","00111000","00111000","00000000","00000000","00111000","00111000","00000000"],"id":"alien-escape","name":"Alien Escape","sdk":1,"version":1}'
        signature="D5OdnmSkkB2KCuVwP5qmbYvK/a/1VUGXMrXK/sA+L22gXd4WdHb+AlS9cJ26ECQR+1otemYIG78u4DCgynCbBQ=="
        item=c.decode(raw)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/"community-catalog.json").write_text(json.dumps({"url":c.DEFAULT_CATALOG}))
            self.assertFalse((root/"community-public.pem").exists())
            key=c.verification_key(root)
            self.assertEqual(c.verify_community(raw,base64.b64decode(signature),key),item)
            store=c.Store(root)
            row={"package":item,"raw":raw.decode(),"signature":signature}
            with patch.object(c,"remote_catalog",return_value=[row]):store.refresh(force=True)
            self.assertEqual(store.catalog["alien-escape"],item)
            headers={"X-Pi84-SHA256":hashlib.sha256(raw).hexdigest(),"X-Pi84-Signature":signature}
            with patch.object(c,"fetch_bytes",return_value=(raw,headers)):
                self.assertEqual(store.download(item),(item,True))
            with self.assertRaises(ValueError):
                c.verify_community(raw.replace(b"Alien Escape",b"Alien Attack"),base64.b64decode(signature),key)
    def test_official_key_only_for_official_origin_and_strict_type(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);priv=root/"priv.pem";pub=root/"pub.pem"
            subprocess.run(["openssl","genpkey","-algorithm","ED25519","-out",str(priv)],check=True)
            subprocess.run(["openssl","pkey","-in",str(priv),"-pubout","-out",str(pub)],check=True)
            der=subprocess.check_output(["openssl","pkey","-pubin","-in",str(pub),"-outform","DER"])
            public=base64.b64encode(der[-32:]).decode()
            raw=c.encode(c.CATALOG[0]);(root/"app").write_bytes(raw)
            subprocess.run(["openssl","pkeyutl","-sign","-inkey",str(priv),"-rawin","-in",str(root/"app"),"-out",str(root/"sig")],check=True)
            sig=(root/"sig").read_bytes()
            config=root/"community-catalog.json"
            config.write_text(json.dumps({"url":c.DEFAULT_CATALOG}))
            with patch.object(c,"OFFICIAL_COMMUNITY_KEY",public):
                self.assertEqual(c.verify_community(raw,sig,c.verification_key(root)),c.CATALOG[0])
                config.write_text('{"url":"https://example.invalid"}')
                with self.assertRaises(ValueError):c.verification_key(root)
            with self.assertRaises(ValueError):c.verify_community(raw,sig,priv.read_bytes())
            bad=c.ED25519_SPKI_PREFIX[:-3]+b"\x6e"+c.ED25519_SPKI_PREFIX[-2:]+der[-32:]
            bad_pem=b"-----BEGIN PUBLIC KEY-----\n"+base64.b64encode(bad)+b"\n-----END PUBLIC KEY-----\n"
            with self.assertRaises(ValueError):c.verify_community(raw,sig,bad_pem)
    def test_local_install_emits_real_stages_minimum_time_and_never_counts_download(self):
        class Session:
            reported_slot=(0,0x601)
            def __init__(self,d):
                self.cfg=type("Cfg",(),{"path":Path(d)/"config.json"})()
                self.frames=[];self.app_rows={1:c.CATALOG[0]}
            def emit(self,k,r,payload,cancel):self.frames.append((k,r,payload))
        with tempfile.TemporaryDirectory() as d:
            session=Session(d);cancel=threading.Event();start=time.monotonic()
            with patch.object(c.Store,"record_download") as count:
                c.action(session,p.Frame(p.TOOL_ACTION,4),cancel,c.INSTALL,struct.pack("<I",1))
                count.assert_not_called()
            self.assertGreaterEqual(time.monotonic()-start,.99)
            phases=[struct.unpack("<BIII",v) for k,r,v in session.frames if k==p.APP_PROGRESS]
            self.assertEqual(phases,[(c.LOCAL,0,0,0),(c.INSTALL_DISK,0,0,0),(c.COMPLETE,0,0,0)])
            self.assertIn("star-courier",session.community.installed())
    def test_package_config_is_root_owner_controlled(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);config=root/"community-catalog.json";config.write_text('{"url":"http://untrusted"}')
            with self.assertRaises(ValueError):c.endpoint(root)
            config.write_text('{"url":"https://example.invalid"}');config.chmod(0o666)
            with self.assertRaises(ValueError):c.endpoint(root)

if __name__=="__main__":unittest.main()
