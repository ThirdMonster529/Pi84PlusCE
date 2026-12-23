# Pi84 v0.5.2 — faster camera viewfinder (candidate)

Camera Speed/Detail modes, newest-frame streaming, 2x digital preview crop, faster USB packet processing, root storage capacity on the local dashboard, and an explicit local recovery retry. Full-resolution photographs, AI chat, SSH, signed updates and A/B rollback are preserved.

- **Already installed?** Use signed OTA after the official release is published. For the optional recovery helper, install the matching stable bootstrap locally using `sudo bash pi/upgrade-bootstrap.sh` from the release source.
- **New installation:** Flash Raspberry Pi OS Lite, boot and connect to Wi-Fi, obtain the matching official source and release assets, then run `sudo bash pi/install.sh` from the source directory. To also pin official OTA, use `sudo bash pi/install.sh --official-key /path/to/verified-public.pem` with an independently verified official Ed25519 **public** key. See [OTA.md](OTA.md) and the [platform guide](docs/PLATFORM.md). Transfer the matching PI84, P84A, P84B, P84UPD and clibs files to a compatible calculator and launch PI84 using a compatible shell.
- **Camera:** 2nd switches Speed and Detail; UP zooms to 2x, DOWN returns to 1x; LEFT/RIGHT fit/fill, ENTER shutter, CLEAR close. Actual FPS depends on Pi, camera and USB; stills retain their configured high-resolution capture.

Do not disconnect power during an update.

## TI-84 Plus CE AI chat

A native calculator chat application and lightweight Raspberry Pi gateway for Groq, OpenAI and compatible chat servers. Pi84 uses the calculator as its user interface; **inference runs on the selected AI server, not on the Pi or calculator**.

## v0.4.6 — December 21, 2026

Pi84 v0.4.6 adds automatic signed GitHub update checks as soon as regular Wi-Fi connects, every 15 minutes afterward, and one-minute retries after failed checks. Verified Pi releases wait for a fresh idle acknowledgement from the calculator or a safe disconnected interval before activating. Chat requests, drafts, camera sessions, setup, dashboard sessions and older calculator slots are protected. The optional calculator update prompt, manual update and rollback paths, and dedicated updater remain unchanged. Automatic check status is visible in the Pi service log and --update-status.

- **First upgrade:** install v0.4.6 using the existing manual check or restart the online Pi. The new scheduler lives in the signed runtime, reusing the installed stable update bridge; no separate SSH bootstrap upgrade is required for installations that already support manual signed checks.
- **Scheduling:** Wi-Fi station connectivity is independent of AI provider readiness. Check immediately on connection, every 900 seconds after a completed current/blocked/ready check, and retry errors after 60 seconds. No check while setup, network changes or startup probation block it.
- **Activation:** while a v0.4.6-or-newer calculator is attached, require an idle chat screen and no input for ten seconds, an exact fresh nonce acknowledgement, no pending job/output, photo, camera, open dashboard or pending network/power operation. Older slots and the standalone updater do not send the new idle acknowledgement, so automatic activation waits until the serial link is disconnected for at least 15 seconds, and any previous USB worker/transfer has finished. The user can still choose manual update. A short calculator reservation prevents new work during automatic activation.
- **Monitoring:** `sudo journalctl -u pi84 -f` shows automatic check, waiting for idle, and activation events. `cd /opt/pi84-current && sudo python3 -m pi84 --update-status` includes `github_ota.automatic`. The calculator still asks Dismiss or Update after a newer Pi runtime is active. The user's prior dismissal and the stable bootstrap's failed-release block are respected.

## v0.4.5 — December 21, 2026

Pi84 v0.4.5 expands appearance customization with twelve presets, four named custom palettes, a live RGB editor, small/normal/large chat text, rounded/square/minimal bubbles, full-width messages, and scrollbar and waiting-animation toggles. The HTTPS dashboard adds color pickers and explicit two-way theme-library sync. This release also exercises the optional OTA prompt introduced in v0.4.4 and retains the dedicated updater and rollback safeguards.

