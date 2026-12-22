#!/bin/bash
# Local installation of the fixed trust bootstrap. Not part of OTA payloads.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
[[ $EUID == 0 ]] || { echo "Run with sudo."; exit 1; }
if [[ $# -eq 0 ]]; then previous=""
elif [[ $# -eq 2 && "$1" == "--previous" && "$2" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then previous="$2"
else echo "Usage: sudo bash upgrade-bootstrap.sh [--previous VERSION]"; exit 2; fi
[[ -L /opt/pi84-current && -d /opt/pi84-bootstrap && ! -L /opt/pi84-bootstrap ]] || { echo "Install Pi84 first."; exit 1; }
python3 -E -B bootstrap/power_storage.py --maintenance
[[ ! -e /var/lib/pi84/ota-pending.json ]] || { echo "Wait for OTA probation first."; exit 1; }
# Validate explicit previous runtime before replacing the stable entry point.
python3 -E -B - "$previous" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0,str(Path("bootstrap").resolve()))
import ota
for f in Path("bootstrap").glob("*.py"):
    compile(f.read_bytes(),str(f),"exec")
# Do not change or regenerate the pinned public key.
v=sys.argv[1]
current=ota.CURRENT.resolve()
if v:
    p=ota.RELEASES/v
    if p.is_symlink() or p.resolve().parent!=ota.RELEASES.resolve():raise SystemExit("Invalid retained path")
    if ota.version_number(ota.current_version(p))>=ota.version_number(ota.current_version(current)):raise SystemExit("Previous must be older")
PY
systemctl stop pi84.service
backup="$(mktemp -d /opt/pi84-bootstrap-backup-XXXXXX)"
cp -a /opt/pi84-bootstrap/. "$backup/"
cp -a /etc/systemd/system/pi84.service "$backup/service-unit"
sync -f "$backup"
restore() {
    if [[ $? != 0 ]]; then
        echo "Bootstrap upgrade failed; restoring previous bootstrap."
        # The unit backup is kept separately from imported Python files.
        cp -a "$backup/"*.py /opt/pi84-bootstrap/
        cp -a "$backup/service-unit" /etc/systemd/system/pi84.service
        systemctl daemon-reload || true
        systemctl start pi84.service || true
    fi
}
trap restore EXIT
install -m 0644 bootstrap/*.py /opt/pi84-bootstrap/
rm -rf -- /opt/pi84-bootstrap/__pycache__

python3 -E -B - "$previous" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0,"/opt/pi84-bootstrap")
import ota,rollback
if sys.argv[1]:
    rollback.remember(ota.RELEASES/sys.argv[1],ota.CURRENT.resolve())
    if rollback.candidate(ota.CURRENT.resolve()) is None:raise SystemExit("Previous runtime did not pass ownership/path checks.")
PY
install -m 0644 systemd/pi84.service /etc/systemd/system/pi84.service
sync -f /opt
sync -f /etc/systemd/system
systemctl daemon-reload
systemctl start pi84.service
trap - EXIT
echo "Bootstrap upgraded; previous bootstrap backup: $backup"
