> **IMPORTANT — DO NOT POWER OFF DURING AN UPDATE.** Power loss during a download, installation, verification or restart can corrupt the SD card or interrupt calculator archive writes. Use stable power and let the update complete. See [Power protection](docs/POWER-PROTECTION.md) for the v0.4.8 candidate safeguards and component upgrade requirements. Signed OTA still uses the existing pinned key; see [OTA security review](docs/OTA-SECURITY.md).

# Pi84 signed over-the-air updates (v0.4.4)

## Update consent (v0.4.4)

On a v0.4.4 or newer Pi and compatible calculator app, automatic detection only
shows a centered dialog. Dismiss is preselected; LEFT/RIGHT chooses, ENTER
confirms, CLEAR dismisses. The calculator stores the highest dismissed or attempted
version, so reconnecting or opening the retained slot does not immediately offer
that same release again; a higher version can prompt. MODE > Check for update
always permits an explicit retry. The existing dedicated updater continues to
perform all transfers and uses its animated progress screen.

The v0.4.4 Pi returns no automatic offer to v0.4.2/v0.4.3 chat clients, which
previously launched the updater immediately. They can still update manually via
MODE. Legacy report-capable pre-v0.4.2 chat clients are suppressed when their
running report matches an automatic transfer request. Dedicated receiver and
legacy manual transfer paths remain compatible. These protections require the
updated Pi runtime; rolling back the Pi itself to old software also rolls back its
behavior. The separate opt-in native USB automatic sync can bypass the calculator
dialog and should stay disabled when manual consent is desired.

## Dedicated updater (v0.4.2)

Existing calculators running v0.3.1–v0.4.1 need a one-time transfer of P84UPD.8xp from the signed release, using TI Connect CE (or the existing opt-in native USB sync). The older chat app may not have sufficient RAM to receive v0.4.2 itself. Do not remove your old slots or their markers. Back up your calculator, exit Pi84, connect it to the computer to transfer P84UPD, reconnect the Pi and run P84UPD in Cesium/CEAshell. It checks the local Pi and signed GitHub release. If no known slot can be identified, choose the working slot and its actual version, then confirm twice; the selected source is never overwritten. Hold ALPHA when opening the standalone updater to override the source selection explicitly.

Starting with v0.4.2, the chat app sends a probe-only request (feature bit 0x10, update-check flags 5) to detect a new calculator program. A newer local payload triggers a one-shot handoff and the app exits before allocating the download; manual checks open the updater directly. The helper uses the existing acknowledged transfer protocol (flags 1 or 3), verifies CRC/readback and archives only the inactive A/B slot after USB teardown. Its animated bar is based on bytes written, not a timer. The Pi's signed runtime and stable bootstrap format remain unchanged, with P84UPD embedded in native_assets.py. Native sync installs a missing updater but preserves an existing one. Do not remove P84UPD between upgrades. If the helper cannot be launched or does not have sufficient RAM, back up and free calculator RAM/Archive or use a manual transfer to a known inactive slot; do not delete the only working program.

## What happens automatically

1. At a Pi84 service startup, the fixed bootstrap checks whether OTA is configured and a network is connected. It waits at most about eight seconds for NetworkManager to connect; when there is no network, it skips the check and the normal setup portal starts. If Internet is unavailable or the release is missing, the current version still runs. A check may take additional time for signed downloads and validation.
2. It fetches the latest release manifest from the configured public GitHub repository. The release must have a version newer than the current runtime, a signature from your pinned Ed25519 public key, and an exact SHA-256/length match for the runtime archive. Downgrades are not applied automatically.
3. The bootstrap validates archive member paths, program files and Python syntax, runs an offline self-test, and stages the release in a new version directory. It does not overwrite the running code. It switches the current-release symlink atomically and starts the new backend.
4. Previous Pi versions stay on disk. If the new backend fails its startup probation (30 seconds plus a fresh initialization marker from its PID), the bootstrap restores the previous version and records the failed version. If the Pi loses power during probation, the next startup rolls back. A process that survives initialization can still have functional bugs; this is not a full functional health check.
5. When a calculator running an OTA-capable Pi84 slot connects, it checks the Pi for a newer calculator build. The Pi only offers the calculator payload belonging to its current release after the probation window.
6. The calculator reserves storage for its *inactive* protected program slot, then acknowledges each chunk after writing. It verifies each frame, byte offset, total length, CRC32, native-program token and readback. The Pi authorizes commit only after the calculator reports verification. After closing USB and GraphX, it archives the new program, verifies archive/readback, writes and validates its version/checksum marker, and launches that verified slot directly. A small RAM AppVar P84UR records commit intent/result for the next connection.
7. A new calculator app reports its compiled version and slot and any installation receipt on reconnect. The Pi records running_confirmed only when the expected version and slot report. If the calculator cannot launch automatically, reopen PI84 or the verified target slot manually; if it cannot install, open the previous slot to report the failure. The fixed launcher chooses the newest valid A/B slot and retains a recovery option.

