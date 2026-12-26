"""Isolated, harmless OTA security fixtures using real ephemeral Ed25519 keys.
No GitHub, production secrets, physical calculator, device files or network.
"""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"pi/bootstrap"))
sys.path.insert(0,str(ROOT/"tools"))
import ota
import configure
import manual_ota
import release_format as fmt
import verify_release_artifact as artifact


class Security(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys=tempfile.TemporaryDirectory()
        root=Path(cls.keys.name)
        cls.private=root/"private.pem";cls.other_private=root/"other-private.pem"
        for key in (cls.private,cls.other_private):
            subprocess.run(["openssl","genpkey","-algorithm","ED25519","-out",str(key)],check=True,capture_output=True)
        cls.public=root/"public.pem"
        subprocess.run(["openssl","pkey","-in",str(cls.private),"-pubout","-out",str(cls.public)],check=True,capture_output=True)
        cls.other_public=subprocess.check_output(["openssl","pkey","-in",str(cls.other_private),"-pubout"])
    @classmethod
    def tearDownClass(cls):cls.keys.cleanup()

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.releases=self.root/"releases";self.releases.mkdir()
        self.old=self.releases/"0.4.6";self.old.mkdir();(self.old/"VERSION").write_text("0.4.6")
        self.current=self.root/"current";self.current.symlink_to(self.old)
        self.failed=self.root/"failed.json"
        self.new=self.releases/"0.4.7"
        self.calls=[]
        self.assets={}
        self.make_release()
    def tearDown(self):self.tmp.cleanup()

    def make_release(self,version="0.4.7",key=None,extra=None,main=None):
        # This is intentionally NOT a flashable release. The .8xp files are
        # prior checked-in binaries used as format fixtures; Python modules are
        # inert dummy data and the self-test is intentionally offline.
        data=io.BytesIO()
        files={name:b"# inert format fixture\n" for name in fmt.REQUIRED}
        files["VERSION"]=version.encode()+b"\n"
        files["pi84/__main__.py"]=main or b"import sys\nassert sys.argv[1:]==['--self-test']\n"
        for name in ("P84A.8xp","P84B.8xp"):files["calculator/"+name]=(ROOT/"release"/name).read_bytes()
        with tarfile.open(fileobj=data,mode="w:gz") as tar:
            for name,content in files.items():
                info=tarfile.TarInfo(name);info.size=len(content);tar.addfile(info,io.BytesIO(content))
            if extra:
                for info,content in extra:tar.addfile(info,io.BytesIO(content))
        raw=data.getvalue()
        manifest=json.dumps({"format":1,"version":version,"asset":fmt.ASSET,"size":len(raw),
                             "sha256":hashlib.sha256(raw).hexdigest()},sort_keys=True).encode()
        self.assets={fmt.MANIFEST:manifest,fmt.ASSET:raw}
        self.sign(key=key)

    def sign(self,key=None):
        m=self.root/"manifest-fixture";m.write_bytes(self.assets[fmt.MANIFEST])
        self.assets[fmt.SIGNATURE]=subprocess.check_output(["openssl","pkeyutl","-sign","-rawin","-inkey",str(key or self.private),"-in",str(m)])

    def download(self,url,maximum,deadline):
        name=url.rsplit("/",1)[-1];self.calls.append(name)
        return self.assets[name]

    def stage(self):
        return ota.stage("owner/Pi84",self.public,self.current,self.releases,self.failed,self.download)

    def unchanged(self):
        self.assertEqual(self.current.resolve(),self.old)
        self.assertEqual((self.old/"VERSION").read_text(),"0.4.6")
        self.assertFalse(self.new.exists())
        self.assertEqual([p.name for p in self.releases.iterdir()],["0.4.6"])

    def test_good_signature_exact_bundle_and_reuse(self):
        self.assertEqual(self.stage(),self.new)
        self.assertFalse((self.new/"pi84/__pycache__").exists())
        self.assertEqual(self.stage(),self.new)
        self.assertEqual(self.current.resolve(),self.old)

    def test_missing_signature_does_not_fetch_bundle(self):
        del self.assets[fmt.SIGNATURE]
        with self.assertRaises(KeyError):self.stage()
        self.assertNotIn(fmt.ASSET,self.calls);self.unchanged()

    def test_forged_signature_from_another_key(self):
        self.sign(self.other_private)
        with self.assertRaisesRegex(ValueError,"signature"):self.stage()
        self.assertNotIn(fmt.ASSET,self.calls);self.unchanged()

    def test_wrong_length_signature(self):
        self.assets[fmt.SIGNATURE]=b"invalid"
        with self.assertRaisesRegex(ValueError,"signature"):self.stage()
        self.assertNotIn(fmt.ASSET,self.calls);self.unchanged()

    def test_modified_manifest(self):
        self.assets[fmt.MANIFEST]+=b" "
        with self.assertRaisesRegex(ValueError,"signature"):self.stage()
        self.assertNotIn(fmt.ASSET,self.calls);self.unchanged()

    def test_modified_archive_and_size(self):
        raw=self.assets[fmt.ASSET]
        for changed in (raw[:-1]+bytes([raw[-1]^1]),raw[:-1],raw+b"x"):
            self.assets[fmt.ASSET]=changed
            with self.assertRaisesRegex(ValueError,"hash/size"):self.stage()
            self.unchanged()

    def test_signed_downgrade_and_same_version(self):
        for version in ("0.4.5","0.4.6"):
            self.calls.clear();self.make_release(version=version)
            self.assertIsNone(self.stage());self.assertIn(fmt.SIGNATURE,self.calls)
            self.assertNotIn(fmt.ASSET,self.calls);self.unchanged()

    def test_forged_current_manifest_is_not_reported_current(self):
        self.make_release(version="0.4.6",key=self.other_private)
        with self.assertRaisesRegex(ValueError,"signature"):self.stage()
        self.assertNotIn(fmt.ASSET,self.calls);self.unchanged()

    def test_failed_release_floor(self):
        ota.atomic_json(self.failed,{"version":"0.4.7"})
        self.assertIsNone(self.stage());self.assertNotIn(fmt.ASSET,self.calls);self.unchanged()

    def test_explicit_retry_only_exact_signed_release_once(self):
        retry=self.root/"ota-retry.json"
        ota.atomic_json(self.failed,{"version":"0.4.7"})
        ota.atomic_json(retry,{"version":"0.4.7"})
        self.assertIsNone(self.stage())  # background path cannot consume it
        self.assertTrue(retry.exists())
        self.make_release(key=self.other_private)
        with self.assertRaises(ValueError):
            ota.stage("owner/Pi84",self.public,self.current,self.releases,self.failed,self.download,retry_file=retry)
        self.assertTrue(retry.exists())
        self.make_release()
        self.assertEqual(ota.stage("owner/Pi84",self.public,self.current,self.releases,self.failed,self.download,retry_file=retry),self.new)
        self.assertFalse(retry.exists())
        self.assertEqual(ota.failed_version(self.failed),"0.4.7")
        self.assertIsNone(self.stage())

    def test_retry_never_accepts_lower_than_floor(self):
        retry=self.root/"ota-retry.json"
        ota.atomic_json(self.failed,{"version":"0.4.8"})
        ota.atomic_json(retry,{"version":"0.4.7"})
        self.assertIsNone(ota.stage("owner/Pi84",self.public,self.current,self.releases,self.failed,self.download,retry_file=retry))
        self.assertNotIn(fmt.ASSET,self.calls)
        self.assertEqual(ota.failed_version(self.failed),"0.4.8")

    def test_corrupt_failed_marker_never_clears_rollback_floor(self):
        self.failed.write_text("not valid JSON")
        with self.assertRaises(ValueError):self.stage()
        self.assertNotIn(fmt.ASSET,self.calls);self.unchanged()

    def test_manifest_rejects_duplicate_type_confusion_and_extra_fields(self):
        m=json.loads(self.assets[fmt.MANIFEST])
        for raw in (self.assets[fmt.MANIFEST][:-1]+b', "version":"0.4.7"}',
                    json.dumps({**m,"format":True}).encode(),
                    json.dumps({**m,"format":1.0}).encode(),
                    json.dumps({**m,"size":True}).encode(),
                    json.dumps({**m,"sha256":123}).encode(),
                    json.dumps({**m,"unexpected":1}).encode()):
            with self.subTest(raw=raw),self.assertRaises(ValueError):fmt.read_manifest(raw)

    def test_signed_archive_traversal_links_duplicate_and_fifo(self):
        for name,kind in (("../escape",tarfile.REGTYPE),("pi84/link.py",tarfile.SYMTYPE),
                          ("pi84/link.py",tarfile.LNKTYPE),("pi84/fifo.py",tarfile.FIFOTYPE),
                          ("VERSION",tarfile.REGTYPE),("pi84/__pycache__/x.pyc",tarfile.REGTYPE)):
            info=tarfile.TarInfo(name);info.type=kind;info.linkname="VERSION"
            self.make_release(extra=[(info,b"")])
            with self.subTest(name=name,kind=kind),self.assertRaises(ValueError):self.stage()
            self.unchanged()

    def test_existing_cache_and_extra_file_never_reused(self):
        self.stage()
        cache=self.new/"pi84/__pycache__";cache.mkdir()
        (cache/"inert.pyc").write_bytes(b"not executable")
        with self.assertRaisesRegex(ValueError,"bytecode"):self.stage()
        shutil.rmtree(cache)
        extra=self.new/"pi84/extra.py";extra.write_text("# inert")
        with self.assertRaisesRegex(ValueError,"does not match"):self.stage()
        self.assertTrue(extra.exists());self.assertEqual(self.current.resolve(),self.old)

    def test_existing_stage_symlink_hardlink_and_permissions(self):
        self.stage()
        f=self.new/"pi84/extra.py"
        f.symlink_to(self.old/"VERSION")
        with self.assertRaises(ValueError):self.stage()
        f.unlink();os.link(self.old/"VERSION",f)
        with self.assertRaises(ValueError):self.stage()
        f.unlink()
        (self.new/"VERSION").chmod(0o666)
        with self.assertRaises(ValueError):self.stage()
        self.assertEqual(self.current.resolve(),self.old)

    def test_existing_target_path_symlink_refused(self):
        self.new.symlink_to(self.root/"nonexistent")
        with self.assertRaisesRegex(ValueError,"Unsafe"):self.stage()
        self.assertTrue(self.new.is_symlink());self.assertEqual(self.current.resolve(),self.old)

    def test_selftest_cannot_modify_signed_tree(self):
        self.make_release(main=b"from pathlib import Path\nPath('VERSION').write_text('0.4.7 changed')\n")
        with self.assertRaisesRegex(ValueError,"changed"):self.stage()
        self.unchanged()

    def test_apply_rechecks_staged_files(self):
        self.stage()
        bridge=manual_ota.ManualOTA(self.old,self.root/"bridge")
        token="a"*32
        with patch.object(ota,"load_trust",return_value=("owner/Pi84",self.public.read_bytes())),patch.object(ota,"stage",return_value=self.new),patch.object(ota,"wifi_available",return_value=True):
            ota.atomic_json(bridge.request,{"id":token,"action":"check"})
            self.assertIsNone(bridge.poll());self.assertEqual(ota.read_json(bridge.response)["state"],"ready")
            (self.new/"pi84/__main__.py").write_text("# inert modified source")
            ota.atomic_json(bridge.request,{"id":token,"action":"apply"})
            self.assertIsNone(bridge.poll());self.assertEqual(ota.read_json(bridge.response)["state"],"error")
            self.assertEqual(self.current.resolve(),self.old)

    def test_trust_pin_requires_explicit_local_replacement(self):
        path=self.root/"state";path.mkdir()
        data=self.public.read_bytes()
        configure.configure("owner/Pi84",data,state=path)
        old=ota.load_trust(path/"ota.json",path/"ota-public.pem")
        configure.configure("owner/Pi84",data,state=path)
        self.assertEqual(ota.load_trust(path/"ota.json",path/"ota-public.pem"),old)
        with self.assertRaisesRegex(ValueError,"key differs"):configure.configure("owner/Pi84",self.other_public,state=path)
        with self.assertRaisesRegex(ValueError,"repository differs"):configure.configure("some/fork",data,state=path)
        self.assertEqual(ota.load_trust(path/"ota.json",path/"ota-public.pem"),old)
        configure.configure("owner/Pi84",self.other_public,replace=True,state=path)
        self.assertNotEqual(ota.load_trust(path/"ota.json",path/"ota-public.pem"),old)

    def test_pin_rejects_symlink_writable_and_partial_config(self):
        path=self.root/"state";path.mkdir()
        c=path/"ota.json";p=path/"ota-public.pem"
        self.assertIsNone(ota.load_trust(c,p))
        c.write_text('{"repo":"owner/Pi84"}')
        with self.assertRaises(OSError):ota.load_trust(c,p)
        p.symlink_to(self.public)
        with self.assertRaises(OSError):ota.load_trust(c,p)
        p.unlink();p.write_bytes(self.public.read_bytes());p.chmod(0o666)
        with self.assertRaises(ValueError):ota.load_trust(c,p)
        p.chmod(0o600);c.chmod(0o666)
        with self.assertRaises(ValueError):ota.load_trust(c,p)

    def test_rejects_private_and_non_ed25519_key(self):
        with self.assertRaises(ValueError):ota.canonical_public(self.private.read_bytes())
        ec=self.root/"ec.pem"
        subprocess.run(["openssl","genpkey","-algorithm","EC","-pkeyopt","ec_paramgen_curve:P-256","-out",str(ec)],check=True,capture_output=True)
        data=subprocess.check_output(["openssl","pkey","-in",str(ec),"-pubout"])
        with self.assertRaisesRegex(ValueError,"Ed25519"):ota.canonical_public(data)

    def test_manual_asset_integrity(self):
        # The baseline archive and manual assets are matching v0.4.6 binaries
        # locally; CI rebuilds v0.4.7 before running these same assertions.
        d=self.root/"artifact";shutil.copytree(ROOT/"release",d)
        self.assertIn(artifact.verify(d),("0.4.6","0.4.7","0.4.8","0.5.0","0.5.1","0.5.2","0.5.3","0.6.0","0.6.1","0.6.2"))
        for name in sorted(artifact.MANUAL):
            f=d/name;raw=f.read_bytes()
            f.write_bytes(raw[:-1]+bytes([raw[-1]^1]))
            with self.subTest(name=name),self.assertRaisesRegex(ValueError,"differs"):artifact.verify(d)
            f.write_bytes(raw)


class MockResponse:
    def __init__(self,status,location=None,body=b"ok"):
        self.status_code=status;self.headers={"Location":location} if location else {};self.body=body
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def raise_for_status(self):pass
    def iter_content(self,chunk_size):yield self.body


class DownloadTests(unittest.TestCase):
    def test_https_github_redirect_and_bound(self):
        with patch.object(ota.requests,"get",side_effect=[MockResponse(302,"https://release-assets.githubusercontent.com/x"),MockResponse(200)]) as get:
            self.assertEqual(ota.download("https://github.com/o/r/releases/latest/download/x",2,time.monotonic()+10),b"ok")
            self.assertEqual(get.call_count,2)
            self.assertFalse(get.call_args.kwargs["allow_redirects"]);self.assertTrue(get.call_args.kwargs["verify"])
        with patch.object(ota.requests,"get",return_value=MockResponse(200,body=b"123")):
            with self.assertRaisesRegex(ValueError,"Oversized"):ota.download("https://github.com/x",2,time.monotonic()+10)
    def test_downgraded_or_non_github_redirect_never_requested(self):
        for url in ("http://github.com/x","https://example.invalid/x","https://github.com@evil.invalid/x","https://user@github.com/x","https://github.com:8080/x"):
            with self.subTest(url=url),patch.object(ota.requests,"get",return_value=MockResponse(302,url)) as get:
                with self.assertRaisesRegex(ValueError,"Unsafe"):ota.download("https://github.com/x",10,time.monotonic()+10)
                self.assertEqual(get.call_count,1)
    def test_redirect_loop_and_deadline_limit(self):
        with patch.object(ota.requests,"get",return_value=MockResponse(302,"/loop")) as get:
            with self.assertRaisesRegex(ValueError,"redirect"):ota.download("https://github.com/x",10,time.monotonic()+10)
            self.assertEqual(get.call_count,ota.MAX_REDIRECTS+1)
        with patch.object(ota.requests,"get") as get:
            with self.assertRaises(TimeoutError):ota.download("https://github.com/x",10,time.monotonic()-1)
            get.assert_not_called()


if __name__=="__main__":unittest.main()
