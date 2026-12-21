# Pi84 v0.3.0 release validation

## Passed on development host

- CE C/C++ Toolchain v15.0 built both protected native applications (P84A/P84B) and the fixed PI84 launcher, actual TI .8xp files. The final link fits the calculator's static-memory allocation. Upstream assembly .note.GNU-stack warnings do not prevent linking.
- All **33 automated tests passed**, including all 22 v0.2.2 regressions and 11 new tests spanning:
  - preference defaults, limits, legacy settings preservation and migration;
  - persistent conversation history, private database mode, rename/delete, saved photo, edit branch and pagination of long replies;
  - per-model rolling usage and persistent cooldown;
  - mocked Groq stream settings and usage, no photo API call for text-only GPT, 429 Retry-After handling;
  - WPA2/RSN+CCMP hotspot configuration generation;
  - signed runtime native-asset integrity and native sync plan (unrelated variables, existing shared libraries, inactive slot verification, interrupted write and commit sequencing);
  - full simulated USB/pyserial PTY session with settings, live frames, stills, saved photo review, editing, conversation list/delete and cooldown without repeated API requests.
- Earlier regression suite includes real OpenSSL Ed25519 signature validation, tampered archive rejection, traversal/symlink protection, version/downgrade safeguards, staging and rollback, slot checksum/metadata simulation and actual compiled calculator payload transfer over PTY.
- Native USB helper compiled and linked on Linux x86_64 with the Debian Bookworm TiLP development and runtime libraries. Running the read-only list command with no TI-84 Plus CE attached safely returned failure; no device was written.
- Bundled runtime offline self-test, Python syntax, shell syntax and release ZIP integrity checked.

## Not tested on target hardware

- Native TI USB transfer to a real calculator (including exact model detection, reading and writing archived files, and TiLP transfer/readback behavior on OS 5.2.2); leave auto native USB writes OFF until the probe and a controlled manual sync have succeeded.
- Real calculator screen/UI performance, key presses, launcher handoff, actual free RAM, protected program writes, archive GC, and recovery after interrupted writes on the TI OS.
- Real Pi Zero W ARMv6 installation, actual iPhone/Windows captive portal compatibility, physical camera/focus, live preview frame rate and sustained USB throughput.
- Real Groq requests using the user's API key, provider quotas and model availability, actual GitHub startup downloads and rollback on a physical Pi.
- No claim of measured boot speed, battery life or camera FPS.

Passing host tests does not prove physical compatibility. Back up first, use the regular serial upgrade path, and test the new features one at a time. No credentials or signing private key are bundled.