The GitHub repository is not itself trusted to run code. The private signing key determines which code your Pi accepts. The calculator trusts the physically connected Pi and uses CRC32 for integrity, not a separate signature verifier. Pi84 never updates the calculator's OS or Cesium. Running-app serial OTA does not update CE libraries or the fixed launcher; optional native sync can install missing libraries and replace its managed launcher after slot verification. It does not update the stable Pi bootstrap itself. If a future release requires a new bootstrap or calculator launcher, that is a separate manual upgrade.

## Initial installation (one time)

Use the v0.4.2 package, not the earlier v0.1.0 build. On the calculator transfer **clibs.8xg**, the new **PI84.8xp launcher**, **P84A.8xp initial app**, and **P84UPD.8xp standalone updater**. Do NOT need to transfer P84B initially; the OTA mechanism will create it. Both P84A and P84B are included for release building. Launch PI84 from Cesium or CEAshell. OS 5.2.2 supports native programs; you already have the relevant shells. The new PI84 file replaces the old direct chat application. Back up your calculator first.

Install the Pi side using the README. Wi-Fi/API settings remain in /var/lib/pi84 and NetworkManager profiles; the old runtime is not overwritten.

**Test the basic chat/camera/launcher on your hardware before enabling OTA.** Especially important: make sure the fixed launcher can start P84A and return to your shell on OS 5.2.2.

## Configure your GitHub repository

For the first implementation use a **public repository** (private release authentication is not implemented). You can create any repository name. Do not commit API keys, Wi-Fi passwords or the private signing key. The runtime and calculator binaries contain no Groq key.

On your development PC with OpenSSL 3 (Linux, WSL, or an OpenSSL installation on Windows), generate a key pair once:

```bash
openssl genpkey -algorithm ED25519 -out pi84-private.pem
openssl pkey -in pi84-private.pem -pubout -out pi84-public.pem
```

Store `pi84-private.pem` outside the Git repository, in a secure local location; back it up. Do not send it to the Pi, GitHub, or ChatGPT. Only copy `pi84-public.pem` to the Pi.

For example:

```bash
scp pi84-public.pem YOUR_PI_USER@pi84.local:~/
ssh YOUR_PI_USER@pi84.local
sudo python3 /opt/pi84-bootstrap/configure.py YOUR_GITHUB_USERNAME/YOUR_REPO ~/pi84-public.pem
```

This configures the repository and pins the public key in root-only settings. OTA is disabled by default and will only become active when you do this. Repository configuration must be local on the device, not through the unsecured Internet.

## Publishing an update

The optional GitHub Actions build and protected release workflow is documented in [docs/ACTIONS.md](docs/ACTIONS.md). Offline signing below is still recommended for maximum key security. The private PEM must never be committed or uploaded as a release asset.

When changing Pi84:

1. Edit source files as usual.
2. Increment the version string in `pi/pi84/__init__.py` — e.g. change 0.4.0 to 0.4.1. Also update calculator/release_notes.json with the same version, previous version, ISO date and changes. Use numeric major.minor.patch with each component <= 255.
3. Build both calculator slots and the matching Pi runtime with CEdev v15.0 available on PATH:

   ```bash
   python3 tools/build_release.py
   ```

   The script updates the calculator compile-time version, builds P84A and P84B, and produces `release/pi84-runtime.tar.gz`, containing the Python modules and both compiled programs. The standalone PI84 launcher and P84UPD updater are not top-level runtime archive members. Their transfer bytes and shared library assets are also embedded in native_assets.py inside the signed runtime for the opt-in native USB helper. Running-app serial OTA still transfers only inactive payload slots.

4. Sign the generated runtime on your PC (provide the path to your private key outside the repository):

   ```bash
   python3 tools/sign_release.py /path/to/pi84-private.pem
   ```

5. Create a GitHub **Release**, not just a Git commit, with a tag that matches the version exactly (e.g. **v0.4.0**). Upload all three files generated in the `publish/` folder as release assets (and the matching P84UPD.8xp, PI84.8xp, P84A.8xp, P84B.8xp and clibs.8xg from release/ for manual installation):

   - pi84-manifest.json
   - pi84-manifest.sig
   - pi84-runtime.tar.gz

   Mark it as a published, current/latest release. Do not edit the asset after signing. Sign again if the contents change, and use a new version for a new release.

