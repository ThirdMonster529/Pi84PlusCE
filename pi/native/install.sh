#!/bin/bash
# Optional native link helper; not required for regular serial OTA.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
if [[ $EUID != 0 ]]; then echo "Run with sudo."; exit 1; fi
apt-get update
apt-get install -y --no-install-recommends gcc pkg-config libticables-dev libticalcs-dev libtifiles-dev libticonv-dev libglib2.0-dev libusb-1.0-0-dev libarchive-dev
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cc -O2 -Wall -Wextra link.c $(pkg-config --cflags --libs ticalcs2 ticables2 tifiles2) -o "$tmp/pi84-native-link"
install -m 0755 "$tmp/pi84-native-link" /usr/local/sbin/pi84-native-link
echo "Native link installed (automatic writes are OFF by default)."
echo "Stop Pi84, connect the calculator at its regular home screen, then:"
echo "  cd /opt/pi84-current && sudo python3 -m pi84.native_usb --probe"
