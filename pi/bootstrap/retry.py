"""Explicit owner-only one-shot retry of the exact locally held signed release."""
import argparse
import os
import subprocess
from pathlib import Path

import ota


def arm(version, current=ota.CURRENT, state=ota.STATE):
    state=ota.secure_dir(state)
    ota.version_number(version)
    pending=state/"ota-pending.json"
    if pending.exists() or pending.is_symlink():
        raise ValueError("Resolve pending probation first.")
    if ota.failed_version(state/"ota-failed.json") != version:
        raise ValueError("Specify the exact held version.")
    if ota.version_number(version)<=ota.version_number(ota.current_version(Path(current).resolve())):
        raise ValueError("Retry must be newer than the installed runtime.")
    if ota.load_trust(state/"ota.json",state/"ota-public.pem") is None:
        raise ValueError("Configure the official signing trust first.")
    ota.atomic_json(state/"ota-retry.json",{"version":version})


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version")
    args=parser.parse_args()
    if os.geteuid()!=0:
        parser.error("Run locally as root.")
    try:
        # Never arm while the service may be running or starting.
        status=subprocess.check_output(["/usr/bin/systemctl","show","-p","ActiveState","--value","pi84.service"],text=True,timeout=5).strip()
        if status!="inactive":
            raise ValueError("Stop pi84.service first.")
        arm(args.version)
    except (ValueError,OSError,subprocess.SubprocessError) as exc:
        parser.error(str(exc))
    print("One signed retry armed. Start pi84.service while online. The rollback floor remains.")


if __name__=="__main__":
    main()
