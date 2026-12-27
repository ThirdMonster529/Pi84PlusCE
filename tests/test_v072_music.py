"""Music Remote native store, scoped AVRCP, artwork safety and versioned wire."""
import json
import hashlib
import base64
import sys
import struct
import shutil
import subprocess
import tempfile
import threading
import unittest
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image
from pi84 import official_apps as o, music_remote as m, app_setup, community as c, protocol as p, sdk2, native_store as n, native_runtime as rt

PHONE="C8:89:F3:65:17:D0"
PATH="/org/bluez/hci0/dev_C8_89_F3_65_17_D0"
PLAYER=PATH+"/player0"
OTHER="/org/bluez/hci0/dev_00_00_00_00_00_00"
TRACK={"device":"Phone","title":"Demo song","artist":"Demo artist","album":"Demo album",
       "status":"playing","position":1000,"duration":200000,"metadata":True}
SOURCE=Path(__file__).parents[1]/"appstore/native-src/music"
CODE=(SOURCE/"main.py").read_bytes()
ID="official-native-music"


class Virtual:
    def __init__(self,root,version):
        self.cfg=SimpleNamespace(path=root/"config.json")
        self.reported_slot=(0,version);self.frames=[]
    def emit(self,*args):self.frames.append(args)
    def action(self,op,data=b""):
        self.frames.clear()
        c.action(self,p.Frame(p.TOOL_ACTION,1),threading.Event(),op,data)
    def panel(self,kind):
        self.frames.clear()
        c.panel(self,p.Frame(p.TOOL_LIST,1),threading.Event(),kind,0)
    def art_frames(self):
        return [x[2] for x in self.frames if x[0]==p.APP_VIEW and x[2][0] in (6,7)]


