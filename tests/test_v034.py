"""v0.3.4 migration, high-res photos, system telemetry and display/power tests."""
import ctypes
import io
import json
import sqlite3
import struct
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image
from pi84 import camera, protocol as p, system_info
from pi84.config import Config, DEFAULTS, BASELINE_KEY, migrate_defaults
from pi84.release_format import version_number
from pi84 import __version__
from test_ota_v031 import PTY

ROOT=Path(__file__).resolve().parents[1]

class MigrationTests(unittest.TestCase):
    def test_old_defaults_migrate_without_losing_settings(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"config.json"
            stored={"camera_width":1920,"camera_height":1080,"setup_ssid":"Pi84PlusCE",
                    "setup_password":"rasberryti","api_key":"gsk_example",
                    "model":"custom/model","serial_port":"/dev/ttyACM1","other":5}
            path.write_text(json.dumps(stored))
            cfg=Config(path)
            self.assertEqual((cfg.get("camera_width"),cfg.get("camera_height")),(4608,2592))
            for k in ("setup_ssid","setup_password","api_key","model","serial_port","other"):
                self.assertEqual(cfg.get(k),stored[k])
            self.assertEqual(path.stat().st_mode&0o777,0o600)
            first=path.read_bytes()
            self.assertEqual(Config(path).snapshot(),cfg.snapshot())
            self.assertEqual(path.read_bytes(),first)
    def test_custom_dimensions_pair_and_future_hotspot_defaults(self):
        old={"camera_width":3280,"camera_height":2464,
             "setup_ssid":"MyOwnNetwork","setup_password":"custom-passphrase"}
        current=migrate_defaults(old)
        self.assertEqual((current["camera_width"],current["camera_height"]),(3280,2464))
        new_defaults={**DEFAULTS,"setup_ssid":"Pi84New","camera_width":4000,"camera_height":3000}
        custom=migrate_defaults(current,new_defaults)
        self.assertEqual(custom["setup_ssid"],"MyOwnNetwork")
        self.assertEqual(custom["setup_password"],"custom-passphrase")
        self.assertEqual((custom["camera_width"],custom["camera_height"]),(3280,2464))
        unchanged=migrate_defaults(migrate_defaults({}),new_defaults)
        self.assertEqual(unchanged["setup_ssid"],"Pi84New")
        self.assertEqual((unchanged["camera_width"],unchanged["camera_height"]),(4000,3000))
        self.assertEqual(unchanged[BASELINE_KEY]["setup_ssid"],"Pi84New")
    def test_malformed_kept(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"config.json";path.write_text("not-json")
            with self.assertRaises(ValueError):Config(path)
            self.assertEqual(path.read_text(),"not-json")

class CameraTests(unittest.TestCase):
    def test_default_fullsize_autofocus_and_fixed_focus_override(self):
        with tempfile.TemporaryDirectory() as d:
            cfg=Config(Path(d)/"config.json")
            cmd=camera.still_command(cfg,"rpicam-still","photo.jpg")
            for flag,value in [("--width","4608"),("--height","2592"),("--timeout","2000"),
                               ("--quality","95"),("--autofocus-mode","auto"),("--autofocus-range","full")]:
                self.assertEqual(cmd[cmd.index(flag)+1],value)
            self.assertIn("--autofocus-on-capture",cmd)
            cfg.update(camera_autofocus=False,camera_width=1920,camera_height=1080)
            cmd=camera.still_command(cfg,"rpicam-still","photo.jpg")
            self.assertNotIn("--autofocus-on-capture",cmd)
            self.assertEqual(cmd[cmd.index("--width")+1],"1920")
    def test_full_resolution_compressed_before_resize(self):
        img=Image.effect_noise((4608,2592),30).convert("RGB")
        buf=io.BytesIO();img.save(buf,"JPEG",quality=95)
        jpeg=buf.getvalue()
        budget=len(jpeg)-1000
        prepared=camera.fit_jpeg(jpeg,threading.Event(),budget)
        self.assertLessEqual(len(prepared),budget)
        with Image.open(io.BytesIO(prepared)) as result:self.assertEqual(result.size,(4608,2592))
        self.assertEqual(len(camera.preview(prepared)),160*120)
    def test_fallback_and_cancel(self):
        img=Image.effect_noise((640,480),100)
        buf=io.BytesIO();img.save(buf,"JPEG",quality=95)
        jpeg=buf.getvalue();cancel=threading.Event()
        small=camera.fit_jpeg(jpeg,cancel,20000)
        self.assertLessEqual(len(small),20000)
        with Image.open(io.BytesIO(small)) as result:self.assertLess(result.width,640)
        cancel.set()
        with self.assertRaises(camera.CameraError):camera.fit_jpeg(jpeg,cancel,20000)

class SystemTests(unittest.TestCase):
    def test_cpu_ram_temp_uptime(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)
            (path/"meminfo").write_text("MemTotal: 437248 kB\nMemAvailable: 327680 kB\n")
            (path/"uptime").write_text("3661.23 2000.00\n")
            (path/"temp").write_text("33100")
            (path/"stat").write_text("cpu 100 0 20 1000 20 0 0 0 0 0\n")
            class Cancel:
                def wait(self,_):
                    (path/"stat").write_text("cpu 120 0 25 1075 20 0 0 0 0 0\n");return False
                def is_set(self):return False
            wire=system_info.snapshot(Cancel(),path,path/"temp")
            self.assertEqual(system_info.WIRE.unpack(wire),(version_number(__version__),331,427,320,25,3661))
            bad=system_info.snapshot(threading.Event(),path/"missing",path/"missing")
            self.assertEqual(system_info.WIRE.unpack(bad),(version_number(__version__),-32768,0,0,255,0xffffffff))
    def test_power_fixed_command_rejects_probation_and_duplicates(self):
        with tempfile.TemporaryDirectory() as d, patch.object(system_info,"_power_requested",False), \
                patch("pi84.system_info.subprocess.run",return_value=SimpleNamespace(returncode=0)) as run:
            path=Path(d);cancel=threading.Event()
            with self.assertRaises(system_info.PowerError):system_info.schedule_power(b"\x02",path,cancel)
            (path/"ota-pending.json").touch()
            with self.assertRaises(system_info.PowerError):system_info.schedule_power(b"\x01",path,cancel)
            run.assert_not_called()
            (path/"ota-pending.json").unlink()
            system_info.schedule_power(b"\x01",path,cancel)
            self.assertEqual(run.call_args.args[0],["/usr/bin/systemd-run","--quiet","--on-active=4s",
                 "--unit=pi84-power-request","/usr/bin/systemctl","--no-block","poweroff"])
            self.assertTrue(system_info.power_pending())
            with self.assertRaises(system_info.PowerError):system_info.schedule_power(b"\x00",path,cancel)
            self.assertEqual(run.call_count,1)
    def test_power_reboot_cancel_and_command_failure(self):
        with tempfile.TemporaryDirectory() as d,patch.object(system_info,"_power_requested",False), \
                patch("pi84.system_info.subprocess.run",return_value=SimpleNamespace(returncode=1)) as run:
            cancel=threading.Event();cancel.set()
            with self.assertRaises(system_info.PowerError):system_info.schedule_power(b"\x00",d,cancel)
            run.assert_not_called();cancel.clear()
            with self.assertRaises(system_info.PowerError):system_info.schedule_power(b"\x00",d,cancel)
            self.assertFalse(system_info.power_pending())
            self.assertEqual(run.call_args.args[0][-1],"reboot")
    def test_system_and_power_wire(self):
        with tempfile.TemporaryDirectory() as d,patch("pi84.system_info.schedule_power") as power,PTY(d) as link:
            self.assertEqual(link.receive(p.FEATURES,0).payload,b"\x3f")
            link.send(p.SYSTEM_GET,1)
            f=link.receive(p.SYSTEM_STATE,1);link.receive(p.DONE,1)
            self.assertEqual(len(f.payload),15)
            self.assertEqual(system_info.WIRE.unpack(f.payload)[0],version_number(__version__))
            link.send(p.SYSTEM_GET,2,b"unexpected");link.receive(p.ERROR,2)
            link.send(p.POWER,3,b"\x00");link.receive(p.DONE,3)
            self.assertEqual(power.call_args.args[0],b"\x00")

class Display(ctypes.Structure):
    _fields_=[("scale",ctypes.c_uint8),("spacing",ctypes.c_uint8)]

class DisplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();so=Path(cls.tmp.name)/"ui.so"
        src=ROOT/"calculator/src";mock=ROOT/"tests/mocks"
        subprocess.run(["cc","-shared","-fPIC","-Wall","-Werror","-I",str(src),"-I",str(mock),"-o",str(so),
                        str(src/"ui.c"),str(mock/"fileioc.c")],check=True)
        cls.lib=ctypes.CDLL(str(so))
        cls.lib.display_load.restype=Display
        cls.lib.display_save.argtypes=[Display];cls.lib.display_save.restype=ctypes.c_bool
        cls.lib.display_gap.argtypes=[Display];cls.lib.display_gap.restype=ctypes.c_uint8
        cls.lib.display_line_height.argtypes=[Display];cls.lib.display_line_height.restype=ctypes.c_uint8
        cls.lib.ti_Open.argtypes=[ctypes.c_char_p,ctypes.c_char_p];cls.lib.ti_Open.restype=ctypes.c_uint8
        cls.lib.ti_Write.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_size_t,ctypes.c_uint8]
        cls.lib.theme_save.argtypes=[ctypes.c_uint8];cls.lib.theme_save.restype=ctypes.c_bool
        cls.lib.theme_load.restype=ctypes.c_uint8
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def setUp(self):self.lib.mock_reset()
    def test_persist_all_display_sizes_spacing_and_theme_independent(self):
        default=self.lib.display_load();self.assertEqual((default.scale,default.spacing),(1,1))
        self.assertTrue(self.lib.theme_save(4))
        for scale in (1,2):
            for spacing in (0,1,2):
                value=Display(scale,spacing)
                self.assertTrue(self.lib.display_save(value))
                got=self.lib.display_load();self.assertEqual((got.scale,got.spacing),(scale,spacing))
                self.assertEqual(self.lib.display_gap(got),(3,7,13)[spacing])
                self.assertEqual(self.lib.display_line_height(got),(12,20)[scale-1])
                self.assertEqual(self.lib.theme_load(),4)
        self.assertFalse(self.lib.display_save(Display(3,1)))
    def test_invalid_record_and_archive_failure(self):
        f=self.lib.ti_Open(b"P84DISP",b"w");raw=b"P84D\x03\x02\xa4"
        self.lib.ti_Write(raw,1,len(raw),f);self.lib.ti_Close(f)
        got=self.lib.display_load();self.assertEqual((got.scale,got.spacing),(1,1))
        self.lib.mock_fail_archive(True)
        self.assertFalse(self.lib.display_save(Display(2,2)))

if __name__=="__main__":unittest.main()
