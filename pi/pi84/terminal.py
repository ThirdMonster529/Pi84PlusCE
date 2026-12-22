"""Explicit opt-in authenticated loopback SSH, not a root USB command bridge."""
import os
import pty
import fcntl
import termios
import struct
import select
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

def clean(data):
    # Display text only: no terminal control execution, no arbitrary graphics.
    data=re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]",b"",data)
    data=data.replace(b"\r\n",b"\n").replace(b"\r",b"\n")
    return bytes(c if c==10 or 32<=c<=126 else 32 for c in data)

class Terminal:
    def __init__(self,folder):
        self.proc=None;self.fd=None;self.temp=None;self.last_input=time.monotonic()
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
                attrs=termios.tcgetattr(slave);attrs[3]&=~termios.ECHO;termios.tcsetattr(slave,termios.TCSANOW,attrs)
                fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack("HHHH",20,48,0,0))
                # No elevated client, no root identity, no shell or agent.
                self.proc=subprocess.Popen(ssh_args(user,known),stdin=slave,stdout=slave,stderr=slave,
                    user=65534,group=65534,extra_groups=[],cwd="/",env={"PATH":"/usr/bin:/bin","HOME":"/nonexistent","TERM":"dumb","LANG":"C"},
                    close_fds=True)
            finally:os.close(slave)
            os.set_blocking(self.fd,False)
        except (OSError,ValueError,subprocess.SubprocessError) as exc:
            self.close();raise APIError("Local SSH unavailable. Check server and host key.") from exc

    def exchange(self,action,data,cancel):
        if action in (1,4):
            if action==1 and (len(data)>240 or any(c<32 or c>126 for c in data)):raise ValueError("Invalid terminal line.")
            self.last_input=time.monotonic()
            try:
                raw=data+b"\n" if action==1 else b"\x03"
                if os.write(self.fd,raw)!=len(raw):raise OSError("Short write")
            except OSError:self.close();return b"\0SSH session ended."
        deadline=time.monotonic()+.18;out=bytearray()
        while self.proc and not cancel.is_set() and time.monotonic()<deadline and len(out)<900:
            if not select.select([self.fd],[],[],.04)[0]:break
            try:chunk=os.read(self.fd,900-len(out))
            except OSError:break
            if not chunk:break
            out.extend(chunk)
        alive=self.proc is not None and self.proc.poll() is None and time.monotonic()-self.last_input<300
        if not alive:self.close()
        return bytes([int(alive)])+clean(bytes(out))

    def close(self):
        if self.proc:
            if self.proc.poll() is None:
                self.proc.terminate()
                try:self.proc.wait(timeout=.6)
                except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait()
            self.proc=None
        if self.fd is not None:os.close(self.fd);self.fd=None
        if self.temp:self.temp.cleanup();self.temp=None