- **Themes:** use LEFT/RIGHT to preview the 12 presets or saved custom themes, ENTER to save. 2nd copies a preset into a free custom slot or edits the selected custom. UP/DOWN chooses a color, 2nd cycles its R/G/B channel, LEFT/RIGHT adjusts intensity. ENTER saves; CLEAR cancels; ALPHA names a custom theme (12 ASCII characters). DEL twice removes it. Colors that make text hard to read are rejected.
- **Display:** UP/DOWN selects a setting, LEFT/RIGHT previews choices, ENTER saves, 2nd restores defaults in the draft. The animation setting affects chat waiting dots, not updater progress. Scroll keys still work when the chat scrollbar is hidden.
- **Dashboard:** open Local dashboard and Appearance. Before editing, send the saved calculator library via **+ twice** on Themes. Save dashboard changes, then **- twice** to load them on the calculator. Both directions explicitly replace the destination library. Four profiles fit in a 152-byte snapshot; the calculator works offline and its previous AppVars are untouched.
- **OTA test:** from v0.4.4 select MODE > Check for update, or wait for the update offer when the Pi has upgraded. Dismiss first, relaunch to verify no repeat offer, then manually check and install. No new P84UPD sideload needed. The chat slots now use CEdev ZX0 compression to fit into the existing 48,000-byte OTA payload limit; actual launch on hardware remains to be verified.

## v0.4.4 — December 21, 2026

Pi84 v0.4.4 adds a centered, optional update prompt with Dismiss and Update buttons, showing the available version before launching the dedicated updater. Dismissals and attempted versions are remembered across app launches, and manual update checks remain available. The Pi also stops auto-triggering older v0.4.2 and v0.4.3 chat slots, making recovery safer after a problematic update. The signed update process, animated updater and saved conversations are unchanged.

- **First installation:** on v0.4.2–v0.4.3 use MODE > Check for update to install v0.4.4 from the signed release. Keep the existing P84UPD.
- When a newer installed Pi release is detected, select Dismiss or Update with LEFT/RIGHT; ENTER confirms, CLEAR dismisses. Dismiss is the default.
- Dismissed and attempted version numbers are stored in the small archived P84DEFR AppVar. This prevents a repeat offer for the same version after re-opening an older compatible slot. A higher version can prompt again. MODE > Check for update bypasses this preference explicitly.
- Older v0.4.2/v0.4.3 apps cannot render the dialog, so the v0.4.4 Pi responds silently to their old automatic probes. Older backends cannot enforce this change. Optional native USB auto sync is a separate opt-in mechanism; leave it disabled for confirmation-only updating.

## v0.4.3 — December 21, 2026 (OTA test)

Pi84 v0.4.3 is a minimal OTA test release. The version number and release notes have been updated to verify that the dedicated P84UPD updater introduced in v0.4.2 can download, verify, install and launch a new calculator version, and that the Pi updates itself through the signed release process. No new features or settings changes are included; keep your existing P84UPD installed.

**Test from v0.4.2:** With the Pi online and the v0.4.2 chat and P84UPD already installed, open Pi84, press MODE, and choose Check for update. Do not manually transfer the new calculator files. Verify v0.4.3 appears in the top bar and `--update-status` reports both versions at 0.4.3 with `running_confirmed`.

## v0.4.2 — December 21, 2026

Pi84 v0.4.2 introduces a dedicated lightweight calculator updater that releases chat memory before receiving a new program. Its animated progress bar displays actual received bytes, verification, installation and reconnect stages. The updater checks free RAM before modifying the inactive A/B slot and retains the working version for recovery. Install P84UPD.8xp once (or via optional native USB sync); older installations can launch it directly, while newer Pi84 versions open it automatically. Existing chats, settings, signed Pi updates and recovery remain intact.

### Upgrade from 0.3.1–0.4.1

