"""Opt-in local configuration, no network clients or secrets exposed to the UI."""
import os
import re
import stat
import pwd
from pathlib import Path

USER=re.compile(r"[a-z_][a-z0-9_-]{0,31}")
def secret(path,limit=512):
    try:
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        try:
            s=os.fstat(fd)
            if not stat.S_ISREG(s.st_mode) or s.st_uid!=0 or s.st_mode&0o077 or s.st_nlink!=1 or s.st_size>limit:return ""
            return os.read(fd,limit+1).decode("ascii").strip()
        finally:os.close(fd)
    except (OSError,UnicodeError):return ""

def login_user(value):
    if not USER.fullmatch(value):raise ValueError("Invalid local username.")
    try:entry=pwd.getpwnam(value)
    except KeyError as exc:raise ValueError("No such local user.") from exc
    if entry.pw_uid<1000 or entry.pw_shell.endswith(("nologin","false")):raise ValueError("Choose a non-root, interactive user.")
    return value

def main():
    import argparse,getpass,tempfile
    from .durability import replace_synced,sync_dir
    p=argparse.ArgumentParser(description="Configure optional Pi84 platform apps locally.")
    p.add_argument("action",choices=["search","terminal","disable-search","disable-terminal"])
    p.add_argument("user",nargs="?")
    a=p.parse_args()
    if os.geteuid()!=0:p.error("Run with sudo.")
    folder=Path("/var/lib/pi84")
    path=folder/("search-token" if a.action.endswith("search") else "terminal-user")
    if a.action.startswith("disable"):
        print("Disabling app. Restart Pi84 to close any active session.")
        path.unlink(missing_ok=True);sync_dir(folder);return
    if a.action=="terminal":
        try:value=login_user(a.user or "")
        except ValueError as exc:p.error(str(exc))
    else:
        value=getpass.getpass("Brave Search API token (not echoed): ").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,200}",value):p.error("Invalid token format.")
    fd,tmp=tempfile.mkstemp(prefix=".app-",dir=folder)
    try:
        with os.fdopen(fd,"w") as f:f.write(value+"\n");f.flush();os.fsync(f.fileno())
        replace_synced(tmp,path)
    finally:
        Path(tmp).unlink(missing_ok=True)
    print("Saved. No secret will be returned to the calculator.")
if __name__=="__main__":main()
