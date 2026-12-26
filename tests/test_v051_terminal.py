"""SSH UI and stream regression tests. Uses real isolated PTYs, no network or login secrets."""
import os
import pty
import struct
import subprocess
import tempfile
import termios
import threading
import time
import tty
import unittest
import importlib.util
from unittest.mock import MagicMock, patch
from pathlib import Path
from pi84 import terminal, protocol, platform_apps

ROOT=Path(__file__).resolve().parents[1]

class StreamTests(unittest.TestCase):
    def test_split_crlf_and_ansi(self):
        t=terminal.Transcript()
        self.assertEqual(t.feed(b"pi@pi:~$\r"),b"pi@pi:~$\n")
        self.assertEqual(t.feed(b"\n\x1b[3"),b"")
        self.assertEqual(t.feed(b"1mnew\x1b]0;hidden"),b"new")
        self.assertEqual(t.feed(b" title\x07 prompt"),b" prompt")
    def test_empty_submit_with_echo(self):
        t=terminal.Transcript()
        self.assertEqual(t.feed(b"pi@pi:~$ ")+t.submitted(True)+t.feed(b"\r")+t.feed(b"\npi@pi:~$ "),b"pi@pi:~$ \npi@pi:~$ ")
    def test_empty_submit_without_echo(self):
        t=terminal.Transcript()
        self.assertEqual(t.feed(b"pi@pi:~$ ")+t.submitted(True)+t.feed(b"pi@pi:~$ "),b"pi@pi:~$ \npi@pi:~$ ")
    def test_password_prompt_split(self):
        t=terminal.Transcript()
        t.feed(b"[sudo] pass")
        self.assertFalse(t.wants_secret())
        t.feed(b"word for pi: ")
        self.assertTrue(t.wants_secret())
        t.submitted(True)
        self.assertFalse(t.wants_secret())
        t.feed(b"\r\npi@pi:~$ ")
        self.assertFalse(t.wants_secret())
    def test_ordinary_output_remains_visible(self):
        t=terminal.Transcript()
        self.assertEqual(t.feed(b"pi@pi:~$ ")+t.submitted(False)+t.feed(b"hostname\r\npi\r\npi@pi:~$ "),b"pi@pi:~$ hostname\npi\npi@pi:~$ ")
    def test_prompt_tail_bounded(self):
        t=terminal.Transcript();t.feed(b"a"*100000)
        self.assertLessEqual(len(t.tail),256)

class PTYTests(unittest.TestCase):
    def setUp(self):
        self.master,self.slave=pty.openpty()
        os.set_blocking(self.master,False);os.set_blocking(self.slave,False)
        self.t=terminal.Terminal.__new__(terminal.Terminal)
        self.t.fd=self.master;self.t.proc=MagicMock();self.t.proc.poll.return_value=None
        self.t.temp=None;self.t.last_input=time.monotonic();self.t.transcript=terminal.Transcript()
        self.cancel=threading.Event()
    def tearDown(self):
        if self.t.fd is not None:os.close(self.t.fd);self.t.fd=None
        os.close(self.slave)
    def test_authentication_flags_and_hidden_input(self):
        self.assertEqual(self.t.flags(),terminal.SECRET)
        result=self.t.exchange(1,b"not-sent",self.cancel,expected=terminal.SECRET)
        self.assertIn(b"prompt changed",result)
        with self.assertRaises(BlockingIOError):os.read(self.slave,100)
        attrs=termios.tcgetattr(self.slave);attrs[3]&=~termios.ECHO
        termios.tcsetattr(self.slave,termios.TCSANOW,attrs)
        os.write(self.slave,b"Password: ")
        self.assertEqual(self.t.exchange(2,b"",self.cancel)[:2],bytes((1,terminal.READY|terminal.SECRET)))
        result=self.t.exchange(1,b"test-only",self.cancel,expected=terminal.READY|terminal.SECRET)
        self.assertNotIn(b"test-only",result)
        self.assertEqual(os.read(self.slave,100),b"test-only\n")
        # OpenSSH puts its client PTY into raw mode after authentication.
        tty.setraw(self.slave)
        os.write(self.slave,b"\r\npi@pi:~$ ")
        self.assertEqual(self.t.exchange(2,b"",self.cancel)[:2],bytes((1,terminal.READY|terminal.AUTH)))
    def test_stale_password_not_sent_to_shell(self):
        tty.setraw(self.slave)
        self.t.transcript.feed(b"pi@pi:~$ ")
        result=self.t.exchange(1,b"stale-test-password",self.cancel,expected=terminal.READY|terminal.SECRET)
        self.assertIn(b"prompt changed",result)
        self.assertNotIn(b"stale-test-password",result)
        with self.assertRaises(BlockingIOError):os.read(self.slave,100)
    def test_pending_password_prompt_blocks_stale_visible_command(self):
        tty.setraw(self.slave)
        os.write(self.slave,b"[sudo] password for pi: ")
        result=self.t.exchange(1,b"hostname",self.cancel,expected=terminal.READY|terminal.AUTH)
        self.assertIn(b"prompt changed",result)
        self.assertEqual(result[1],terminal.READY|terminal.AUTH|terminal.SECRET)
        with self.assertRaises(BlockingIOError):os.read(self.slave,100)
    def test_empty_line_transmitted_and_displayed(self):
        tty.setraw(self.slave)
        self.t.transcript.feed(b"pi@pi:~$ ")
        result=self.t.exchange(1,b"",self.cancel,expected=terminal.READY|terminal.AUTH)
        self.assertEqual(result[2:],b"\n")
        self.assertEqual(os.read(self.slave,100),b"\n")
        os.write(self.slave,b"\r\npi@pi:~$ ")
        self.assertEqual(self.t.exchange(2,b"",self.cancel)[2:],b"pi@pi:~$ ")
    def test_poll_never_waits_for_output(self):
        tty.setraw(self.slave)
        start=time.monotonic()
        for _ in range(50):self.t.exchange(2,b"",self.cancel)
        self.assertLess(time.monotonic()-start,.4)
    def test_bounded_output(self):
        tty.setraw(self.slave)
        os.write(self.slave,b"x"*3000)
        a=self.t.exchange(2,b"",self.cancel)
        self.assertLessEqual(len(a),902)
        self.assertGreater(len(self.t.exchange(2,b"",self.cancel)),2)