1. Back up calculator files. Update the Pi via its existing signed release check or reboot while online.
2. Exit the chat program, connect the calculator to a computer, and send **P84UPD.8xp** from the matching GitHub release using TI Connect CE. Keep PI84, P84A/P84B and their slot markers.
3. Reconnect the Pi and open **P84UPD** in Cesium/CEAshell. The helper selects a verified installed slot; if it cannot identify one, select the working slot and its actual version shown in the old chat app, then confirm twice. Hold ALPHA while opening P84UPD to choose the source explicitly.
4. Wait for the progress bar, checksum and archive stages. Confirm the new version in the Pi84 top bar and Pi update status. Future updates open P84UPD from the app automatically. If an update stops, use ENTER to reopen the source slot.

## v0.4.1 — December 21, 2026

Pi84 v0.4.1 improves dashboard sign-in with a six-digit PIN, browser-compatible form validation, and a five-attempt limit. OTA improvements include faster calculator checksum verification, explicit verification progress, longer acknowledgement windows and additional heartbeats for older clients. Manual update checks prefer the latest signed Pi release, and a verified inactive calculator slot can be opened directly. Existing chats, credentials and A/B recovery are preserved.

## v0.4.0 — December 20, 2026

Pi84 v0.4.0 expands the calculator into a complete AI companion with a Wi-Fi manager, searchable conversations, favorite prompts, custom instructions, an image gallery, smarter context and provider-reported quota snapshots. A new password-protected local HTTPS dashboard manages chats, model profiles, photos, preferences and connectivity; Groq, OpenAI and compatible chat servers are supported. Improved response formatting and explicit rollback controls round out the release while preserving saved conversations and signed OTA updates.

### Start using the new tools

- **MODE → Wi-Fi manager:** scan for nearby Wi-Fi and signal strength; ALPHA
  toggles saved profiles; ENTER then confirm switches to a saved connection.
  Use setup to add a new network password.
- **MODE → Search conversations / Favorite prompts / Image gallery:** search
  saved message text, load an editable favorite, add with 2nd, delete with
  confirmation, or review saved photo previews across conversations.
- **MODE → AI providers:** select a configured provider profile. Open the
  dashboard to enter or list model IDs, securely change separate API keys,
  and enable vision only for a known image-capable model.
- **MODE → Custom instructions:** edit the persistent system preference.
  Context and title options also live in the dashboard. Older context is
  compacted locally into bounded excerpts without extra inference calls.
- **MODE → Local dashboard:** on ordinary Wi-Fi, explicitly open an expiring
  local HTTPS service and use its address and temporary six-digit PIN from your
  phone or PC. Verify the displayed self-signed certificate fingerprint;
  do not expose to the Internet. Close it with 2nd, or wait for 30 minutes.
- **MODE → Token / rate usage:** local rolling usage and the last provider
  quota header snapshot when reported (not guaranteed live account totals).
- **MODE → Rollback update:** requires the one-time stable-bootstrap upgrade
  described in [OTA.md](OTA.md). Automatic probation rollback works as before.
  Hold 2nd when launching PI84 to select the older valid calculator slot.

No paid API is enabled automatically; billing and model capabilities depend on
each provider. Gemini is not bundled because its developer terms restrict
under-18 access and apps likely to be accessed by minors. The generic provider
architecture supports compliant OpenAI Chat Completions-compatible servers and
local servers. Not every listed model supports chat, reasoning, or vision; custom
profiles use the provider's default reasoning behavior. Photo uploads occur only
when explicitly submitted.

See [v0.4.0 guide](docs/V040.md) for detailed setup and security considerations.

## v0.3.4 — December 20, 2026

Pi84 v0.3.4 adds full-resolution 12MP photo capture with improved autofocus and compression, a Pi system information page, customizable chat text size and bubble spacing, and safe restart/shutdown controls. This update also migrates unchanged configuration defaults while preserving saved settings and conversations, refreshes the built-in guide, and introduces an automated GitHub build and release workflow.


- High-resolution photos default to 4608 × 2592, 95% JPEG quality, explicit
  capture-time autofocus and two seconds of preparation. The preview
  stays 160 × 120. Oversized photos are re-encoded at lower quality
  before any pixel dimensions are reduced. Actual sensor/driver support
  and capture success depend on your camera and Pi.
- MODE → **Pi system information** shows both software versions,
  CPU temperature, CPU usage, RAM usage and uptime; refreshes while open.
