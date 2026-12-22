"""Explicit opt-in authenticated loopback SSH, not a root USB command bridge."""
import os
import pty
import fcntl
import termios
import struct
import subprocess
import tempfile
import time
import re
from pathlib import Path
from .platform_apps import secret,login_user
from .groq import APIError

HOST_KEY=Path("/etc/ssh/ssh_host_ed25519_key.pub")
def ssh_args(user,known):
    # All options fixed; input to SSH passes via PTY, never to a shell here.
    return ["/usr/bin/setsid","--ctty","/usr/bin/ssh","-F","/dev/null","-tt",
            "-o","StrictHostKeyChecking=yes","-o","UserKnownHostsFile="+str(known),
            "-o","GlobalKnownHostsFile=/dev/null","-o","HostKeyAlgorithms=ssh-ed25519",
            "-o","IdentityAgent=none","-o","PubkeyAuthentication=no","-o","GSSAPIAuthentication=no",
            "-o","PreferredAuthentications=keyboard-interactive,password","-o","NumberOfPasswordPrompts=2",
            "-o","ForwardAgent=no","-o","ForwardX11=no","-o","ClearAllForwardings=yes",
            "-o","PermitLocalCommand=no","-o","EscapeChar=none","-o","ConnectTimeout=5",
            "-o","ServerAliveInterval=15","-o","ServerAliveCountMax=2","-l",user,"127.0.0.1"]

READY, SECRET, AUTH = 1, 2, 4
# A post-login program may turn its remote PTY echo off. The SSH client
# cannot expose that remote flag: recognise common text prompts, and let
# the calculator owner explicitly mask unfamiliar prompts.
SECRET_PROMPT = re.compile(rb"(?:password|passphrase|passcode|verification code|one.time code|otp|pin|secret|token)[^:\n]{0,96}:\s*$", re.I)

class Transcript:
    """Stateful text-only stream sanitizer; persists across USB poll chunks."""
    def __init__(self):
        self.escape=0
        self.cr=False
        self.skip_newline=False
        self.tail=b""

    def _remember(self, data):
        if data:
            self.tail=(self.tail+data).rsplit(b"\n",1)[-1][-256:]

    def submitted(self, separate):
        # Empty lines and hidden prompts need a line break even if server
        # echo is off. Consume one matching remote line break, if present.
        if not separate:return b""
        self.skip_newline=True
        self.tail=b""
        return b"\n"

    def feed(self,data):
        out=bytearray()
        for c in data:
            if self.escape:
                if self.escape==1: # ESC
                    self.escape=2 if c==91 else 3 if c in (93,80,94,95,88) else 0
                elif self.escape==2: # CSI
                    if 64<=c<=126:self.escape=0
                elif self.escape==3: # OSC/DCS/string
                    if c==7:self.escape=0
                    elif c==27:self.escape=4
                elif self.escape==4:
                    self.escape=0 if c==92 else 3
                continue
            if c==27:self.escape=1;continue
            if c==10 and self.cr:
                self.cr=False
                continue
            self.cr=c==13
            if c in (10,13):c=10
            elif c==8:continue
            elif not 32<=c<=126:c=32
            if self.skip_newline:
                self.skip_newline=False
                if c==10:continue
            out.append(c)
        result=bytes(out)
        self._remember(result)
        return result

    def wants_secret(self):
        return bool(SECRET_PROMPT.search(self.tail))

def clean(data):
    return Transcript().feed(data)

