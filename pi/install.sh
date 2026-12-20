#!/bin/bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
if [[ $EUID -ne 0 ]]; then echo "Run: sudo bash install.sh"; exit 1; fi
if ! command -v apt-get >/dev/null; then echo "Use Raspberry Pi OS Bookworm or Trixie Lite."; exit 1; fi
apt-get update
apt-get install -y --no-install-recommends python3-serial python3-requests python3-pil network-manager dnsmasq-base ca-certificates openssl
if ! command -v rpicam-still >/dev/null && ! command -v libcamera-still >/dev/null; then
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
  (cd "$stage" && python3 -m pi84 --self-test)
  chmod 0755 "$stage"
  mv "$stage" "$runtime"
else
  (cd "$runtime" && python3 -m pi84 --self-test)
fi
cp bootstrap/*.py /opt/pi84-bootstrap/
# Initial install or migration only: keep an existing OTA-selected runtime.
if [[ ! -L /opt/pi84-current ]]; then ln -s "$runtime" /opt/pi84-current; fi
install -m 0644 systemd/pi84.service /etc/systemd/system/pi84.service
install -m 0644 systemd/90-pi84.rules /etc/udev/rules.d/90-pi84.rules
udevadm control --reload-rules
systemctl enable --now NetworkManager.service
systemctl daemon-reload
(cd /opt/pi84-current && python3 -m pi84 --print-setup)
systemctl enable pi84.service
echo
echo "Pi84 installed. Start it when ready with: sudo systemctl start pi84"
echo "It will start automatically on every subsequent boot."
echo "If setup mode activates, SSH over the existing Wi-Fi may disconnect."
