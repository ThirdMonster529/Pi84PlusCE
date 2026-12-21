# Pi84 v0.3.3 validation — 2026-12-20

## Passed on development host

- CE C/C++ Toolchain v15.0 compiled both real calculator slot binaries and
  the PI84 launcher. Packaged runtime and TI checksums passed validation.
  Upstream .note.GNU-stack linker warnings are retained; no compilation failures.
- All **55 host tests passed**: the previous 49 regressions plus six new
  ordering, migration, serial move/rename, theme and scrollbar tests.
  - SQLite migration preserves the old most-recent order, conversation IDs,
    titles, messages and photos. Chats created by a rolled-back old runtime
    are placed first when reopening with the new runtime.
  - Preview moves across three pages do not mutate persistent order.
    Confirmed moves survive reopening the database. Renaming, selecting and
    receiving messages do not reorder chats. Deletion/new-chat behavior,
    invalid IDs/positions and manually chosen names are covered.
  - Real Linux PTY protocol exercises FEATURES negotiation, CHAT_MOVE preview
    and commit, CHAT_RENAME, invalid payload rejection and persisted order.
  - Host C tests cover theme record round trips, archive failure, malformed
    records, fallback, and bounded scrollbar geometry (including short and
    long pages and both endpoints).
  - Existing receiver-paced OTA regression sends the actual v0.3.3 payload
    to a simulated v0.3.2 calculator, verifies readback and reports the
    installed version after reconnect. Other tests cover rejected/missing
    ACKs, interruption, allocation/archive/metadata failures, rollback,
    signed archive validation, remote restart approval and compatibility.
  - Existing model/preferences, chat, simulated camera, rate handling,
    network setup, native USB plan and offline guide tests continue to pass.
- Existing stable Pi bootstrap and calculator A/B slot handling are unchanged.
- Offline runtime self-test, source/shell syntax, nested archive validation
  and delivery ZIP integrity checked.

## Physical hardware validation still required

No physical Pi Zero W, TI-84 Plus CE, or camera is connected to the development
host. The binaries compile and the protocol/storage behavior passes mocks and
PTY tests, but the actual screen, key feel, theme archive/garbage collection,
USB link and live camera must be checked on the user's hardware.
Real GitHub OTA additionally requires signing with the user's existing private
key and publishing the required assets under tag v0.3.3. No private key,
Wi-Fi credentials or API key are included.

Suggested hardware checklist: update both devices from v0.3.2 through GitHub;
verify v0.3.3 and running_confirmed; scroll to bottom of Settings; cancel
setup and verify Wi-Fi stays connected; preview, save and reopen themes; rename
a chat with ALPHA; move it across a 6-chat page boundary with 2nd and confirm
or cancel; restart the Pi and check that confirmed ordering is retained; scroll
through long chat history and check older/newer arrows.