class NativeUI(unittest.TestCase):
    def test_editor_not_blocked_by_poll_and_password_transitions(self):
        code=r"""
#include <assert.h>
#include "terminal_ui.h"
int main(void){
    term_ui_t s;
    term_reset(&s);
    assert(!term_enter(&s));
    assert(!term_status(&s,1,TERM_READY|TERM_SECRET));
    s.inflight=TERM_POLL;
    assert(term_enter(&s)&&s.editing&&s.mask);
    assert(term_enter(&s)&&s.pending==TERM_SEND&&!s.editing);
    assert(term_status(&s,1,TERM_READY|TERM_AUTH)); /* wipe pending password */
    assert(s.pending==TERM_IDLE);
    assert(term_enter(&s)&&s.editing&&!s.mask);
    assert(!term_status(&s,1,TERM_READY|TERM_AUTH)); /* no poll reset */
    assert(s.editing&&!s.mask);
    assert(term_enter(&s)&&s.pending==TERM_SEND);
    term_sent(&s,TERM_SEND);
    assert(s.pending==TERM_IDLE&&!term_enter(&s)); /* no double submit */
    s.inflight=TERM_IDLE;
    assert(term_enter(&s)&&!s.mask);
    assert(term_status(&s,1,TERM_READY|TERM_AUTH|TERM_SECRET));
    assert(!s.editing);
    assert(term_enter(&s)&&s.mask);
    assert(term_status(&s,0,TERM_SECRET));
    assert(!s.editing&&s.pending==TERM_IDLE);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as d:
            source=Path(d)/"test.c";source.write_text(code)
            src=ROOT/"calculator/src";out=Path(d)/"test"
            subprocess.run(["cc","-std=c99","-Wall","-Werror","-I",str(src),str(source),str(src/"terminal_ui.c"),"-o",str(out)],check=True)
            subprocess.run([str(out)],check=True)

@unittest.skipUnless(importlib.util.find_spec("serial"),"pyserial required for USB PTY integration")
class WireTests(unittest.TestCase):
    def test_new_and_old_headers_and_removed_apps(self):
        from test_ota_v031 import PTY
        p=protocol
        for version,kind,expected in ((0x500,p.TERMINAL_TEXT,b"\x01test"),(0x501,p.TERMINAL_STATE,b"\x01\x05test")):
            with tempfile.TemporaryDirectory() as d, PTY(d) as link,patch("pi84.service.ssh_terminal.Terminal") as ctor:
                fake=ctor.return_value
                fake.exchange.return_value=b"\x01\x05test"
                fake.last_input=time.monotonic()
                link.receive(p.FEATURES,0)
                link.send(p.UPDATE_REPORT,0,struct.pack("<BIBBI",0,version,0,0,0))
                link.receive(p.UPDATE_REPORT_OK,0);link.receive(p.FEATURES,0)
                link.send(p.TERMINAL,1,b"\0")
                self.assertEqual(link.receive(kind,1).payload,expected)
                link.receive(p.DONE,1)
                if version==0x501:
                    link.send(p.TERMINAL,2,b"\x05\x05hostname")
                    link.receive(kind,2);link.receive(p.DONE,2)
                    self.assertEqual(fake.exchange.call_args.args[:2],(1,b"hostname"))
                    self.assertEqual(fake.exchange.call_args.kwargs["expected"],5)
                link.send(p.TERMINAL,3,b"\x03")
                link.receive(kind,3);link.receive(p.DONE,3)
                link.send(p.GRAPH,4,b"x")
                self.assertIn(b"Unknown command",link.receive(p.ERROR,4).payload)
                link.send(p.TOOL_LIST,5,struct.pack("<BH",9,0)+b"query")
                self.assertIn(b"App or tool request rejected",link.receive(p.ERROR,5).payload)
if __name__=="__main__":unittest.main()
