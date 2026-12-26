"""Bounded platform requests and optional app trust boundaries."""
import struct
import tempfile
import threading
import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
from pi84 import platform_apps, terminal, system_info, protocol
from pi84.groq import APIError

class Terminal(unittest.TestCase):
    def test_disabled_never_spawns(self):
        with tempfile.TemporaryDirectory() as d,patch("pi84.terminal.subprocess.Popen") as run:
            with self.assertRaises(APIError):terminal.Terminal(Path(d))
            run.assert_not_called()
    def test_local_only(self):
        args=terminal.ssh_args("pi","/tmp/known")
        self.assertEqual(args[-2:],["pi","127.0.0.1"])
        for x in ("StrictHostKeyChecking=yes","ForwardAgent=no","ClearAllForwardings=yes","EscapeChar=none","PubkeyAuthentication=no"):
            self.assertIn(x,args)
    def test_no_root_or_option_injection(self):
        for x in ("root","-oProxyCommand","../pi",""):
            with self.assertRaises(ValueError):platform_apps.login_user(x)
    def test_clean(self):
        self.assertEqual(terminal.clean(b"\x1b[31mHello\x1b[0m\r\n\x00"),b"Hello\n ")
    def test_secret_refuses_symlink_and_loose_modes(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"key";p.write_text("test");p.chmod(0o644)
            self.assertEqual(platform_apps.secret(p),"")
            q=Path(d)/"link";q.symlink_to(p)
            self.assertEqual(platform_apps.secret(q),"")
    def test_system_extra_wire(self):
        out=system_info.extended("no-such-device")
        self.assertEqual(out[2:],b"0.0.0.0")
        self.assertTrue(out[0]<=100 or out[0]==255)
        self.assertEqual(out[1],255)

@unittest.skipUnless(importlib.util.find_spec("serial"),"pyserial required for USB PTY integration")
class Wire(unittest.TestCase):
    def test_platform_protocol_and_legacy_feature(self):
        from test_ota_v031 import PTY
        p=protocol
        with tempfile.TemporaryDirectory() as d, PTY(d) as link:
            self.assertEqual(link.receive(p.FEATURES,0).payload,b"\x7f")
            link.send(p.UPDATE_REPORT,0,struct.pack("<BIBBI",0,0x500,0,0,0))
            link.receive(p.UPDATE_REPORT_OK,0)
            self.assertEqual(link.receive(p.FEATURES,0).payload,b"\xff")
            link.send(p.GRAPH,1,struct.pack("<iii",0,0,10000)+b"x;sin(x)")
            self.assertIn(b"Unknown command",link.receive(p.ERROR,1).payload)
            link.send(p.SYSTEM_GET,2,b"\x01")
            self.assertEqual(len(link.receive(p.SYSTEM_STATE,2).payload),15)
            self.assertGreaterEqual(len(link.receive(p.SYSTEM_EXTRA,2).payload),3)
            link.receive(p.DONE,2)
            link.send(p.TERMINAL,3,b"\x00")
            self.assertIn(b"Terminal disabled",link.receive(p.ERROR,3).payload)
            link.send(p.TOOL_LIST,4,struct.pack("<BH",9,0)+b"hello")
            self.assertIn(b"App or tool request rejected",link.receive(p.ERROR,4).payload)
if __name__=="__main__":unittest.main()
