#!/bin/bash
set -u
echo "=== Device / OS ==="
tr -d '\0' </proc/device-tree/model 2>/dev/null || true; echo
grep -E 'PRETTY_NAME|VERSION_CODENAME' /etc/os-release
uname -m
echo "=== Service ==="
systemctl --no-pager --full status pi84.service || true
echo "=== Network devices ==="
nmcli -t -f DEVICE,TYPE,STATE dev status || true
echo "=== Calculator CDC ports ==="
ls -l /dev/ttyACM* 2>/dev/null || echo "No ACM device. Open PI84 on the calculator and check the OTG cable."
echo "=== Camera detection ==="
if command -v rpicam-hello >/dev/null; then
  rpicam-hello --list-cameras
elif command -v libcamera-hello >/dev/null; then
  libcamera-hello --list-cameras
else
  echo "No camera tools found."
fi
echo "=== Memory ==="
free -m
echo "=== Recent Pi84 service log ==="
journalctl -u pi84 -n 40 --no-pager || true