- MODE → **Display settings** changes chat font size (normal/large) and
  bubble spacing (compact/normal/spacious), with a preview and archived
  settings. Menu and editor text remain normal size.
- MODE → **Pi power menu** lets you request an orderly Linux reboot or
  shutdown. Cancel is the default on confirmation; firmware rejects
  power actions during pending OTA probation. Wait until shutdown
  finishes before disconnecting power.
- Default migration updates unchanged camera dimensions to 12 MP, and
  tracks shipped default baselines for future hotspot-name changes.
  Customized settings, API credentials and saved networks are retained.
- Existing signed OTA format and stable bootstrap are unchanged.

### GitHub Actions and signed OTA updates

See [docs/ACTIONS.md](docs/ACTIONS.md) for the new automated build and
protected signing workflow. Run an unsigned build first. The existing
offline/manual signing path remains supported. Do not expose the private
key in Git or chat. For v0.4.2 and later, use the standalone P84UPD migration above, then verify both versions
and `running_confirmed`. See [OTA.md](OTA.md) for recovery instructions.

## Retained v0.3.1 OTA repair

The previous revision fixed gaps in v0.3.0's calculator update protocol. It cannot establish the exact cause of a failed historical flash write from old logs alone. Both the Pi and calculator have been rebuilt.

- Receiver-paced USB transfer: every 512-byte chunk is acknowledged only after the calculator writes it. Legacy calculators get slower 256-byte chunks.
- Reserve complete inactive-slot storage before sending data; validate checksums, readback, archived program and metadata.
- Show a dedicated progress/error screen, report the installation result after reconnect and log running version separately from bytes sent.
- Retain the old working slot; launch the verified new slot directly after archiving (does not depend on the old launcher selecting it).
- Manual update check can request a signed GitHub release check, stage and restart the Pi backend, wait through startup probation and update the calculator.
- Native USB auto sync remains off by default and will not compete with a recent serial update.

**Older installations:** A v0.3.0 calculator still uses a legacy transfer until a newer calculator binary runs. An already-installed v0.3.1 app uses the acknowledged transfer without manual sideloading. A same-version check cannot exercise a complete transfer.

### See the real update status

```bash
cd /opt/pi84-current
sudo python3 -m pi84 --update-status
sudo journalctl -u pi84 -n 120 --no-pager
```

The first command shows the Pi version, whether GitHub signing is configured, the running calculator version (last report), and the last attempt status. `sent_unconfirmed` or `awaiting_install` is not proof of success; `running_confirmed` means the target slot/version reconnected. If the calculator stops after archive/launch failure, reopen the previous known-good app to send its receipt. A RAM reset can erase the small diagnostic receipt but not a valid archived slot marker.

For a live log during an update, use `sudo journalctl -u pi84 -f` in SSH. If it says "OTA signing not configured", follow OTA.md; USB updates from a locally installed release still work without GitHub configuration.

## Features retained from v0.3.0

- Saved conversations on the Pi: reopen, rename, delete, new conversation, and paging through long answers.
- Edit/resend a saved user message into a new conversation branch (the original remains unchanged).
- GPT-OSS 120B or Qwen 3.8 27B model selection; Qwen-only camera controls.
- Live camera viewfinder, fit/fill toggle, capture, still-image review, optional text prompt, and saved photo review.
- Reasoning effort, answer-length preference, independent 512–4096 generated-token cap, and explanations of token cost.
- Recent local API usage, exact/estimated indicators, rate-limit cooldown, and no automatic repeated calls after a 429.
- WPA2-Personal/RSN with AES-CCMP for the setup hotspot.
- Optional native USB file installation when Pi84 is **not** running on the calculator. Existing running-app serial OTA remains supported.
- Existing alphabet key-map fix, CRC-framed USB transport, signed Pi updates and A/B calculator slots retained.

See [validation](docs/TEST-RESULTS.md) for what was tested on the development host and what still needs a physical calculator/Pi.

## Hardware/software

