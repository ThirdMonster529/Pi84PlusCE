# Pi84 0.6.0 development checkpoint — not a release

This source candidate implements the core single-program receiver and restricted
community game prototype. It must not be signed or published as-is.

## Recovery
- PI84 remains an independent tiny launcher; one permanently installed main
  program P84A and separate P84UPD. The signed runtime/build still carries an
  A/B distribution pair for legacy format compatibility, not two required
  installed calculator programs. The single-protocol receiver writes A only.
- Install the matching stable Pi bootstrap locally before expecting >48,000
  byte OTA; existing bootstrap validates the 48,000-byte maximum. Install the
  matching PI84 launcher and P84UPD manually using TI Connect CE or a deliberate
  native sync once. Never overwrite the updater through ordinary OTA.
- New P84UPD supports ALPHA restore (current or up to 9 older compatible local
  payloads, v0.5.3+), exact confirmation and reinstall. Existing signed release
  directories are the local trust boundary. A fresh 0.6.0 install has no older
  backups until prior releases have been retained. No network needed for restore.
- On complete launch with valid marker, A deletes legacy B. Single-slot transfer
  checks RAM before invalidating and replacing A; a failed or interrupted
  transfer can leave no valid main program. Restart P84UPD and recover from Pi.
- Calculator rollback to v0.5.3 uses its old UI and no apps. Pi runtime rollback
  to pre-0.6 requires matching old recovery tooling; do not assume the new
  updater works against older Pi services. Test real migration and compatibility.
- 60,000 bytes is a transfer-format/host-test target, not verified calculator
  RAM capacity. CE executable (decompressed) size and static memory must also
  fit. Use the 60,000-byte synthetic boundary test, then real CEdev build and
  physical hardware RAM/USB/flash/launch test before publishing.

## App prototype
Home > Apps. ENTER opens details; ENTER installs (no permissions), then ENTER
plays. DEL confirms uninstall. 2nd switches Store/My Apps; ALPHA cycles store
rankings or opens Storage from My Apps. CLEAR backs out. Both games are original:
Star Courier (collect stars, then launch) and Crystal Maze (navigate to goal).
Pixel-art icons are included in the web preview and calculator wire view.
SDK 1 is intentionally data-only: 10x8 grids and bounded movement, no arbitrary
code, shell, secret access, network or writable filesystem from packages.
Install records live under community-apps and are size bounded. Community
signing verification is separate from firmware. See appstore/README.md for
optional catalog deployment; no hosting or credentials changed.

## Test status
Run `PYTHONPATH=pi python -m unittest discover -s tests -p test_v060_candidate.py -v`.
The host C receiver is compiled with GCC using a mocked TI file API; this tests
real C transfer state-machine and data boundaries, not CE RAM/flash behaviour.
The original v0.5.3 binary files are not new builds. Run CEdev v15.0
`python tools/build_release.py` to regenerate calculator assets and runtime.
Legacy regression tests assuming A/B OTA will need explicit legacy fixtures
and new single-protocol integration tests; never waive this release gate.
Remaining: actual 60KB CE build and hardware tests, full backward compatibility,
USB/camera benchmarking and optimization, full SDK, website integration,
signed revocation, account/submission moderation and free quota validation.
