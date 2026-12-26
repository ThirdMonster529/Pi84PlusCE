"""Virtual native app flow, private dashboard setup, and isolation tests."""
import json
import os
import struct
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, MagicMock
from pi84 import app_setup, community as c, official_apps as o, mail_client, dashboard, protocol as p

class Virtual:
    def __init__(self,root,version=0x701):
        self.cfg=SimpleNamespace(path=root/"config.json")
        self.reported_slot=(0,version);self.frames=[]
    def emit(self,*args):self.frames.append(args)
    def request(self,kind,data):
        self.frames.clear()
        c.action(self,p.Frame(p.TOOL_ACTION,1),threading.Event(),kind,data)
        return next((x[2].decode("ascii") for x in reversed(self.frames) if x[0]==p.TOOL_TEXT),"")
    def panel(self,kind):
        self.frames.clear();c.panel(self,p.Frame(p.TOOL_LIST,1),threading.Event(),kind,0)

class Native(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.v=Virtual(self.root);self.store=c.store_for(self.v)
    def install(self,identifier):
        it=next(x for x in o.ITEMS if x["id"]=="official-"+identifier)
        self.store.set_official(it,True);self.v.panel(c.MY_APPS)
        key=next(k for k,row in self.v.app_rows.items() if row==it)
        self.v.request(c.RUN,struct.pack("<I",key))
        return self.v.app_game
    def test_launcher_does_not_call_network_and_icons(self):
        self.store.install(c.CATALOG[0])
        with patch.object(c.Store,"refresh",side_effect=AssertionError("network")),patch.object(c.Store,"refresh_v2",side_effect=AssertionError("network")):
            self.v.panel(c.MY_APPS)
            self.assertEqual(len(self.v.app_rows),1)
            self.assertEqual(self.v.frames[-1][2][0],5)
            self.assertEqual(len(self.v.frames[-1][2]),66)
            self.v.request(c.RUN,struct.pack("<I",1))
            self.assertIsInstance(self.v.app_game,c.Game)
    def test_phone_setup_actionable_error_and_back(self):
        g=self.install("messages")
        self.assertTrue(any(x[0]==p.APP_VIEW and x[2][0]==4 for x in self.v.frames))
        txt=self.v.request(c.SELECT,b"\x00")
        self.assertIn("Select a paired phone",txt)
        self.assertNotIn("Invalid calculator request",txt)
        self.v.request(c.NATIVE_BACK,b"")
        self.assertIsNone(g.result)
        self.assertIn("New message",g.view()[2])
    def test_select_phone_by_name(self):
        self.v.panel(c.BLUETOOTH)
        rows=[{"name":"Phone","address":"C8:89:F3:65:17:D0"}]
        with patch.object(o,"phone",return_value=rows):
            self.v.request(c.SELECT,b"\x00");self.assertIn("Phone",self.v.app_game.view()[2])
            self.assertIn("Phone selected",self.v.request(c.SELECT,b"\x00"))
        self.assertEqual(app_setup.read(self.root,"phone")["address"],rows[0]["address"])
    def test_inbox_stable_handle_and_reply_confirm(self):
        g=self.install("messages")
        with patch.object(o,"phone",side_effect=[[{"handle":"message001","sender":"+15551234567","preview":"hello"}],{"sender":"+15551234567","text":"hello"},True]) as calls:
            self.v.request(c.SELECT,b"\x00");self.assertIn("+15551234567",g.view()[2])
            self.v.request(c.SELECT,b"\x00")
            self.assertEqual(calls.call_args.kwargs["handle"],"message001")
            self.v.request(c.SELECT,b"\x01");self.v.request(c.INPUT,b"Hello back")
            self.assertEqual(calls.call_count,2)
            self.v.request(c.SELECT,b"\x00")
            self.assertEqual(calls.call_count,3)
            self.assertIn("not confirmed",g.result);self.v.request(c.NATIVE_BACK,b"")
            self.assertEqual(calls.call_count,3)
    def test_email_compose_confirm_and_back(self):
        app_setup.save(self.root,"email",{"provider":"icloud","username":"test@example.com","password":"private-test-password"})
        g=self.install("email")
        with patch.object(mail_client,"send",return_value="Submitted to mail server.") as send:
            self.v.request(c.SELECT,b"\x01")
            for text in (b"recipient@example.com",b"Subject",b"hello"): self.v.request(c.INPUT,text)
            send.assert_not_called()
            self.v.request(c.SELECT,b"\x00");send.assert_called_once_with(self.root,"recipient@example.com","Subject","hello")
            self.v.request(c.NATIVE_BACK,b"");send.assert_called_once()
    def test_dashboard_config_no_secret_echo_and_tls(self):
        app_setup.save(self.root,"email",{"provider":"icloud","username":"user@example.com","password":"SECRET_DO_NOT_ECHO"})
        cfg=app_setup.read(self.root,"email")
        self.assertEqual((cfg["host"],cfg["smtp"],cfg["port"]),("imap.mail.me.com","smtp.mail.me.com",587))
        self.assertEqual((self.root/"official-email.json").stat().st_mode&0o777,0o600)
        self.assertNotIn("SECRET_DO_NOT_ECHO",dashboard.official_page(self.root,"csrf"))
        self.assertIn("App-specific password",dashboard.official_page(self.root,"csrf"))
        with self.assertRaises(ValueError):app_setup.save(self.root,"email",{"provider":"other","host":"bad://host","smtp":"smtp.example.com","username":"x@y","password":"test"})
        with patch.object(mail_client.smtplib,"SMTP") as smtp:
            mail_client.send(self.root,"to@example.com","subject","hello")
            inst=smtp.return_value.__enter__.return_value
            inst.starttls.assert_called_once();inst.send_message.assert_called_once()
            self.assertTrue(inst.starttls.call_args.kwargs["context"].check_hostname)
    def test_no_wiki_and_legacy_wire(self):
        self.assertNotIn("official-wiki",self.store.all_catalog())
        self.v.reported_slot=(0,0x700)
        self.install("weather")
        self.assertEqual(self.v.frames[0][2],b"\x02\x00")
    def test_forget_and_storage(self):
        app_setup.save(self.root,"chess",{"token":"testtoken"})
        app_setup.forget(self.root,"chess")
        self.assertEqual(app_setup.read(self.root,"chess"),{})
        self.assertIn("500 MB",dashboard.storage_page(self.root,0))
        self.assertIn("Messages",dashboard.help_page())
    def test_no_native_privilege_from_sdk(self):
        from pi84 import sdk2
        from test_v070_sdk2 import example
        with self.assertRaises(ValueError):sdk2.validate(example(id="official-email"))
        with self.assertRaises(ValueError):sdk2.validate(example(permissions=["owner-email"]))
    def test_helper_private_home_no_raw_exception(self):
        app_setup.save(self.root,"phone",{"address":"C8:89:F3:65:17:D0"})
        def run(*a,**kw):
            env=kw["env"];self.assertTrue(Path(env["HOME"]).is_dir());self.assertEqual(env["XDG_CACHE_HOME"],env["HOME"])
            return SimpleNamespace(returncode=0,stdout=b'{"result":true}')
        with patch.object(o.subprocess,"run",side_effect=run):
            self.assertTrue(o.phone(self.root,"send",to="+15551234567",text="test"))

if __name__=="__main__":unittest.main()

class Wire(unittest.TestCase):
    def test_native_bluetooth_frames_and_safe_error_through_serial(self):
        from test_ota_v031 import PTY
        with tempfile.TemporaryDirectory() as d, PTY(d) as link:
            link.receive(p.FEATURES,0)
            link.send(p.UPDATE_REPORT,0,struct.pack("<BIBBI",0,0x701,0,0,0))
            link.receive(p.UPDATE_REPORT_OK,0);link.receive(p.FEATURES,0)
            link.send(p.TOOL_LIST,10,struct.pack("<BH",c.BLUETOOTH,0))
            self.assertEqual(link.receive(p.APP_VIEW,10).payload[0],4)
            link.receive(p.DONE,10)
            with patch.object(o,"phone",side_effect=o.AppError("Bluetooth unavailable or timed out. Check phone before retrying.")):
                link.send(p.TOOL_ACTION,11,bytes((c.SELECT,0)))
                self.assertIn(b"Bluetooth unavailable",link.receive(p.TOOL_TEXT,11).payload)
                self.assertEqual(link.receive(p.APP_VIEW,11).payload[0],4)
                link.receive(p.DONE,11)