- TI-84 Plus CE; target OS 5.2.2 with Cesium or CEAshell available.
- Raspberry Pi Zero W, Raspberry Pi OS Lite **Bookworm 32-bit** recommended. Trixie is not hardware-verified.
- Pi USB **data** port with a USB OTG host adapter and appropriate calculator data cable. Power Pi separately at its power port. Do not use the power-only port for calculator USB.
- Optional CSI camera supported by the OS camera stack (no camera required for text chat).
- Internet access and a valid Groq API key: https://console.groq.com/keys

## Upgrade your existing Pi84 installation

No SD-card reflash is required. Back up your calculator with TI Connect CE, and keep a copy of /var/lib/pi84 and the known-good release. The installer preserves existing Wi-Fi profiles, local settings and old runtime directories.

1. Extract this ZIP. Open PowerShell in the extracted **Pi84** folder (it contains pi, calculator, release and tools).
2. Copy the Pi folder to a **new** directory on your Pi (replace username/hostname if different):

   ```powershell
   scp -r pi pi@pi.local:~/pi84-v040
   ssh pi@pi.local
   ```

3. Run over SSH:

   ```bash
   cd ~/pi84-v040
   sudo bash install.sh --upgrade
   sudo systemctl start pi84
   cat /opt/pi84-current/VERSION
   ```

   Expected version: 0.4.6. The service starts automatically on future boots. If the Pi enters setup mode, the previous Wi-Fi/SSH connection may drop. Reconnect using the setup network or configured Wi-Fi.

4. For a local v0.4.3 OTA test, keep v0.4.2 and P84UPD already installed on the calculator. Open Pi84 with the Pi connected and choose MODE > Check for update. Confirm v0.4.3 in the top bar and `running_confirmed` in the Pi journal. Back up first.

## Fresh installation

Copy the pi folder as above, run `sudo bash install.sh` instead of the upgrade command, then `sudo systemctl start pi84`. It installs packages through apt, enables NetworkManager and Pi84, and validates the bundled payloads. No heavy Python AI SDK is required.

