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
