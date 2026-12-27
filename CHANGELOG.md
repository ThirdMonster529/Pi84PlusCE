## 0.7.3 — Native app launch hotfix (candidate)

- Fix the Pi Zero W native worker status 226/NAMESPACE using a bounded, read-only private `/run` tmpfs instead of an inaccessible `/run` mount. Retain all other sandbox restrictions and signing checks.
- All existing official native app packages remain compatible. Hardware launch diagnostic passed; full media and sandbox-denial testing remains pending.

## 0.7.2 — Downloadable native apps (candidate)

- Optional verified native Music Remote: selected paired phone AVRCP controls, playback metadata, position and automatic refresh; no Spotify API or account on Pi84.
- Explicit, bounded online album-art lookup with a 64x64 preview; no permanent cache.
- One-time official-native Python ABI, separate signed packages (20 MiB transport ceiling, not the community SDK limit), isolated runtime, scoped media broker and independent version/update/remove. Music Remote is an independently signed download. Physical sandbox and Bluetooth/audio-route validation still required.

## 0.7.1 — Native apps and navigation (candidate)

- Dedicated Home Apps launcher and App Store, app-specific icons and menu breadcrumbs.
- Help moved to a categorized offline Home app; Storage and Device info are directly under Settings. Wi-Fi and Bluetooth remain under Wi-Fi & Internet.
- Native first-party Bluetooth Messages/Contacts, Email compose/reply and clearer setup errors; no new native privileges for community or developer apps.
- Private dashboard setup for Email, Home Assistant and Lichess; storage and help panels. Retire official Wikipedia listing; existing SDK 2 Wikipedia service remains compatible.
- Both calculator slots remain within the 60,000-byte OTA cap. Signing and approval protections unchanged.

## 0.7.0 — SDK 2 and App Store platform (candidate)

- Bounded declarative pages, buttons, user input, text assets, private data and fixed public service brokers; SDK 1 games remain supported.
- Standard 5 MB package allowance, explicit owner approval up to 10 MB, 500 MB free-space guard and no fixed installed-app count.
- Local developer signing, isolated state directories, signed downloads and in-place update with retained app data.
- Firmware-owned official app handlers, Bluetooth paired-phone selection, storage breakdown, update list and browser SDK 2 preview.
- Existing OTA signing and rollback policy unchanged. Hardware/service tests remain required.

## 0.6.2 — Community App Trust Hotfix

- Pin the official community app public key in the signed runtime; no manual key setup is required for the official catalog.
- Verify the real signed Alien Escape package in offline regression tests; preserve independent firmware signing and recovery.

## 0.6.1 — Community Store and Developer Studio

- Live Cloudflare catalog, real package transfer progress, developer studio and restricted SDK 1 games.
- Separate community signatures and owner review.

## 0.6.0 — development candidate (not published)

- Single-program calculator installation with independent PI84 launcher and P84UPD recovery, exact-version restore/reinstall from retained Pi firmware, and 60,000-byte bounded OTA.
- Restricted declarative grid-game SDK, App Store, My Apps, storage, updates and two original sample games.
- Local web storefront and separately configured shared-catalog Worker/D1 prototype.
- Native build and 196 regression tests passed; actual calculator RAM/flash tests, production hosting, and broader SDK work remain.

## 0.5.3 — 2026-12-23

- Beginner-friendly Home, AI Assistant and categorized Settings; SSH moved into Advanced. Context-sensitive chat/draft options.
- Retained camera, security, conversations and existing settings.

## 0.5.2 — 2026-12-22

- New live camera Speed/Detail profiles, latest-frame capture and digital crop.
- Faster compatible USB framing; read-only dashboard storage.
- Explicit local signed retry for a held release; optional verified public key at fresh install.

## v0.5.1 — 2026-12-21 (candidate)

- Remove standalone Graph and Brave web search apps, routes and setup; retain saved conversation search.
- Six-app Home; no new cloud account or search fee.
- Responsive inline SSH editing with visible normal commands, password-aware masking, bounded nonblocking output, corrected newline handling and scrollback.
- Reject stale checked submissions when the prompt mode changes. Preserve opt-in loopback SSH, authentication and signed OTA protections.

## v0.5.0 — Apps & platform (candidate)

Eight-app Home, dedicated AI Chat, independent camera preview, interactive graph, expanded system monitor, optional authenticated local SSH and optional Brave internet search. Existing signed OTA and power safeguards remain; no community plugin runtime. See [platform guide](docs/PLATFORM.md).

## v0.4.8 (candidate) — 2026-12-21

- Prominent warnings during calculator and Pi updates; never remove power during an update.
- Block software shutdown/restart while checking, staging or activating an update.
- Flush durable settings, history, update records and staged runtime before activation.
- Bounded RAM temporary files, opt-in volatile journal and guarded persistent-state compatibility with a read-only root.
- Existing installations require a separate reviewed bootstrap/service-unit refresh and manual P84UPD replacement. No automatic partitioning or root overlay enablement.

## v0.4.7 (candidate) — 2026-12-21

- Strict Ed25519 trust configuration, HTTPS transport and manifest validation.
- Complete staged file inventory and activation recheck including bytecode rejection.
- Retain the existing signing key, v1 manifest format, calculator protocol and fallback slots.
- Validate manual release assets against the signed archive, and optionally pin signer public-key fingerprint in the protected workflow.
- Add adversarial OTA security tests and documented one-time local stable bootstrap upgrade.

