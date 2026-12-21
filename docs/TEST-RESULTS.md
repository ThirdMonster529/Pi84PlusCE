# Pi84 v0.3.4 validation — 2026-12-20

- CEdev v15.0 built real P84A/P84B and PI84 files; both slot payloads fit the
  48000-byte bound and the archive passed format validation.
- **67 automated host tests passed** (55 prior tests and 12 new tests).
  Camera tests exercise 4608 × 2592 JPEG compression before downscaling,
  explicit AF command settings, cancellation and fixed-focus configuration.
  Configuration tests cover in-place migrated defaults, custom values,
  missing partners, future hotspot default changes and malformed files.
  System telemetry and power tests use /proc fixtures and mocked systemd
  commands; USB requests are exercised over a Linux PTY. Display C helpers
  are compiled and tested with mocked archived AppVars, including all
  scale/spacing combinations and independent theme preservation.
- Previous camera preview, chat/preferences, quota, Wi-Fi setup, conversation
  reordering, signed release/rollback and receiver-paced calculator OTA
  regressions still pass. The real compiled v0.3.4 slot is used in the
  simulated v0.3.3 -> v0.3.4 transfer.
- The stable bootstrap and OTA wire format are unchanged. Physical Pi Zero W
  12 MP capture, autofocus, real API acceptance, display rendering,
  AppVar archive behavior, safe shutdown/reboot and USB transfer require
  hardware testing. No real shutdown command was executed in host tests.
- GitHub Actions is configured to build unsigned artifacts on push. The
  protected release job requires a manual dispatch, prior build success,
  owner approval and the signing environment's private key secret.