class RemoteTests(unittest.TestCase):
    def setUp(self):
        self.remote=m.Remote(bus=object(),dbus_module=object())
        self.objects={PATH:{m.DEVICE:{"Paired":True,"Address":PHONE,"Alias":"iPhone","UUIDs":[m.TARGET]},
                            m.CONTROL:{"Connected":True,"Player":PLAYER}},
                      PLAYER:{m.PLAYER:{"Device":PATH,"Track":{"Title":"T","Artist":"A","Album":"B","Duration":6000},"Position":2000,"Status":"playing"}},
                      OTHER+"/player0":{m.PLAYER:{"Device":OTHER,"Status":"playing"}}}

    def test_selected_address_and_addressed_player(self):
        with patch.object(self.remote,"objects",return_value=self.objects),patch.object(self.remote,"call") as invoke:
            result=self.remote.operation(PHONE)
            self.assertEqual((result["title"],result["position"],result["duration"]),("T",2000,6000))
            self.remote.operation(PHONE,"next")
            invoke.assert_called_once_with(PLAYER,m.PLAYER,"Next")
        with patch.object(self.remote,"objects",return_value=self.objects),patch.object(self.remote,"call") as invoke:
            with self.assertRaises(m.MusicError):self.remote.operation("00:00:00:00:00:00","next")
            invoke.assert_not_called()

    def test_connect_is_profile_specific_never_a2dp(self):
        with patch.object(self.remote,"objects",return_value=self.objects),patch.object(self.remote,"call") as invoke:
            self.remote.operation(PHONE,"connect")
            invoke.assert_called_once_with(PATH,m.DEVICE,"ConnectProfile",m.TARGET,signature="s",timeout=8)

    def test_unknown_action_and_unpaired(self):
        with patch.object(self.remote,"objects",return_value=self.objects),patch.object(self.remote,"call") as invoke:
            with self.assertRaises(m.MusicError):self.remote.operation(PHONE,"shell")
            self.objects[PATH][m.DEVICE]["Paired"]=False
            with self.assertRaises(m.MusicError):self.remote.operation(PHONE,"pause")
            invoke.assert_not_called()

    def test_control_only_fallback(self):
        del self.objects[PLAYER]
        with patch.object(self.remote,"objects",return_value=self.objects),patch.object(self.remote,"call") as invoke:
            self.assertFalse(self.remote.operation(PHONE)["metadata"])
            self.remote.operation(PHONE,"pause")
            invoke.assert_called_once_with(PATH,m.CONTROL,"Pause")

    def test_art_matching_and_safe_redirects(self):
        valid_id="99b09d02-9cc9-3fed-8431-f162165a9371"
        data={"release-groups":[{"title":"Demo album","artist-credit":[{"name":"wrong"}],"id":valid_id},
                                {"title":"demo album","artist-credit":[{"name":"Demo artist"}],"id":valid_id}]}
        self.assertEqual(m._find_group(data,"Demo album","Demo artist"),valid_id)
        with self.assertRaises(m.MusicError):m._find_group(data,"Demo album","Another artist")
        self.assertEqual(m._safe_art_url("http://archive.org/download/test.jpg"),"https://archive.org/download/test.jpg")
        for url in ("https://archive.org.evil.test/image.jpg","http://127.0.0.1/","file:///etc/passwd","https://archive.org:444/","https://evil.test@archive.org/"):
            with self.subTest(url=url),self.assertRaises(m.MusicError):m._safe_art_url(url)

    @unittest.skipUnless(shutil.which("cc"),"host C compiler required")
    def test_calculator_art_packing(self):
        source = r"""
#include <assert.h>
#include "music_art.h"
int main(void){
  uint8_t packed[MUSIC_ART_PACKED];
  for(unsigned int i=0;i<MUSIC_ART_PIXELS;i++)music_art_put(packed,i,16+i%216);
  for(unsigned int i=0;i<MUSIC_ART_PIXELS;i++){
    unsigned char code=music_art_color(16+i%216);
    unsigned char r=((code>>4)*5+1)/3,g=(((code>>2)&3)*5+1)/3,b=((code&3)*5+1)/3;
    assert(music_art_get(packed,i)==16+36*r+6*g+b);
  }
}
"""
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp);(p/"pack.c").write_text(source)
            include=Path(__file__).parents[1]/"calculator/src"
            subprocess.run(["cc","-Wall","-Wextra","-Werror","-I",str(include),str(p/"pack.c"),"-o",str(p/"pack")],check=True)
            subprocess.run([str(p/"pack")],check=True)

    def test_image_dimensions_and_palette(self):
        raw=BytesIO()
        Image.new("RGB",(200,100),(255,0,0)).save(raw,"PNG")
        art=m._decode_art(raw.getvalue())
        self.assertEqual(len(art),4096)
        self.assertEqual(set(art),{16,196})
        huge=BytesIO();Image.new("RGB",(1025,1)).save(huge,"PNG")
        with self.assertRaises(m.MusicError):m._decode_art(huge.getvalue())


class StoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys=tempfile.TemporaryDirectory()
        cls.key=Path(cls.keys.name)/"test.pem"
        subprocess.run(["openssl","genpkey","-algorithm","Ed25519","-out",str(cls.key)],check=True)
        cls.pub=subprocess.check_output(["openssl","pkey","-in",str(cls.key),"-pubout"])
        cls.ota_key=Path(cls.keys.name)/"test-ota.pem"
        subprocess.run(["openssl","genpkey","-algorithm","Ed25519","-out",str(cls.ota_key)],check=True)
        cls.ota_pub=subprocess.check_output(["openssl","pkey","-in",str(cls.ota_key),"-pubout"])
        cls.fields=json.loads((SOURCE/"manifest.json").read_text())

    @classmethod
    def tearDownClass(cls):
        cls.keys.cleanup()

    def sign(self,code=CODE,**overrides):
        manifest={**self.fields,"size":len(code),"sha256":hashlib.sha256(code).hexdigest(),**overrides}
        path=self.root/"test-message"
        path.write_bytes(n.DOMAIN+n.canonical(manifest))
        signature=subprocess.check_output(["openssl","pkeyutl","-sign","-inkey",str(self.key),"-rawin","-in",str(path)])
        return {"manifest":manifest,"signature":base64.b64encode(signature).decode()}

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        (self.root/"ota.json").write_text(json.dumps({"repo":n.OFFICIAL_REPO}))
        (self.root/"ota-public.pem").write_bytes(self.ota_pub)
        pin=patch.object(n,"NATIVE_PUBLIC_KEY_BASE64",base64.b64encode(n.ed25519_raw(self.pub)).decode("ascii"))
        pin.start();self.addCleanup(pin.stop)
        (self.root/"community-catalog.json").write_text(json.dumps({"url":c.DEFAULT_CATALOG}))
        app_setup.save(self.root,"phone",{"address":PHONE})
        self.v=Virtual(self.root,0x702);self.store=c.store_for(self.v)
        self.row=self.sign();self.item=n.display(self.row)
        # A separate ordinary test subprocess runs the runner's exact code in
        # CI. Production always uses systemd; no test bypass exists in runtime.
        def test_worker(code,request):
            raw=n.canonical(request)+b"\n"+code
            result=subprocess.check_output([sys.executable,"-I","-B","-c",rt.RUNNER],input=raw,timeout=5)
            return n.parse(result)
        worker=patch.object(rt,"isolated",side_effect=test_worker);worker.start();self.addCleanup(worker.stop)
        def fetch(url,maximum,*args,**kwargs):
            if url==n.ORIGIN+"/catalog.json":return n.canonical([self.row]),{}
            if url==n.ORIGIN+"/apps/"+ID+"-v1.py":return CODE,{}
            raise ValueError("No test fixture for URL")
        f=patch.object(c,"fetch_bytes",side_effect=fetch);f.start();self.addCleanup(f.stop)

    def install(self,v=None):
        v=v or self.v
        v.panel(c.VERIFIED)
        key=next(k for k,r in v.app_rows.items() if r["id"]==ID)
        v.action(c.INSTALL,struct.pack("<I",key))
        self.assertIn(ID,self.store.all_installed())
        v.action(c.RUN,struct.pack("<I",key))
        return v.app_game

    def test_catalog_parity_and_isolation(self):
        catalog=json.loads((Path(__file__).parents[1]/"appstore/public/official-v070.json").read_text())
        self.assertEqual([x["package"] for x in catalog],list(o.ITEMS))
        self.assertNotIn("Music Remote",[x["name"] for x in o.ITEMS])
        from test_v070_sdk2 import example
        for package in (example(id=ID),example(permissions=["paired-phone-media"]),example(permissions=["optional-artwork"])):
            with self.assertRaises(ValueError):sdk2.validate(package)
        old=Virtual(self.root,0x701);old.panel(c.VERIFIED)
        self.assertNotIn(ID,[r["id"] for r in old.app_rows.values()])

    def test_launch_refresh_commands_and_art_consent(self):
        with patch.object(m,"operate",return_value=TRACK.copy()) as operate,patch.object(m,"artwork",return_value=bytes([216])*4096) as art:
            g=self.install()
            self.assertIsInstance(g,rt.NativeApp)
            self.assertIn("Pause",g.view()[2])
            self.assertIn(b"Demo song",next(x[2] for x in self.v.frames if x[0]==p.TOOL_TEXT))
            self.v.action(c.SELECT,b"\x00")
            self.assertIn(unittest.mock.call(PHONE,"pause"),operate.call_args_list)
            idx=g.view()[2].index("Get cover art")
            self.v.action(c.SELECT,bytes([idx]))
            art.assert_not_called()
            self.v.action(c.SELECT,b"\x00")
            art.assert_called_once()
            frames=self.v.art_frames()
            self.assertEqual(frames[0],bytes([6,1,1]))
            pixels=bytearray()
            for frame in frames[1:]:
                self.assertEqual(frame[0],7);self.assertEqual(struct.unpack("<H",frame[1:3])[0],len(pixels))
                self.assertLessEqual(len(frame),p.MAX_PAYLOAD);pixels.extend(frame[3:])
            self.assertEqual(pixels,bytes([216])*4096)
            self.v.action(c.NATIVE_REFRESH)
            self.assertEqual(self.v.art_frames(),[bytes([6,1,2])])
            operate.return_value={**TRACK,"artist":"New artist","album":"New album"}
            self.v.action(c.NATIVE_REFRESH)
            self.assertEqual(self.v.art_frames(),[bytes([6,1,0])])
            self.assertIsNone(g.art)
            art.assert_called_once()

    def test_art_cancel_and_uncertain_command(self):
        with patch.object(m,"operate",return_value=TRACK.copy()),patch.object(m,"artwork") as art:
            g=self.install()
            self.v.action(c.SELECT,bytes([g.view()[2].index("Get cover art")]))
            self.v.action(c.NATIVE_BACK)
            self.assertFalse(g.nested);art.assert_not_called()
        with patch.object(m,"operate",side_effect=m.MusicError("Media command result unknown.")) as invoke:
            g.select(0)
            self.assertIn("unknown",g.view()[1]);self.assertFalse(g.can_poll)
            invoke.assert_called_once_with(PHONE,"pause")

    def test_tamper_and_downgrade(self):
        repo=self.store.native
        with self.assertRaises(ValueError):repo.install(self.row,CODE+b"#")
        changed={**self.row,"manifest":{**self.row["manifest"],"description":"Tamper"}}
        with self.assertRaises(ValueError):repo.install(changed,CODE)
        repo.install(self.row,CODE)
        self.assertEqual(repo.load(self.item),CODE)
        path=repo.path(ID)
        data=path.read_bytes();path.write_bytes(data[:-1]+b" ")
        with self.assertRaises(ValueError):repo.load(self.item)
        path.write_bytes(data)
        repo.remove(self.item)
        changed=self.sign(description="Changed signed metadata")
        with self.assertRaises(ValueError):repo.install(changed,CODE)
        row2=self.sign(version=2);repo.install(row2,CODE)
        with self.assertRaises(ValueError):repo.install(self.row,CODE)

    def test_wrong_trust_and_broker_limits(self):
        self.store.native.install(self.row,CODE)
        (self.root/"ota.json").write_text(json.dumps({"repo":"Untrusted/Fork"}))
        self.assertEqual(self.store.native.list(),{})
        with self.assertRaises(ValueError):self.store.native.load(self.item)
        (self.root/"ota.json").write_text(json.dumps({"repo":n.OFFICIAL_REPO}))
        with patch.object(m,"operate",return_value=TRACK.copy()):
            g=self.install()
            with self.assertRaises(ValueError):g._broker("media.next","poll")
            with self.assertRaises(ValueError):g._broker("media.artwork","select")
            with self.assertRaises(ValueError):g._broker("shell","select")

    def test_native_key_separation(self):
        with patch.object(n,"NATIVE_PUBLIC_KEY_BASE64",""):
            with self.assertRaises(ValueError):n.authenticated(self.row,self.root)
        with patch.object(n,"NATIVE_PUBLIC_KEY_BASE64",c.OFFICIAL_COMMUNITY_KEY):
            with self.assertRaises(ValueError):n.authenticated(self.row,self.root)
        with patch.object(n,"NATIVE_PUBLIC_KEY_BASE64",base64.b64encode(n.ed25519_raw(self.ota_pub)).decode()):
            with self.assertRaises(ValueError):n.authenticated(self.row,self.root)
        (self.root/"ota-public.pem").write_bytes(self.pub)
        with self.assertRaises(ValueError):n.authenticated(self.row,self.root)
        (self.root/"ota-public.pem").write_bytes(self.ota_pub)
        path=self.root/"ota-message"
        path.write_bytes(n.DOMAIN+n.canonical(self.row["manifest"]))
        sig=subprocess.check_output(["openssl","pkeyutl","-sign","-inkey",str(self.ota_key),"-rawin","-in",str(path)])
        with self.assertRaises(ValueError):n.authenticated({**self.row,"signature":base64.b64encode(sig).decode()},self.root)

    def test_secret_normalization(self):
        sys.path.insert(0,str(Path(__file__).parents[1]/"tools"))
        from native_key_secret import normalized_pem,PREFIX
        pem=self.key.read_text()
        body="".join(pem.splitlines()[1:-1])
        for secret in (pem,pem.replace("\n","\r\n"),pem.replace("\n",""),pem.replace("\n","\\n"),PREFIX+body):
            self.assertEqual(normalized_pem(secret),pem.encode())
        for secret in ("",self.pub.decode(),PREFIX+"not valid",PREFIX+base64.b64encode(bytes(48)).decode()):
            with self.assertRaises(ValueError):normalized_pem(secret)
        # Canonicalization retains the exact public key, not a replacement.
        temp=self.root/"temp-key.pem";temp.write_bytes(normalized_pem(PREFIX+body))
        actual=subprocess.check_output(["openssl","pkey","-in",str(temp),"-pubout"])
        self.assertEqual(actual,self.pub)

    def test_automatic_multi_app_catalog(self):
        sys.path.insert(0,str(Path(__file__).parents[1]/"tools"))
        from native_catalog import publish_all, read_sources, validate_distribution
        source=self.root/"sources";source.mkdir()
        shutil.copytree(SOURCE,source/"music")
        second=source/"demo";shutil.copytree(SOURCE,second)
        manifest=second/"manifest.json"
        fields=json.loads(manifest.read_text());fields["id"]="official-native-demo"
        fields["name"]="Demo";manifest.write_text(json.dumps(fields))
        output=self.root/"distribution";output.mkdir()
        with patch("native_catalog.check_pin",return_value=True):
            self.assertEqual(publish_all(source,output,self.key),2)
            self.assertEqual(publish_all(source,output,self.key),0)
            fields["version"]=2;manifest.write_text(json.dumps(fields))
            self.assertEqual(publish_all(source,output,self.key),1)
            rows=json.loads((output/"catalog.json").read_text())
            self.assertEqual({n.authenticated(r,self.root)["id"]:r["manifest"]["version"] for r in rows},
                             {"official-native-demo":2,ID:1})
            self.assertTrue((output/"apps/official-native-demo-v1.py").exists())
            self.assertTrue((output/"apps/official-native-demo-v2.py").exists())
            fields["version"]=1;manifest.write_text(json.dumps(fields))
            with self.assertRaises(ValueError):publish_all(source,output,self.key)
            fields["id"]=ID;manifest.write_text(json.dumps(fields))
            with self.assertRaises(ValueError):read_sources(source)
        (output/"unexpected").symlink_to(self.root/"ota-public.pem")
        with self.assertRaises(ValueError):validate_distribution(output)

    def test_publisher_and_sandbox_configuration(self):
        sys.path.insert(0,str(Path(__file__).parents[1]/"tools"))
        from publish_native import publish
        dest=self.root/"dist"
        with self.assertRaises(ValueError):publish(SOURCE,dest,self.ota_key)
        self.assertTrue(publish(SOURCE,dest,self.key))
        self.assertFalse(publish(SOURCE,dest,self.key))
        rows=json.loads((dest/"catalog.json").read_text())
        self.assertEqual(n.authenticated(rows[0],self.root)["id"],ID)
        self.assertEqual((dest/"apps"/(ID+"-v1.py")).read_bytes(),CODE)
        cmd=rt.command("pi84-native-test.service")
        self.assertIn("--property=InaccessiblePaths=-/var/lib/pi84 -/opt -/etc/NetworkManager -/var/lib/NetworkManager",cmd)
        self.assertIn("--property=TemporaryFileSystem=/tmp:rw,nosuid,nodev,noexec,size=8M /var/tmp:rw,nosuid,nodev,noexec,size=8M /run:ro,nosuid,nodev,noexec,size=1M",cmd)
        for flag in ("DynamicUser=yes","PrivateNetwork=yes","ProtectSystem=strict","CapabilityBoundingSet=","MemoryMax=96M","RuntimeMaxSec=8s"):
            self.assertIn("--property="+flag,cmd)
        with self.assertRaises(ValueError):rt.validate_view({"title":"Test","body":"Text","buttons":[],"art":"x"})

if __name__=="__main__":unittest.main()