Calculator files in **release/**:
- `PI84.8xp`: launcher
- `P84A.8xp`: initial chat app
- `P84UPD.8xp`: dedicated lightweight updater
- `clibs.8xg`: CE shared libraries (install missing libraries; if already installed, use compatible versions and don't overwrite shared files blindly).
- `P84B.8xp`: alternate slot supplied for release building; unnecessary on a fresh install.

Use TI Connect CE to send the launcher, updater, A slot and CLIBS as needed. Launch PI84 via Cesium/CEAshell. On an existing A/B installation, prefer serial or tested native sync rather than manually overwriting an active slot or metadata. Keep enough free RAM and archive space for a second slot and transfer. Never run an unknown calculator OS update.

## Wi-Fi and API setup

When it cannot connect to a saved network within about 30 seconds, the Pi starts its setup AP; use MODE → Start Wi-Fi / API setup to start manually. On a fresh install:

| Setting | Value |
|---|---|
| Network | Pi84PlusCE |
| Password | rasberryti |
| Portal | http://10.42.0.1 |
| Wireless security | WPA2-Personal (RSN + CCMP/AES) |

If a phone doesn't open the captive popup, stay connected despite the no-internet warning and open the HTTP URL manually. On iOS, test with cellular/VPN temporarily disabled if necessary. If it remembers the previous hotspot's security parameters, forget that network and reconnect. The Wi-Fi security settings have been corrected in software but not verified with real iPhone hardware. The shared default password is public, and the local captive portal is HTTP: perform enrollment only in a trusted location. Do not expose the portal to the Internet. Existing custom setup credentials are preserved. The Pi stores Wi-Fi profiles in NetworkManager and the Groq key in root-only settings; no key is included in this release.

Select your Wi-Fi network and enter its password and API key; select an available model. The Pi closes setup and attempts normal networking again. Internet or model-list failures are reported without unnecessarily enabling setup for a temporary API problem.

## Calculator controls

| Context | Keys |
|---|---|
| Chat | LEFT/RIGHT highlight text or camera; ENTER select; UP/DOWN scroll; MODE menu |
| Editor | ALPHA cycles lowercase/uppercase/numbers; 2nd toggles symbols; arrows move cursor; DEL backspace; ENTER send; CLEAR cancel |
| Editor settings | MODE → AI settings/Token limit/Usage; CLEAR back to editor |
| Camera | Qwen only: ENTER opens live view; LEFT/RIGHT fit/fill; ENTER capture; CLEAR cancel |
| Captured still | LEFT/RIGHT choose option; ENTER select (retake, attach in editor, or discard); CLEAR discard |
| Display settings | MODE → Display settings; UP/DOWN select; LEFT/RIGHT preview; ENTER save; CLEAR cancel |
| Pi information | MODE → Pi system information; ENTER refresh; CLEAR back |
| Pi power menu | Select restart or shutdown then explicitly confirm; CLEAR cancels |
| Themes | MODE → Themes; LEFT/RIGHT preview; 2nd default preview; ENTER save; CLEAR restore and back |
| Saved conversations | MODE → Saved conversations; UP/DOWN select; ENTER open/new; ALPHA rename; 2nd lift/move/save; CLEAR cancels move; DEL then ENTER confirms deletion; LEFT/RIGHT change page |
| Saved message | On chat press 2nd, UP/DOWN select a saved user message; ENTER edit/resend; RIGHT view saved photo if any; CLEAR deselect |
| Settings | UP/DOWN select setting; LEFT/RIGHT change; ENTER save; 2nd reset; CLEAR back |
| Token usage | MODE → Token / rate usage; ENTER refresh; CLEAR return |
| During reply | CLEAR cancels the active request; cancellation may take until blocked I/O returns |

The calculator uses the printed alphabet layout; special symbols use the secondary input layer. Text is rendered in ASCII (some Unicode gets converted or replaced). Long replies are streamed and paginated; older messages live on the Pi rather than all in calculator RAM.

## Model and limits

The two built-in model IDs are `openai/gpt-oss-120b` (text only) and `qwen/qwen3.8-27b` (text and images). The portal may retain a custom model from an older installation; select one of the two supported models for the new calculator settings. Availability and allowed effort levels depend on Groq's current model API and your key. If a model is unavailable, choose another in settings/portal. There is no automatic paid fallback.

Fresh default: GPT-OSS, low effort, balanced length, 1024 generated tokens. Existing model and credentials are preserved. GPT supports low/medium/high; Qwen additionally offers no reasoning. Photo attachment is blocked when text-only GPT is selected. A saved photo can still be reviewed locally.

Limit choices: **512, 1024, 1536, 2048, 3072, 4096**. Default 1024 is a conservative starting point for free usage. One token is roughly four English characters or 0.75 English words; actual tokenization depends on language/content. The cap is generated tokens, not total per-request tokens. Reasoning can consume part of this cap, and input, conversation history and images cost additional tokens. Answer length is a separate prompt preference, not a guaranteed word count. High effort may improve depth but use quota faster. A bounded older context is used to manage input overhead; the stored conversation is not truncated to that context.

Local usage shows requests and tokens for the past 60 seconds and 24 hours, per chosen model, with last input/output totals and retry time when provided by Groq. It tracks this Pi only, not other devices on your account, and estimates missing API usage fields. Provider-side quota is authoritative; limits and reset windows can change. See https://console.groq.com/docs/rate-limits. A 429 stops the request and waits for the retry cooldown when the provider supplies one; no automatic retry storm. Lower effort/limits or start a new conversation when appropriate.

## Camera

Reconnect the CSI ribbon with the Pi powered off and only with the proper connector locking mechanism. The sensor must actually be detected:

```bash
rpicam-hello --list-cameras
```

Pi84 uses rpicam-vid (or libcamera-vid) for a persistent 160x120 MJPEG viewfinder at a requested 15 frames/s, downconverted to a 216-color palette for USB and scaled to the calculator display. Each frame is pulled on demand rather than queued indefinitely. This is a target, **not a measured FPS guarantee** on a first-generation Zero W. The separate still capture defaults to 4608x2592; autofocus behavior depends on the driver and sensor. A working camera is not needed for normal chat. Nothing is sent to Groq until you submit a photo prompt; live preview and saved-photo viewing remain local. An attached photo submitted to Groq is saved along with a completed exchange.

## Conversation storage and privacy

Conversation titles, custom ordering, completed exchanges and photos are stored in `/var/lib/pi84/conversations.sqlite3` (root-only). New/edit/rename/delete actions are local; edited messages create a branch with prior context while preserving the original. Cancelled or failed responses are not committed as complete history. Starting a new chat does not erase older chats. Photos can take SD-card space; delete unneeded conversations. Deletion removes them from the app database but is not guaranteed secure erasure of flash or backups. The data is not encrypted at rest. Back up the database with the service stopped. Text/selected photos and bounded conversation context are sent to Groq when a request is made.

## OTA and optional native USB installation

[OTA.md](OTA.md) has instructions for configuring your repository and signing a release with your own Ed25519 key. This archive is a local initial install/update; it is not a signed GitHub release and nothing has been published for you. Automatic GitHub checks are opt-in and run at service startup when Wi-Fi is available. With the v0.3.1 bootstrap and calculator installed, MODE → Check calculator update checks the Pi first; if the calculator is already current locally, it checks the signed GitHub release and can restart the Pi backend. The calculator then waits through startup probation and installs the new local payload. No unsigned release is executed.

New optional **native USB installation** supports the normal calculator home screen (not running Pi84). It uses TiLP libraries, writes only the Pi84 program/metadata and missing shared libraries, checks the model and verifies each transfer by readback. It never installs TI OS, executes a program, or deletes other files. First back up with TI Connect CE. Native writes are **off by default** because physical USB has not been verified.

```bash
cd ~/pi84-v040
sudo bash native/install.sh
sudo systemctl stop pi84
cd /opt/pi84-current
sudo python3 -m pi84.native_usb --probe
```

Connect one TI-84 Plus CE at its regular home screen, not in the chat app. The probe only lists variables and must confirm the exact model; if it fails, don't force it. If it succeeds, and you choose to test writes:

```bash
sudo python3 -m pi84.native_usb --sync
sudo systemctl start pi84
```

After successfully verifying on your actual device, opt in to automatic native sync with `sudo python3 -m pi84.native_usb --enable-auto` from /opt/pi84-current, then restart the service. Disable with `--disable-auto`. Launch PI84 manually after a sync. The native helper is an optional local installation; it does not update itself from GitHub. Native auto sync waits for a stable native USB device and defers during a recent incomplete serial install. The launcher and shared library assets used by it come from the installed runtime. If a newer valid calculator slot exists, it is preserved.

## Troubleshooting

```bash
sudo systemctl status pi84 --no-pager
sudo journalctl -u pi84 -n 100 --no-pager
cat /opt/pi84-current/VERSION
nmcli device status
nmcli connection show
lsusb
rpicam-hello --list-cameras
```

- No calculator detected: check Pi USB OTG/data port and data cable; launch PI84 for CDC mode. Native mode needs the app closed.
- Hotspot: forget old iOS network, connect again, visit the portal directly. See logs if the connection fails.
- API problem: choose an available model and valid key. Do not share API keys or paste config JSON publicly.
- Blank/crash on calculator: use Cesium to launch the previous slot, and restore backup if necessary. See OTA.md for rollback.
- For testing with camera disconnected, use GPT text-only mode and leave camera for later.

## Build and verify

The source is included. For future versions update both `pi/pi84/__init__.py` and `calculator/release_notes.json` (version, previous version, date and changes). The build generates the in-app release notes from this metadata and rejects mismatched versions. Use CE C/C++ toolchain v15.0 on a development machine; on PATH run:

```bash
python3 tools/build_release.py
PYTHONPATH=pi python3 -m unittest discover -s tests -v
(cd pi && python3 -m pi84 --self-test)
```

Host tests need Python 3, pyserial, requests, Pillow, OpenSSL 3 and a C compiler. CEdev warnings about missing GNU-stack annotations are upstream; builds link successfully. See docs/THIRD-PARTY.md and the included third-party license notices. See docs/PROTOCOL.md for the wire format.
