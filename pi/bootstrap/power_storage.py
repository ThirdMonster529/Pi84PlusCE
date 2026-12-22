"""Read-only-root compatibility checks (no mounts, edits or disk formatting).
A RAM overlay alone loses user data and active OTA slots on every restart.
A dedicated persistent ext4 volume must back the paths before enabling it.
"""
import json
import subprocess
import sys
from pathlib import Path

PERSISTENT = ("/opt", "/opt/pi84-bootstrap", "/opt/pi84-runtime",
              "/var/lib/pi84", "/etc/NetworkManager/system-connections",
              "/var/lib/NetworkManager")


def mount_info(path):
    result = subprocess.run(["findmnt", "--noheadings", "--raw", "--output", "FSTYPE,OPTIONS",
                             "--target", str(path)], capture_output=True, text=True, timeout=5, check=True)
    kind, options = result.stdout.strip().split(None, 1)
    return kind, frozenset(options.split(","))


def inspect(probe=mount_info, paths=PERSISTENT):
    try:
        root_kind, root_opts = probe("/")
        if root_kind != "overlay" and "rw" in root_opts:
            return {"mode": "standard", "ready": True}
        failures = []
        for name in paths:
            try:
                kind, opts = probe(name)
                # ProtectSystem=full can remount /etc read-only in this
                # service's namespace; NetworkManager writes from its own.
                if kind != "ext4" or ("rw" not in opts and not name.startswith("/etc/")):
                    failures.append(name)
            except (OSError, ValueError, subprocess.SubprocessError):
                failures.append(name)
        return {"mode": "protected_root", "ready": not failures, "missing_persistent_paths": failures}
    except (OSError, ValueError, subprocess.SubprocessError):
        return {"mode": "unknown", "ready": False, "missing_persistent_paths": ["/"]}


def require_persistent():
    status = inspect()
    if not status["ready"]:
        raise RuntimeError("Pi84 refuses volatile storage; see docs/POWER-PROTECTION.md: "
                           + ", ".join(status.get("missing_persistent_paths", [])))
    return status


def require_maintenance():
    """APT, unit and bootstrap installation must happen without RAM overlay."""
    status = inspect()
    if status["mode"] != "standard":
        raise RuntimeError("Disable the read-only root overlay and reboot before local installation/maintenance.")


if __name__ == "__main__":
    if sys.argv[1:] == ["--maintenance"]:
        try:
            require_maintenance()
        except RuntimeError as exc:
            print(exc, file=sys.stderr)
            sys.exit(1)
    elif not sys.argv[1:]:
        state = inspect()
        print(json.dumps(state, indent=2))
        sys.exit(0 if state["ready"] else 1)
    else:
        sys.exit("Usage: power_storage.py [--maintenance]")
