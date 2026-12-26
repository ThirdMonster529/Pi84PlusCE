#!/bin/bash
set -euo pipefail
upgrade=0
official_key=""
if [[ $# -eq 1 && "$1" == "--upgrade" ]]; then
  upgrade=1
elif [[ $# -eq 2 && "$1" == "--official-key" ]]; then
  official_key="$(realpath -e -- "$2")"
elif [[ $# -ne 0 ]]; then
  echo "Usage: sudo bash install.sh [--upgrade | --official-key VERIFIED_PUBLIC_PEM]"; exit 2
fi
cd "$(dirname "${BASH_SOURCE[0]}")"
if [[ $EUID -ne 0 ]]; then echo "Run: sudo bash install.sh"; exit 1; fi
if ! command -v apt-get >/dev/null; then echo "Use Raspberry Pi OS Bookworm or Trixie Lite."; exit 1; fi
python3 -E -B bootstrap/power_storage.py --maintenance
echo "IMPORTANT: keep Pi and calculator powered throughout installation or updates."
apt-get update
apt-get install -y --no-install-recommends python3-serial python3-requests python3-pil bluez bluez-obexd python3-dbus python3-gi dbus network-manager dnsmasq-base ca-certificates openssl
if { ! command -v rpicam-still >/dev/null && ! command -v libcamera-still >/dev/null; } || { ! command -v rpicam-vid >/dev/null && ! command -v libcamera-vid >/dev/null; }; then
  if apt-cache show rpicam-apps-lite >/dev/null 2>&1; then
    apt-get install -y --no-install-recommends rpicam-apps-lite
  elif apt-cache show rpicam-apps >/dev/null 2>&1; then
    apt-get install -y --no-install-recommends rpicam-apps
  else
    echo "Camera package not available. Install the correct Arducam/rpicam driver separately."
  fi
fi
install -d -m 0755 /opt/pi84-runtime /opt/pi84-bootstrap
install -d -m 0700 /var/lib/pi84
systemctl stop pi84.service 2>/dev/null || true
version="$(cat VERSION)"
if [[ ! "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then echo "Invalid VERSION."; exit 1; fi
runtime="/opt/pi84-runtime/$version"
# Do not destroy an existing version or active rollback copy.
if [[ ! -d "$runtime" ]]; then
  stage="$(mktemp -d /opt/pi84-runtime/.install-XXXXXX)"
  cp -r pi84 calculator VERSION "$stage/"
  # Bytecode from a source ZIP is not a trusted part of a release.
  find "$stage/pi84" -type d -name '__pycache__' -prune -exec rm -rf -- {} +
  find "$stage/pi84" -type f \( -name '*.pyc' -o -name '*.pyo' \) -delete
  (cd "$stage" && python3 -E -B -m pi84 --self-test)
  chmod 0755 "$stage"
  sync -f "$stage"
  mv "$stage" "$runtime"
  sync -f /opt/pi84-runtime
else
  (cd "$runtime" && python3 -E -B -m pi84 --self-test)
fi
install -m 0644 bootstrap/*.py /opt/pi84-bootstrap/
rm -rf -- /opt/pi84-bootstrap/__pycache__
# Initial install or migration only: keep an existing OTA-selected runtime.
if [[ ! -L /opt/pi84-current ]]; then
  ln -s "$runtime" /opt/pi84-current
elif [[ $upgrade -eq 1 ]]; then
  # User-authorized local upgrade, not the unattended signed OTA path.
  # Preserve the previous runtime and all state. Never downgrade implicitly.
  python3 - "$runtime" <<'PYTHON'
import sys
from pathlib import Path
sys.path.insert(0,"/opt/pi84-bootstrap")
import ota
new=Path(sys.argv[1])
old=ota.CURRENT.resolve()
if ota.version_number(ota.current_version(new)) < ota.version_number(ota.current_version(old)):
    raise SystemExit("Refusing downgrade. See OTA.md for recovery.")
if ota.PENDING.exists():
    raise SystemExit("An OTA probation is pending; resolve it before manual upgrade.")
if new!=old:
    print("Previous runtime retained:",old)
    ota.activate(new)
    print("Activated local release:",new)
PYTHON
fi
install -m 0644 systemd/pi84.service /etc/systemd/system/pi84.service
install -m 0644 systemd/90-pi84.rules /etc/udev/rules.d/90-pi84.rules
udevadm control --reload-rules
systemctl enable --now NetworkManager.service
sync -f /opt
sync -f /etc/systemd/system
systemctl daemon-reload
(cd /opt/pi84-current && python3 -E -B -m pi84 --print-setup)
if [[ -n "$official_key" ]]; then
  python3 -E -B /opt/pi84-bootstrap/configure.py ThirdMonster529/Pi84PlusCE "$official_key"
fi
systemctl enable pi84.service
echo
echo "Pi84 installed. Start it when ready with: sudo systemctl start pi84"
echo "It will start automatically on every subsequent boot."
echo "If setup mode activates, SSH over the existing Wi-Fi may disconnect."
