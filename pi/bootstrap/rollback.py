"""Explicit previous-runtime selection. Installed stable bootstrap owns activation."""
from pathlib import Path
import ota
import os, stat

PREVIOUS=ota.STATE/"ota-previous.json"

def remember(old,new,path=PREVIOUS):
    a,b=ota.current_version(old),ota.current_version(new)
    if ota.version_number(a)<ota.version_number(b):
        ota.atomic_json(path,{"previous":a,"current":b})

def candidate(runtime,releases=ota.RELEASES,path=PREVIOUS):
    r=ota.read_json(path,{})
    current=ota.current_version(runtime)
    if not isinstance(r,dict) or r.get("current")!=current: return None
    previous=r.get("previous")
    try:
        if ota.version_number(previous)>=ota.version_number(current):return None
        target=Path(releases)/previous
        if target.is_symlink() or target.resolve().parent!=Path(releases).resolve():return None
        st=target.stat()
        if st.st_uid!=os.geteuid() or st.st_mode & (stat.S_IWGRP|stat.S_IWOTH):return None
        for member in target.rglob("*"):
            if member.is_symlink() or member.stat().st_uid!=os.geteuid() or member.stat().st_mode & (stat.S_IWGRP|stat.S_IWOTH):return None
        if ota.current_version(target)!=previous:return None
    except (ValueError,TypeError,OSError):return None
    return target