class Terminal:
    def __init__(self,folder):
        self.proc=None;self.fd=None;self.temp=None;self.last_input=time.monotonic();self.transcript=Transcript()
        try:user=login_user(secret(folder/"terminal-user"))
        except ValueError as exc:raise APIError("Terminal disabled. Enable a local SSH user first.") from exc
        try:
            key=HOST_KEY.read_text().split()
            if len(key)<2 or key[0]!="ssh-ed25519" or not re.fullmatch(r"[A-Za-z0-9+/=]+",key[1]):raise ValueError("Host key missing.")
            self.temp=tempfile.TemporaryDirectory(prefix="pi84-ssh-")
            root=Path(self.temp.name);root.chmod(0o755)
            known=root/"known_hosts";known.write_text("127.0.0.1 "+key[0]+" "+key[1]+"\n");known.chmod(0o644)
            self.fd,slave=pty.openpty()
            try:
                # Keep normal PTY echo for the remote shell. OpenSSH itself
                # disables local echo while collecting authentication secrets.
                attrs=termios.tcgetattr(slave)
                attrs[3]|=termios.ECHO|termios.ICANON
                termios.tcsetattr(slave,termios.TCSANOW,attrs)
                fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack("HHHH",20,48,0,0))
                # No elevated client, no root identity, no shell or agent.
                self.proc=subprocess.Popen(ssh_args(user,known),stdin=slave,stdout=slave,stderr=slave,
                    user=65534,group=65534,extra_groups=[],cwd="/",env={"PATH":"/usr/bin:/bin","HOME":"/nonexistent","TERM":"dumb","LANG":"C"},
                    close_fds=True)
            finally:os.close(slave)
            os.set_blocking(self.fd,False)
        except (OSError,ValueError,subprocess.SubprocessError) as exc:
            self.close();raise APIError("Local SSH unavailable. Check server and host key.") from exc

    def flags(self):
        if self.fd is None:return SECRET
        try:
            mode=termios.tcgetattr(self.fd)[3]
        except (OSError,termios.error):return SECRET
        # OpenSSH switches the local tty to raw mode after authentication.
        # Before that, permit a line only at an echo-disabled auth prompt.
        authenticated=not bool(mode&termios.ICANON)
        if authenticated:
            return READY|AUTH|(SECRET if self.transcript.wants_secret() else 0)
        return SECRET|(READY if not mode&termios.ECHO else 0)

    def drain(self,limit,cancel):
        raw=bytearray()
        for _ in range(4):
            if self.fd is None or cancel.is_set() or len(raw)>=limit:break
            try:chunk=os.read(self.fd,limit-len(raw))
            except OSError:break
            if not chunk:break
            raw.extend(chunk)
        return self.transcript.feed(bytes(raw))

    def exchange(self,action,data,cancel,expected=None):
        # Read any pending output BEFORE accepting a typed line, so the
        # latest prompt/TTY state wins over a stale client-side draft.
        output=self.drain(899,cancel)
        flags=self.flags()
        if action in (1,4):
            if action==1 and (len(data)>240 or any(c<32 or c>126 for c in data)):raise ValueError("Invalid terminal line.")
            self.last_input=time.monotonic()
            if action==1 and (not flags&READY or (expected is not None and expected!=flags)):
                # Leave the session open, but never let a stale password
                # become a shell command (or vice versa).
                return bytes((1,flags))+output+b"\n[SSH prompt changed. Re-enter text.]"
            if cancel.is_set():return bytes((1,flags))+output
            try:
                raw=data+b"\n" if action==1 else b"\x03"
                if action==1:output+=self.transcript.submitted(not data or bool(flags&SECRET))
                if os.write(self.fd,raw)!=len(raw):raise OSError("Short write")
            except OSError:self.close();return bytes((0,SECRET))+output+b"\nSSH session ended."
            # A poll never sleeps or waits for output. The next poll collects
            # anything that wasn't immediately available.
            output+=self.drain(max(0,900-len(output)),cancel)
        alive=self.proc is not None and self.proc.poll() is None and time.monotonic()-self.last_input<300
        flags=self.flags() if alive else SECRET
        if not alive:self.close()
        return bytes((int(alive),flags))+output

    def close(self):
        if self.proc:
            if self.proc.poll() is None:
                self.proc.terminate()
                try:self.proc.wait(timeout=.6)
                except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait()
            self.proc=None
        if self.fd is not None:os.close(self.fd);self.fd=None
        if self.temp:self.temp.cleanup();self.temp=None