6. Restart the Pi service or reboot the Pi when it can access your repository:

   ```bash
   sudo systemctl restart pi84
   ```

   The bootstrap checks GitHub once during service startup. If Wi-Fi is unavailable it skips OTA. On v0.3.1, the updated bootstrap also accepts a manual check from the running calculator when its local version is current. No periodic Internet polling is implemented.

7. Connect/open the existing calculator app (or leave it open through Pi startup). When the backend is online, it automatically checks for the newer slot; **MODE → Check calculator update** first compares against the installed Pi release; if current, it checks GitHub immediately. The Pi bootstrap stages only an authenticated release, waits for the calculator restart acknowledgement, stops the backend, activates the staged version and starts probation. The calculator waits for the new local version and retries after probation. This requires the v0.3.1 bootstrap and calculator code, not just a newer runtime from GitHub.

The package ships an unsigned runtime archive for v0.4.0. For a local calculator OTA test, upgrade only the Pi to v0.4.0 and keep the calculator running v0.3.4. For a signed GitHub test, leave both at v0.3.4, configure the repository and pinned public key if not already configured, sign the supplied v0.4.0 runtime with your existing private key, publish it under the exact tag v0.4.0, and check for an update. Do not publish unsigned assets as a trusted update or change the pinned key casually.

## Recovery and diagnostics

Current Pi runtime:

```bash
readlink -f /opt/pi84-current
cat /opt/pi84-current/VERSION
sudo journalctl -u pi84 -n 100 --no-pager
```

The Pi keeps earlier version directories under /opt/pi84-runtime. If a new release is faulty after its 30-second probation, you can intentionally select a previous version:

```bash
sudo systemctl stop pi84
sudo ln -sfn /opt/pi84-runtime/0.3.0 /opt/pi84-current
# Disable OTA temporarily to prevent reinstalling the release you rolled back.
sudo mv /var/lib/pi84/ota.json /var/lib/pi84/ota.disabled.json
sudo systemctl start pi84
```

Substitute the actual known-good version. This is a local administrator recovery operation. To re-enable OTA, restore the configuration file or rerun configure.py once the release is fixed.

The automatic rollback records a failed version in /var/lib/pi84/ota-failed.json and skips it and older offers. Publish a higher version to recover from a failed release. If a valid release was staged but never activated, it can be reused only after its files match the newly authenticated bundle exactly; the updater refuses to overwrite a mismatched existing version directory.

Calculator recovery:
- Do not turn off the calculator while it is archiving the new slot.
- When both slots are valid, hold 2nd as the PI84 launcher starts to choose the other valid slot. The default is newest verified version. If your shell does not pass the 2nd key through to the launcher, you can select the known-good P84A or P84B explicitly in Cesium.
- If the launcher fails on your OS, launch the known-good payload directly via Cesium; send an initial package back over TI Connect CE if needed. Only the inactive slot is written when an update arrives.
- Make a TI Connect backup before testing the first OTA installation.

Caveats: a valid CRC establishes file integrity, not that a new app is bug-free. The calculator has no independent cryptographic trust anchor, and storage operations, archive GC, launcher handoff, and exact free-memory behavior on OS 5.2.2 need physical testing. A two-slot update requires enough free calculator RAM for the incoming protected program (up to the bounded 48,000 bytes, plus normal OS overhead) and enough archive for both slots. The stable bootstrap and optional native link helper are intentionally kept outside the regular updater. The serial path never writes the launcher. Release transport uses HTTPS; release authenticity is pinned to your external signing key.

## Notes about your Pi Zero W

Bookworm Lite 32-bit is my suggested starting point. Both Bookworm and Trixie use NetworkManager. Pi84 creates its AP using explicit manual IPv4 configuration with a dedicated dnsmasq process for DHCP/DNS, so it avoids relying on distro-specific automatic hotspot/shared-mode settings. The hardware and distro combination still requires testing; no claim is made that one boot time or hotspot behavior is proven better.

Your described 12MP Sony autofocus CSI camera is likely an IMX708-based Arducam, but the IMX477 autofocus version also exists. Verify with:

```bash
rpicam-hello --list-cameras
```

Do not install a sensor-specific overlay until the sensor is identified. The initial output remains at 1920x1080 for resource use on an original Zero W, configurable after hardware testing.

## Native USB sync (optional, retained from v0.3.0)

See README.md for the native/install.sh and --probe / --sync / --enable-auto steps.
The helper uses normal TI USB transfer mode while the calculator is at its home screen.
After a verified sync, automatic native sync can be enabled for subsequent connections.
It checks the model, preserves existing shared libraries, writes an inactive slot with
readback before committing metadata, and writes the launcher last. If a transfer fails,
it stops rather than retrying writes. The helper remains a local installation, and
its auto-write setting is OFF by default. Do not enable it until a real read-only
probe and controlled manual sync have passed on your calculator. No TI OS changes
or remote program execution are performed. Existing serial OTA works without this helper.