# v0.4.6 — 2026-12-21

Pi84 v0.4.6 adds automatic signed GitHub update checks as soon as regular Wi-Fi connects, every 15 minutes afterward, and one-minute retries after failed checks. Verified Pi releases wait for a fresh idle acknowledgement from the calculator or a safe disconnected interval before activating. Chat requests, drafts, camera sessions, setup, dashboard sessions and older calculator slots are protected. The optional calculator update prompt, manual update and rollback paths, and dedicated updater remain unchanged. Automatic check status is visible in the Pi service log and --update-status.

# v0.4.5 — 2026-12-21

Pi84 v0.4.5 expands appearance customization with twelve presets, four named custom palettes, a live RGB editor, small/normal/large chat text, rounded/square/minimal bubbles, full-width messages, and scrollbar and waiting-animation toggles. The HTTPS dashboard adds color pickers and explicit two-way theme-library sync. This release also exercises the optional OTA prompt introduced in v0.4.4 and retains the dedicated updater and rollback safeguards.

# v0.4.4 — 2026-12-21

Pi84 v0.4.4 adds a centered, optional update prompt with Dismiss and Update buttons, showing the available version before launching the dedicated updater. Dismissals and attempted versions are remembered across app launches, and manual update checks remain available. The Pi also stops auto-triggering older v0.4.2 and v0.4.3 chat slots, making recovery safer after a problematic update. The signed update process, animated updater and saved conversations are unchanged.

# v0.4.3 — 2026-12-21

Pi84 v0.4.3 is a minimal OTA test release. The version number and release notes have been updated to verify that the dedicated P84UPD updater introduced in v0.4.2 can download, verify, install and launch a new calculator version, and that the Pi updates itself through the signed release process. No new features or settings changes are included; keep your existing P84UPD installed.

# v0.4.2 — 2026-12-21

Pi84 v0.4.2 introduces a dedicated lightweight calculator updater that releases chat memory before receiving a new program. Its animated progress bar displays actual received bytes, verification, installation and reconnect stages. The updater checks free RAM before modifying the inactive A/B slot and retains the working version for recovery. Install P84UPD.8xp once (or via optional native USB sync); older installations can launch it directly, while newer Pi84 versions open it automatically. Existing chats, settings, signed Pi updates and recovery remain intact.

# Pi84 release history

## v0.4.1 — 2026-12-21

- Six-digit dashboard PIN with five failed attempts; fixed form origin handling while retaining CSRF and HTTPS.
- Faster CRC validation, verification progress, active-update heartbeat tolerance and backwards-compatible sender keepalives.
- Manual checks prefer newer signed releases even if the calculator is behind; ENTER opens an already verified inactive slot.

## v0.4.0 — 2026-12-20

- Native nearby/saved Wi-Fi manager, chat search, editable favorite prompts, custom instructions and global saved-photo gallery.
- Opt-in, password-protected local HTTPS dashboard with per-session CSRF protection, bounded requests, provider configuration and model ID discovery.
- Separate Groq, OpenAI and compatible-server profiles with vision capability, key isolation and no automatic paid-provider fallback.
- Local extractive context summaries, improved automatic titles, provider-reported quota snapshots and rate-limit cooldown; no extra API calls for titles/summaries.
- Retained-runtime rollback request after a one-time stable bootstrap upgrade; automatic startup probation and calculator A/B recovery preserved.
- Updated guides, menu and heading/list/code accents; signed runtime format unchanged.

## v0.3.4 — 2026-12-20

- 12 MP default still capture, explicit autofocus, two-second preparation and compression before downscaling.
- Pi system information: temperature, CPU, RAM, uptime and both running versions.
- Normal/large chat font and three bubble-spacing modes; persistent display preferences.
- Confirmed Linux restart and shutdown; blocked during OTA probation.
- Configuration default migration preserves custom values.
- Automated unsigned builds and approval-gated GitHub release workflow; refreshed User guide and Latest update.

## v0.3.3 — 2026-12-20

- Menu reordering, scrollbar, persistent MODE shortcut, and confirmation before setup.
- Six persistent color themes, with live preview and unchanged camera palette.
- More visible chat scrolling and page-boundary indicators.
- ALPHA rename; 2nd lifts conversations for cross-page reordering, then saves on 2nd or cancels on CLEAR.
- In-place SQLite ordering migration, new chats at top and existing messages/photos preserved; updated guide and release notes.
- Existing OTA protocol and signed release format preserved.

## v0.3.2 — 2026-12-20

Changes compared to v0.3.1:
- Added the running calculator app version to standard title bars, with space reserved next to connection status.
- Added an offline, 12-topic User guide to Settings with topic navigation and scrollable text.
- Added a Latest update page displaying the current release date, predecessor version and changes.
- Kept the v0.3.1 serial protocol, signed OTA, installation receipt and A/B slot code unchanged so this version can test the earlier updater.
- Release-note metadata is generated into the calculator binary at build time.

## v0.3.1

Receiver-paced calculator OTA, preallocation, CRC/readback, archive diagnostics, running-version confirmation, manual signed GitHub check, and service rollback.

## v0.3.0

Persistent chats, editing/branching, camera viewfinder, model and reasoning settings, token and rate usage, WPA2-AES setup and optional native USB installation.
