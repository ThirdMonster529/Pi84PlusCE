# Pi84 v0.5.3 candidate validation — 2026-12-23

- [Unsigned CI build 57](https://github.com/ThirdMonster529/Pi84PlusCE/actions/runs/51361305484): 181 regression tests, runtime self-test and shell checks passed. Slot A payload 47,641 bytes, slot B 47,652; respectively 359 and 348 bytes remain under the existing 48,000-byte OTA limit. Updater code/data 26,338 bytes and static RAM 6,949 bytes.
- Verified artifact ZIP SHA-256 `b5f906f7d55467aa86e1e162236764455c0df2af9764a6f56f5d4310a9f9f2ad`, all eight internal checksums, manifest/runtime size and digest, generated asset identities and every runtime archive entry against synchronized source.
- Two additional host C navigation tests passed locally; final CI will also run them. Host rendering of the real menu drawing code checked Home, AI Assistant, Settings and submenus at 320x240. Physical calculator navigation/rendering remains untested.
- No production signing key accessed, no release published.

# Pi84 v0.5.2 candidate validation — 2026-12-22

- [Unsigned CI build 52](https://github.com/ThirdMonster529/Pi84PlusCE/actions/runs/51235921137): 180 tests, runtime self-test and shell syntax checks passed. Pinned CEdev built both slots, launcher and updater. P84A payload 47,260 bytes, P84B payload 47,268 bytes: 740 and 732 bytes remain under the unchanged 48,000-byte OTA limit. Updater code/data 26,338 bytes and static RAM 6,949 bytes.
- SHA-256 of downloaded build ZIP matches GitHub's digest: `bdd1cfbfdf2354cfc16bd7739c0a9b7204834c748687458fa3936669be7be6bc`. All eight internal checksums match; signed-manifest format and runtime size/hash checked (unsigned candidate only). Every runtime archive entry matches synchronized source.
- Tests cover 80x60 / 160x120 palettes, crop behavior, bounded MJPEG buffering and cancel, native host C/Python packet compatibility, explicit one-shot exact held-release retry and rejection of foreign keys/downgrades. Real Pi Zero W throughput, IMX708 camera behavior and calculator drawing still need hardware testing. No production signing key accessed.
- Final synchronization also adds a negotiated-viewfinder PTY regression test, to be run in subsequent CI.

# Pi84 v0.5.1 candidate validation — 2026-12-21

- [Unsigned CI build](https://github.com/ThirdMonster529/Pi84PlusCE/actions/runs/50973485007) compiled both actual calculator slots, launcher, updater and runtime with pinned CEdev v15.0. All **170 regression tests** (including 14 new terminal/stream/UI/wire tests and the earlier signed OTA tests), runtime self-test and shell syntax checks passed. The release job was skipped.
- P84A: 46,831-byte file / 46,755-byte OTA payload; P84B: 46,849 / 46,773. Both fit the unchanged 48,000-byte OTA limit. P84UPD: 16,599 bytes; 26,264 bytes code/data and 6,949 bytes static RAM.
- Verified GitHub artifact ZIP SHA-256: `2254c7fc4a2712fa7f69dc551b155f65a73eee0bf7332708d0570d283ab84c18`. All eight checksums, manifest/runtime matching, strict extraction and source comparison passed. Synced the generated calculator files and metadata from this passing build.
- Real isolated Linux PTYs, host C UI tests and emulated calculator wire verified prompt separation, nonblocking polling, masking transitions, stale line rejection, legacy replies and removal of old requests. Physical TI/Pi responsiveness, actual OpenSSH account authentication and on-device UI rendering remain to be verified. Password prompt detection after login is best effort; manually mask unusual prompts.
- No production signing key used; no merge or OTA publication during testing.

# Pi84 v0.5.0 candidate validation — 2026-12-21

- 14 isolated new host tests passed. GitHub's additional PTY integration test verified v0.4.8 feature negotiation, graph/system frames and refusal of unconfigured terminal/search.
- [Unsigned CI build 42](https://github.com/ThirdMonster529/Pi84PlusCE/actions/runs/50965725696) compiled the real calculator binaries with pinned CEdev v15.0. All **164 automated tests**, runtime self-test and shell checks passed. Release job skipped.
- P84A: 47,767-byte file / 47,691-byte OTA payload; P84B: 47,782 / 47,706. Both under the unchanged 48,000-byte limit. P84UPD: 16,598 bytes, code/data 26,264 and static RAM 6,949. A first build correctly refused an oversized payload; condensed built-in help and retained detailed platform docs.
- Artifact ZIP SHA-256 verified against GitHub: `b711668f49fd6401f9948b9daf3f57e44879a0760c326400a40de653e1768ef5`. All eight package checksums, manifest/runtime verification, strict extraction, and bundled source comparisons passed. Checked-in binaries and generated metadata synchronized from that tested artifact.
- Pi Zero W on-device responsiveness, camera, physical controls, actual free calculator RAM, authenticated SSH login, and a live Brave account need hardware/integration testing. No production key was used. No merge, signing or OTA publication during candidate testing.

# Pi84 v0.4.8 candidate validation — 2026-12-21

- Ten isolated host tests passed: root storage guard, required maintenance mode, durable file and directory ordering, staged tree flushing, SQLite synchronous mode, canceled update bridge protection, and exclusive software power guard.
- [Unsigned CI build](https://github.com/ThirdMonster529/Pi84PlusCE/actions/runs/50939914355) rebuilt the actual slots, launcher, updater and runtime using CEdev v15.0. All **149 automated tests**, runtime self-test and shell checks passed. The release job was skipped. Updater code/data 26,264 bytes, static RAM 6,949 bytes.
- Artifact ZIP SHA-256 verified against GitHub: `664963d5e7955e0d503c660a5760fc93a0103bc43e1e27b3bc19292ef2942f17`. All eight package checksums and the manifest/runtime match passed; synchronized generated binaries and confirmed each bundled source matches the candidate.
- Physical calculator rendering, SD power-cut resilience, switch wiring and a provisioned read-only-root deployment require hardware testing. No production signing key is used for candidate testing.

# Pi84 v0.4.7 candidate host validation — 2026-12-21

- 24 isolated security tests passed using real OpenSSL ephemeral Ed25519 keys, inert fixtures, and mocked HTTP. Rejection checks include corrupt signatures and archives, foreign signing keys, signed downgrades, tampered failed-release records, unsigned cache files, links, malformed manifests, changed staged files, and altered manual assets. Tests preserve the running runtime.
- [Unsigned CI build 33](https://github.com/ThirdMonster529/Pi84PlusCE/actions/runs/50924360813) used pinned CEdev v15.0 and rebuilt both slots, launcher, updater and runtime; all **139 automated tests passed**, including the 115 existing regression tests and 24 security tests. The v0.4.7 runtime self-test and shell syntax checks passed. The release job was skipped.
- The downloaded artifact SHA-256 matches GitHub’s reported digest, `6d7e268556402278abb64a6d6f44b2cfb093d81eefa7ca00bd5efc0f65737908`. All eight package checksums and the manifest/runtime matching check passed; generated assets were synchronized to the candidate source. Real Pi/TI hardware tests and a real signed-network transition remain outstanding.
- No production key or release publishing was used.

# Pi84 v0.4.6 validation — 2026-12-21

- CEdev v15.0 rebuilt both slots: P84A 43,744 bytes (43,668-byte OTA payload), P84B 43,743 bytes (43,667-byte payload), below the unchanged 48,000-byte updater limit. The updater is 16,511 bytes; 26,057 bytes code/data and 6,949 bytes static RAM. Slot B static RAM is 56,576 bytes.
- 115 automated tests passed, including 13 new scheduler tests: delayed/reconnected Wi-Fi, 15-minute checks, one-minute retries, probation, expired tickets, active chat/camera, old slots, dashboard/setup, disconnected workers/transfers, manual-bridge serialization, stale/incorrect nonce, activation write failure and bounded restart recovery. Real Linux PTY verifies the reservation; the existing stable bridge is exercised via its actual request/response files with the network staging function mocked.
- Prior real-binary 0.4.5-to-0.4.6 simulated OTA transfer passes. Runtime self-test and installation script syntax checks pass; the runtime archive matches the checked-in Python and calculator files.
- The physical Pi/TI idle handshake, real signed GitHub transition from 0.4.6 to a future release, and behavior on Raspberry Pi Zero W require a hardware test. No private signing key was accessed. The owner must approve the signed release workflow.

# Pi84 v0.4.5 validation — 2026-12-21

- CEdev v15.0 built the two actual chat slots with ZX0 self-extracting compression; P84A is 43,526 bytes (43,450-byte OTA payload) and P84B is 43,515 bytes (43,439-byte payload). Both fit the existing 48,000-byte limit without modifying the installed helper. The matching updater is 16,511 bytes, with 26,057 bytes code/data and 6,949 bytes static RAM. The chat slot B static RAM is 56,568 bytes.
- 102 automated host tests passed, including six new appearance tests: palette parity, readable preset colors, archived custom profile round trips, legacy AppVar migration, malformed records, invalid dashboard changes, and bidirectional Linux PTY sync. Previous OTA tests transfer the actual new payload from 0.4.4 through the simulated C receiver and check rollback and consent behavior.
- Runtime self-test passed; all four installation/diagnostic scripts passed shell syntax checks.
- Real TI-84 GraphX rendering, small font legibility, ZX0 decompression, USB, and archive behavior require physical hardware testing. The signed-release workflow still requires the owner's approval. No private signing key was accessed.

# Pi84 v0.4.4 validation — 2026-12-21

- CEdev v15.0 rebuilt both slots, the launcher and matching updater. Both
  slot payloads are under the 48,000-byte limit. The updater's code/data and
  static RAM budgets are unchanged.
- 96 automated host tests passed, including archived dismissal persistence,
  invalid/malformed offers, newer-version eligibility, legacy-slot probe
  suppression, explicit manual retry, and the v0.4.3-to-v0.4.4 real-payload
  simulated transfer. A runtime self-test validates the bundled assets.
- The centered GraphX modal, keyboard interactions and actual archive
  writes on the physical calculator require hardware validation. The
  signed-release workflow still requires owner approval.

# Pi84 v0.4.2 validation — 2026-12-21

- CEdev v15.0 built the two actual calculator slots, launcher and standalone
  P84UPD; the updater is approximately 16 KB compressed and 26 KB code/data,
  with about 7 KB static RAM. Build budgets cap those sizes at 20,000 bytes,
  32 KiB and 12 KiB respectively. Shared runtime libraries and OS overhead
  still affect actual available calculator RAM.
- 91 automated host tests passed, including a real 0.4.2 binary streamed
  across Linux PTY and verified/committed using the actual C receiver with
  simulated variable storage. Additional tests cover insufficient RAM
  preserving both slots, invalid headers, cancellation, a known stored slot,
  one-shot handoffs, probe-only updates and the bundled helper file.
- The runtime self-test validates all bundled calculator file identities.
  CI must pass before the owner approves the protected signing workflow.
- Physical TI-84 USB/GraphX, os_RunPrgm handoff, archive garbage collection,
  and actual free calculator RAM still require a hardware test. No signing
  key was used locally. Existing installations need a one-time helper transfer.

# Pi84 v0.4.0 validation — 2026-12-20

- CEdev v15.0 built actual P84A/P84B and PI84 files. Both calculator files
  are approximately 46.5 KB, below the 48,000-byte program payload limit.
  The generated runtime archive passed format validation and runtime self-test.
- **81 automated host tests passed** (all 67 v0.3.4 regressions and 14 new
  v0.4.0 tests). No test required a live paid API key or physical camera.
- The Linux PTY harness transferred the actual new calculator slot from
  running v0.3.4, including receiver pacing, CRC/readback, archive commit
  simulation and receipt after reconnect. New panel tests checked favorites,
  search, global photo preview, custom instructions, provider capability and
  rollback restart acknowledgement.
- Provider fixtures verify separate bearer keys, no redirect forwarding,
  endpoint changes not inheriting credentials, HTTPS restrictions and
  local no-key HTTP policy, correct image payload and usage reporting.
  SQLite tests cover favorites, literal search, gallery, automatic/manual
  titles, bounded local context excerpts and edit history isolation.
- The dashboard test opened a real ephemeral TLS listener on loopback, verified
  its self-signed certificate, exercised authentication, secure session
  cookie, CSRF and Origin checks, escaped stored markup, tested no secret
  echo, changed preferences, and signed out. Expired sessions fail closed.
- NetworkManager commands, power actions and camera preview are mocked on
  host. Wi-Fi scans parse escaped SSIDs, reject unknown saved profiles and
  refuse network changes during OTA probation. Initial Wi-Fi setup can now
  join without a Groq key. The new bootstrap rollback bridge checks retained
  paths, symlinks, owner permissions, probation and restart approval.
- **Not tested on the physical calculator/Pi:** live camera/AF, Wi-Fi switch
  or hotspot UI, device display and USB/archive operations, live provider
  API acceptance, Pi Zero TLS performance, explicit retained-runtime
  activation, and actual power actions. Manual rollback requires the optional
  one-time bootstrap upgrade; existing automatic rollback is retained.
- GitHub Actions builds unsigned artifacts on development/main pushes. A
  separate manually dispatched, owner-approved signing job is required
  for publication. The local test never used the production signing key.
