# Pi84 v0.2.1 release validation

## Passed

- CE C/C++ Toolchain v15.0: fixed PI84 launcher and P84A/P84B native applications compiled. All are provided as actual TI transfer files. Toolchain emits upstream assembly .note.GNU-stack warnings; linking succeeds.
- All 21 automated host tests pass, including a new regression test for fresh setup credentials and preservation of custom credentials, the 13 prior serial/chat/portal/camera/wrapping tests, and seven OTA tests:
  - archive path traversal and symlink rejection
  - version and downgrade validation
  - TI transfer header, slot name, payload/checksum validation
  - actual OpenSSL Ed25519 signature validation; tampered runtime rejection; signed staging, duplicate-stage recovery, interrupted activation rollback, failed-version skip (network mocked)
  - correct inactive calculator slot selection and probation deferral
  - Linux PTY/pyserial transfer of the actual calculator payload, every offset, length and CRC32 checked
  - host-compiled C slot checksum/metadata and simulated flash-archive failure, demonstrating the active slot marker remains intact.
- Bundled runtime offline self-test, Python syntax and shell syntax checked.

## Not tested on target hardware

- Exact OS 5.2.2 launcher behavior in Cesium/CEAshell, fileioc protected-program writes, real archive GC, live two-slot restart/rollback and available TI RAM. Host mocks cannot validate real OS storage.
- Real Pi Zero W boot, Bookworm/Trixie hotspot and camera drivers, actual Groq requests, Internet/GitHub downloads and startup probation on a physical Pi.
- Exact Arducam sensor and autofocus.
- Actual startup time and energy consumption.

Do not treat passing simulated tests as proof of hardware compatibility. First test the native launcher, chat, camera and captive portal using the hardware checklist, then publish a small v0.2.2 update. Back up first.
