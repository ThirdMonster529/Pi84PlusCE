# Power protection and physical power switches

> **IMPORTANT — NEVER POWER OFF DURING AN UPDATE.** Removing power, unplugging
> the USB cable, or letting the battery run flat while Pi84 is downloading,
> verifying, installing or restarting can corrupt the microSD card or interrupt
> a calculator archive write. Recovery is not guaranteed. Keep power stable
> until the new version reconnects and completes the update.

## Normal use

- The simplest hardware option is a DC-rated switch in series with the positive
  supply **before the Pi's 5 V boost converter**, not a GPIO output or ground
  wire. This also stops the converter's standby draw. Match the switch,
  wiring and converter to peak current, protect the battery, insulate all
  joints and avoid shorts. Ensure the Pi cannot still receive power from a USB
  connection or another source; verify the actual off current and voltage.
  No physical wiring or battery safety is validated by this software.
- Before turning off the switch, use **MODE > Pi power menu > Shut down**.
  A shutdown request is not confirmation that Linux has finished. Wait for
  the Pi to finish its shutdown; confirm from a console or an independently
  verified activity/power indicator if uncertain. A USB disconnect alone
  does not establish that the system is halted. The next power-on is a cold
  boot, not a USB wake-from-sleep.
- A physical switch cannot be blocked by software. The app warns about known
  background Pi update activity while connected to a compatible Pi; the
  standalone updater warns during the calculator update. No warning is not
  proof that power can safely be removed: disconnected checks, boot, file
  writes, Wi-Fi setup and older components can be active without a banner.
- After the signed v0.4.8 release, manually transfer its **P84UPD.8xp** with
  TI Connect CE while the updater and Pi84 app are closed. The existing
  calculator OTA updates the chat slot, not the independently installed
  updater. Keep the working launcher and slots. A v0.4.7 calculator will not
  show the new background warning until its chat slot is updated.

## Storage safeguards in v0.4.8

Pi84 flushes new configuration, appearance and update records before publishing
them, synchronizes directory entries, and uses SQLite's EXTRA synchronous mode.
The updated stable bootstrap flushes staged files and the activation records and
keeps the existing signed manifest, trust pin and recovery design. These changes
reduce exposure to sudden shutdowns; microSD firmware and failing media can
still lose data. Recently entered or in-flight work may not be saved.

The refreshed service unit uses bounded RAM-backed temporary directories
(/tmp: 48 MiB, /var/tmp: 8 MiB; allocated on demand). The signed runtime OTA
does not replace the locally installed stable bootstrap or service unit.
Existing installations must upgrade these separately, using the **reviewed,
matching release source**, with the root filesystem writable:

```sh
cd /path/to/reviewed/Pi84/pi
sudo bash upgrade-bootstrap.sh
sudo systemctl status pi84 --no-pager
cd /opt/pi84-current
sudo python3 -m pi84 --update-status
```

A full local installer upgrade is another option. Back up data and ensure
stable power first. Do not blindly run an unreviewed script from a fork.

## Optional RAM-only diagnostic journal

From the matching release's Pi source directory, run:

```sh
sudo bash power-protection.sh status
sudo bash power-protection.sh ram-logs
```

The latter sets a system-wide systemd journal configuration using volatile
storage, a 16 MiB runtime limit and 32 MiB runtime free-space target; future
logs are not retained across a reboot. Existing disk logs are not deleted.
This is optional (it makes troubleshooting power failures harder). Revert
the Pi84-managed setting with `sudo bash power-protection.sh restore-logs`.
It is not a guarantee that all other programs avoid writing to the card.

## Advanced: optional read-only root protection

**Do not enable Raspberry Pi OS's root overlay on the current installation
without first preparing persistent storage.** Otherwise an update, newly
saved chats and Wi-Fi changes could silently disappear on restart. Pi84
v0.4.8 refuses to start on an unprepared protected root rather than pretending
that temporary writes are saved. This is not enabled by default, and there
is no automatic repartitioning or formatting.

For advanced deployments, first make a complete SD image backup and use a
local console with a spare SD card for testing. Prepare a separate **writable
ext4** partition/volume (on another drive or an existing separate partition
on the SD), and mount it at /mnt/pi84-persist using its verified filesystem
UUID. Do not format or resize a device that contains data you need. Stop Pi84
and NetworkManager during the initial copy; stopping NetworkManager disconnects
SSH. Use a local console, not a remote session.

Preserve permissions, ownership, hidden files and symlinks when copying the
following directory trees (for example with `cp -a` from an offline system):

| Existing location | Destination on persistent volume |
| --- | --- |
| /opt | /mnt/pi84-persist/opt |
| /var/lib/pi84 | /mnt/pi84-persist/pi84 |
| /etc/NetworkManager/system-connections | /mnt/pi84-persist/connections |
| /var/lib/NetworkManager | /mnt/pi84-persist/NetworkManager |

Add a UUID mount and bind mounts to /etc/fstab on the writable base system
(replace the placeholder with the actual verified UUID). Create mount
directories first; use the existing directories as bind targets. Do not add
`nofail` to these required mounts:

```fstab
UUID=YOUR_REAL_UUID /mnt/pi84-persist ext4 defaults 0 2
/mnt/pi84-persist/opt /opt none bind,x-systemd.requires-mounts-for=/mnt/pi84-persist 0 0
/mnt/pi84-persist/pi84 /var/lib/pi84 none bind,x-systemd.requires-mounts-for=/mnt/pi84-persist 0 0
/mnt/pi84-persist/connections /etc/NetworkManager/system-connections none bind,x-systemd.requires-mounts-for=/mnt/pi84-persist 0 0
/mnt/pi84-persist/NetworkManager /var/lib/NetworkManager none bind,x-systemd.requires-mounts-for=/mnt/pi84-persist 0 0
```

Review the fstab and test a reboot **before** enabling root overlay. Confirm
all four bind targets resolve to the intended writable ext4 volume using
`findmnt --target /opt` and the other paths; confirm the trusted OTA key,
active runtime, chat history and saved Wi-Fi settings survived. Verify this
from a local host console (the Pi84 service's ProtectSystem setting can
make /etc read-only in its private namespace).

Then, if supported by the installed Raspberry Pi OS version, use the local
`sudo raspi-config` overlay-filesystem option and write-protect the boot
partition. Reboot and check `sudo python3 -m pi84 --update-status` from
/opt/pi84-current: `power_storage` must show `protected_root` and `ready: true`.
Check the actual mounts again. Test settings, a throwaway conversation, an
orderly shutdown and a reboot on the spare card before deploying. If mounts
are wrong, correct them locally with root overlay disabled. No live
power-cut hardware test has been performed by the project on this candidate.

Only the root/boot protection is read-only; the dedicated state remains
writable, and sudden power removal can damage it or the SD controller.
Swap and other writable mounts can also generate writes. Do not blindly
disable swap on a RAM-limited Pi Zero W. OS updates, new packages, service
unit/bootstrap updates or edits to the base configuration require disabling
root overlay, rebooting, doing the reviewed maintenance, and re-enabling it
after verifying the persistent mounts. Signed runtime OTA can continue on
the persistent /opt and /var/lib/pi84 volumes without unprotecting the root.

Reference: [Raspberry Pi OS documentation](https://www.raspberrypi.com/documentation/computers/configuration.html).
