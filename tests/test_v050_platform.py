"""Bounded platform requests and optional app trust boundaries."""
import struct
import tempfile
import threading
import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
from pi84 import graphing, platform_apps, terminal, web_search, system_info, protocol
from pi84.groq import APIError

class Graph(unittest.TestCase):
    def render(self, expr, cx=0, cy=0, span=10000):
        return graphing.render(struct.pack("<iii",cx,cy,span)+expr.encode(),threading.Event())
    def test_two_functions(self):
        out=self.render("x;sin(x)")
        self.assertEqual(len(out),305)
        self.assertEqual(out[0],2)
        self.assertIn(out[3+75],(79,80))
        self.assertIn(out[154+75],(79,80))
        self.assertEqual(out[2],75)
    def test_math(self):
        self.assertAlmostEqual(graphing.compile_expression("y=sin(pi/2)+x^2")(3),10)
    def test_unsafe(self):
        for e in ("__import__('os')","x.__class__","[x for x in (1,2)]","(lambda:1)()","open('a')","True","x[0]","1;2;3","y="):
            with self.subTest(e=e), self.assertRaises(ValueError):self.render(e)
    def test_bounds_and_poles(self):
        for span in (0,99,1000001):
            with self.assertRaises(ValueError):self.render("x",span=span)
        self.assertEqual(self.render("1/x")[78],255)
        self.assertEqual(self.render("2^999")[78],255)
        cancel=threading.Event();cancel.set()
        self.assertIsNone(graphing.render(struct.pack("<iii",0,0,10000)+b"x",cancel))

class Search(unittest.TestCase):
    def test_parse(self):
        rows=web_search.parse({"web":{"results":[
            {"title":"<b>Test</b>","url":"https://example.com/x","description":"a <em>b</em>"},
            {"title":"Bad","url":"file:///etc/passwd"},{"title":"Bad","url":"https://a:b@example.com"}]}})
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0][0],"Test")
        self.assertEqual(rows[0][1],"https://example.com/x")
        self.assertNotIn("<",rows[0][2])
    def test_opt_in(self):
        with tempfile.TemporaryDirectory() as d,patch("pi84.web_search.requests.Session") as session:
            with self.assertRaises(APIError):web_search.search(Path(d),"test",threading.Event())
            session.assert_not_called()
    def test_fixed_endpoint_and_redirect_rejection(self):
        with patch("pi84.web_search.secret",return_value="test-token"),patch("pi84.web_search.requests.Session") as s:
            client=s.return_value.__enter__.return_value
            resp=client.get.return_value.__enter__.return_value
            resp.status_code=302
            with self.assertRaises(APIError):web_search.search(Path("/tmp"),"test",threading.Event())
            args,kw=client.get.call_args
            self.assertEqual(args,(web_search.URL,))
            self.assertFalse(kw["allow_redirects"])
            self.assertFalse(client.trust_env)
            self.assertTrue(web_search.URL.startswith("https://"))
    def test_bounded_body(self):
        with patch("pi84.web_search.secret",return_value="test-token"),patch("pi84.web_search.requests.Session") as s:
            resp=s.return_value.__enter__.return_value.get.return_value.__enter__.return_value
            resp.status_code=200;resp.iter_content.return_value=[b"x"*262145]
            with self.assertRaises(APIError):web_search.search(Path("/tmp"),"test",threading.Event())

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
            self.assertEqual(len(link.receive(p.GRAPH_STATE,1).payload),305)
            link.receive(p.DONE,1)
            link.send(p.SYSTEM_GET,2,b"\x01")
            self.assertEqual(len(link.receive(p.SYSTEM_STATE,2).payload),15)
            self.assertGreaterEqual(len(link.receive(p.SYSTEM_EXTRA,2).payload),3)
            link.receive(p.DONE,2)
            link.send(p.TERMINAL,3,b"\x00")
            self.assertIn(b"Terminal disabled",link.receive(p.ERROR,3).payload)
            link.send(p.TOOL_LIST,4,struct.pack("<BH",9,0)+b"hello")
            self.assertIn(b"Brave Search",link.receive(p.ERROR,4).payload)
if __name__=="__main__":unittest.main()
