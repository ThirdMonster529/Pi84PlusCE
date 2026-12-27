"""Music Remote native store, scoped AVRCP, artwork safety and versioned wire."""
import json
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
from pi84 import official_apps as o, music_remote as m, app_setup, community as c, protocol as p, sdk2

PHONE="C8:89:F3:65:17:D0"
PATH="/org/bluez/hci0/dev_C8_89_F3_65_17_D0"
PLAYER=PATH+"/player0"
OTHER="/org/bluez/hci0/dev_00_00_00_00_00_00"
TRACK={"device":"Phone","title":"Demo song","artist":"Demo artist","album":"Demo album",
       "status":"playing","position":1000,"duration":200000,"metadata":True}
ROW=next(x for x in o.ITEMS if x["id"]=="official-music")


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
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        app_setup.save(self.root,"phone",{"address":PHONE})
        self.v=Virtual(self.root,0x702);self.store=c.store_for(self.v)

    def install(self,v=None):
        v=v or self.v
        # Exercise the real Verified catalog and native install path.
        v.panel(c.VERIFIED)
        key=next(k for k,r in v.app_rows.items() if r["id"]==ROW["id"])
        v.action(c.INSTALL,struct.pack("<I",key))
        self.assertIn(ROW["id"],self.store.all_installed())
        v.action(c.RUN,struct.pack("<I",key))
        return v.app_game

    def test_catalog_parity_and_isolation(self):
        catalog=json.loads((Path(__file__).parents[1]/"appstore/public/official-v070.json").read_text())
        self.assertEqual([x["package"] for x in catalog],list(o.ITEMS))
        from test_v070_sdk2 import example
        for package in (example(id="official-music"),example(permissions=["paired-phone-media"]),example(permissions=["optional-artwork"])):
            with self.assertRaises(ValueError):sdk2.validate(package)

    def test_launch_refresh_commands_and_art_consent(self):
        with patch.object(m,"operate",return_value=TRACK.copy()) as operate,patch.object(m,"artwork",return_value=bytes([216])*4096) as art:
            g=self.install()
            self.assertIsInstance(g,o.MusicRemote)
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
            art.assert_called_once() # no network lookup during polling

    def test_art_cancel_and_legacy_wire(self):
        with patch.object(m,"operate",return_value=TRACK.copy()),patch.object(m,"artwork") as art:
            g=self.install()
            self.v.action(c.SELECT,bytes([g.view()[2].index("Get cover art")]))
            self.v.action(c.NATIVE_BACK)
            self.assertIsNone(g.confirm);art.assert_not_called()
            old=Virtual(self.root,0x701);g=self.install(old)
            self.assertFalse(g.supports_art)
            self.assertNotIn("Get cover art",g.view()[2])
            self.assertEqual(old.art_frames(),[])
            with self.assertRaises(ValueError):old.action(c.NATIVE_REFRESH)

    def test_no_phone_and_uncertain_command(self):
        app_setup.forget(self.root,"phone")
        g=self.install()
        self.assertIn("Select a paired phone",g.view()[1])
        app_setup.save(self.root,"phone",{"address":PHONE})
        with patch.object(m,"operate",return_value=TRACK.copy()):g.refresh()
        with patch.object(m,"operate",side_effect=m.MusicError("Media command result unknown.")) as invoke:
            g.select(0)
            self.assertIn("unknown",g.view()[1]);self.assertFalse(g.can_poll)
            invoke.assert_called_once_with(PHONE,"pause")


if __name__=="__main__":unittest.main()