## v0.3.1 troubleshooting and migration

The earlier updater did not get per-chunk acknowledgements and logged only CDC
port connections/disconnections. That is insufficient to diagnose the exact
failure on physical hardware. v0.3.1 slows the legacy transfer and introduces a
negotiated receiver-paced protocol. A v0.3.0 calculator cannot acknowledge chunks
until the newer calculator code is running. Install the local v0.3.1 Pi package
with --upgrade once to update the root-owned bootstrap; use manual calculator
transfer if the older calculator updater cannot complete.

Inspect the root-only status journal (never includes Groq/Wi-Fi secrets):

    cd /opt/pi84-current
    sudo python3 -m pi84 --update-status
    sudo journalctl -fu pi84

Typical states:
- transferring: transfer started (not installed).
- transfer_failed: rejected header/write/offset, cancellation, timeout, or disconnect.
- sent_unconfirmed: legacy payload sent; no installation proof yet.
- awaiting_install: receiver verified the complete program; flash commit not confirmed.
- installed_not_running: archived marker receipt received, but the old app is still running.
- commit_unconfirmed: intent receipt found; final flash result unavailable.
- program_archive_failed / metadata_write_failed / metadata_verify_failed / readback_failed / launch_failed: explicit calculator receipt.
- not_confirmed: different running slot/version reported after transfer.
- running_confirmed: expected new version and slot reported after reconnect.

The receipt may disappear on calculator RAM reset. The Pi can still confirm the
new version when it runs. The previous verified slot is not erased by a failed
inactive-slot installation. If the new slot cannot launch, the OS message
shows the return code and stays visible until a key press. Back up and use
Cesium to launch the previous known-good slot. Do not repeatedly trigger an
update if it reports a storage problem; check free RAM/archive and the error.
The old standalone launcher and old clients cannot emit the new receipt.

GitHub OTA must still be configured with the public key and signed release
assets. No private key or unsigned trust bypass is bundled. The manually
installed bootstrap is not self-updated from a runtime archive.

## Visible version and release history

The v0.4.0 app uses the compile-time version in the top bar, not the Pi runtime version. The offline User guide and Latest update screens are available from MODE. Latest update is the release metadata built into that calculator binary; it does not require a GitHub connection.


## v0.4.0 manual rollback (optional stable bootstrap upgrade)

An existing v0.3.4 bootstrap can install v0.4.0 over signed OTA as usual.
It **cannot** process the new deliberate rollback request until upgraded
locally; automatic probation rollback still works. Stable bootstrap code is
intentionally outside the signed runtime archive. Obtain the v0.4.0 source
from this repository's reviewed release tag, transfer it to the Pi if needed,
and from that source directory run:

    sudo bash pi/upgrade-bootstrap.sh

If v0.4.0 has already been installed over OTA, and you still have the known
working v0.3.4 runtime retained on your Pi:

    sudo bash pi/upgrade-bootstrap.sh --previous 0.3.4

Only do this with a trusted, retained runtime. The script validates the
previous path/ownership and preserves a backup of the existing bootstrap.
It does not replace your running runtime, signing public key, conversations,
API credentials or NetworkManager profiles. Do not run during probation.

Then select MODE > Rollback update and confirm. The updated bootstrap selects
only the previously recorded root-owned runtime, self-tests it, waits for the
calculator restart ACK and activates it with probation. It blocks automatic
reinstallation of the rolled-back version until a strictly newer signed
release appears. To use the older calculator binary, exit and hold 2nd while
launching PI84. The calculator deliberately does not automatically install a
lower-version program. Older Pi runtimes ignore newly introduced provider and
favorite settings while leaving them on disk.

### v0.5.2: retry an explicitly held release

If you deliberately rolled back or a new runtime failed startup probation, the
stable bootstrap holds that version and all older releases. A higher signed
release may still install; the block is not proof that the release was unsigned.
Keep the release floor intact. After installing the matching v0.5.2 stable
bootstrap locally, an administrator who has diagnosed the cause can authorize
one retry of **the exact held version**, provided it is newer than the active
runtime:

    sudo systemctl stop pi84
    sudo python3 -E -B /opt/pi84-bootstrap/retry.py 0.5.2
    sudo systemctl start pi84

Replace 0.5.2 with the version held on your own Pi. Retry is consumed by the
online startup check after signature verification (even if subsequent download
or probation fails). It never authorizes a downgrade or different signing key.
On offline startup it remains armed until a later online startup. Inspect the
service log and `--update-status`. No calculator command can arm this override.
