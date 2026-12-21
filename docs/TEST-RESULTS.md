# Pi84 v0.3.1 OTA repair validation

## Passed on development host

- CE C/C++ Toolchain v15.0 compiled actual P84A, P84B and PI84 .8xp files.
  Both payloads fit the linker static-memory allocation and the bounded release
  format. Upstream assembly .note.GNU-stack warnings do not prevent linking.
- **46 host tests passed**: all 33 v0.3.0 regressions plus 13 OTA repair tests.
  They include:
  - Complete receiver-paced transfer of the actual compiled calculator payload
    over a Linux PTY with actual C slot storage functions compiled against the
    host mock fileioc. No data before begin ACK; every chunk offset and byte
    count checked; final readback; no commit permission before verification;
    new slot version and receipt reported over a fresh connection.
  - Missing/wrong ACK, write rejection, mid-transfer disconnect, preallocation
    failure, archive failure and metadata failure. Active slot remains intact;
    no running success is claimed for failure.
  - Legacy version confirmation, manual vs automatic checks, remote restart
    only after the calculator acknowledges, request-ID validation, refusing
    activation during probation, and manual activation followed by simulated
    probation failure rolling back to previous runtime.
  - Existing real OpenSSL signing/verification tests, archive tamper rejection,
    traversal and symlink protection, signed staging and failed-version rollback.
  - Existing chat, live camera (simulated), saved conversation, edit branch,
    settings, quota handling, WPA2 configuration and native USB plan tests.
- Runtime offline self-test, Python/shell syntax, nested archive consistency,
  and delivery ZIP integrity checked.

## Not physically tested

The prior log did not contain calculator-side write/archive diagnostics; the
exact original hardware failure is unconfirmed. The new flow fixes observed
protocol and observability weaknesses, not a proven physical root cause.

The physical TI-84 Plus CE (OS 5.2.2), archive garbage collection, fileioc
allocation, real USB transport/re-enumeration, Cesium/CEAshell relaunch and
actual free RAM still need hardware testing. A host mock does not establish
hardware compatibility. Real Pi Zero W installation, Wi-Fi/iPhone portal,
camera/focus, Groq requests and actual signed GitHub deployment also remain
hardware/account-dependent. Native USB helper is retained from v0.3.0; it was
compiled/linked against Bookworm TiLP libraries in the previous release but
has not been tested with a physical calculator. Native auto writes remain
opt-in. No credentials/private signing keys are included.

To test: back up the calculator, locally upgrade Pi bootstrap/runtime to v0.3.1,
get v0.3.1 running on the calculator (manual sideload once if legacy OTA fails),
then publish a controlled higher signed version and watch the real logs.
