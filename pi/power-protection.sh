#!/bin/bash
# Optional local administration tools. No partitioning, formatting or enabling
# root overlay remotely. Keep logs volatile only if the owner opts in.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
case "${1:-status}" in
  status)
    python3 -E -B pi84/power_storage.py
    ;;
  ram-logs|restore-logs)
    [[ $EUID == 0 ]] || { echo "Run with sudo."; exit 1; }
    python3 -E -B pi84/power_storage.py --maintenance
    file=/etc/systemd/journald.conf.d/90-pi84-volatile.conf
    marker="# Pi84-managed optional volatile logs"
    if [[ -e "$file" || -L "$file" ]]; then
      [[ ! -L "$file" ]] && grep -Fxq "$marker" "$file" || {
        echo "Refusing to modify an unrelated journald configuration."; exit 1;
      }
    fi
    if [[ "$1" == ram-logs ]]; then
      install -d -m 0755 /etc/systemd/journald.conf.d
      temp=$(mktemp /etc/systemd/journald.conf.d/.pi84-XXXXXX)
      trap 'rm -f -- "$temp"' EXIT
      printf '%s\n' "$marker" '[Journal]' 'Storage=volatile' 'RuntimeMaxUse=16M' 'RuntimeKeepFree=32M' > "$temp"
      chmod 0644 "$temp"
      sync -f "$temp"
      mv "$temp" "$file"
    else
      rm -f -- "$file"
    fi
    sync -f /etc/systemd
    systemctl restart systemd-journald.service
    echo "Journal setting changed. Existing persistent logs are not deleted. Reboot and check journal behavior."
    ;;
  *) echo "Usage: bash power-protection.sh [status|ram-logs|restore-logs]"; exit 2 ;;
esac
