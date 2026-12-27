# Pi84 wire protocol v1

USB CDC ACM (calculator is the USB device, Raspberry Pi is the host). 115200 requested baud; CDC is USB rather than a physical UART. The Pi checks for USB ID 16c0:05e1, the CE srldrvce CDC descriptors.

## Frame

| Offset | Field | Bytes |
|---:|---|---:|
| 0 | Magic/version: 50 38 34 01 hexadecimal | 4 |
| 4 | Message kind | 1 |
| 5 | Request ID, little endian | 2 |
| 7 | Payload length, little endian, <= 1024 | 2 |
| 9 | Payload | 0–1024 |
| 9 + length | CRC-16/CCITT-FALSE, little endian | 2 |

CRC initial value 0xffff, polynomial 0x1021, no final XOR; covers kind, ID, length and payload, excluding magic and CRC. Both implementations tolerate fragmentation and reject corrupted CRCs. In-flight application requests use nonzero request IDs; status uses ID 0. A corrupt length may delay resynchronization until the bounded frame buffer fills or the link is reset; there is no retransmission layer in v1. USB already supplies its own link integrity checks.

## Commands (calculator to Pi)

| Kind | Name | Payload |
|---:|---|---|
| 1 | HELLO | ASCII PI84/1, ID 0 |
| 2 | CHAT | ASCII prompt |
| 3 | CAPTURE | Empty |
| 4 | IMAGE_CHAT | Optional ASCII prompt, uses last capture |
| 5 | NEW_CHAT | Empty |
| 6 | SETUP | Empty |
| 7 | CANCEL | Empty, uses active request ID |
| 8 | DISCARD | Empty |
| 9 | UPDATE_CHECK | Running slot byte (0=A, 1=B), little-endian uint32 version |

## Responses (Pi to calculator)

| Kind | Name | Payload |
|---:|---|---|
| 129 | STATUS | ASCII state LF detail, or SETUP LF SSID LF password |
| 130 | CHUNK | ASCII response delta, up to 1024 bytes |
| 131 | DONE | Empty |
| 132 | ERROR | ASCII error |
| 133 | PREVIEW_BEGIN | Width byte (160), height byte (120) |
| 134 | PREVIEW_DATA | Little-endian uint16 offset, then up to 1022 palette bytes |
| 135 | PREVIEW_END | Empty |
| 136 | UPDATE_BEGIN | Inactive slot byte, uint32 version, uint16 size, uint32 CRC32 (all LE) |
| 137 | UPDATE_DATA | uint16 LE offset + up to 1022 raw program bytes |
| 138 | UPDATE_END | Empty |
| 139 | UPDATE_NONE | Empty or ASCII WAIT during Pi startup probation |

Camera preview is 19,200 bytes. Palette cube: 16 + 36*r + 6*g + b, each of r,g,b 0–5. The TI UI reserves lower palette entries for itself. The preview receiver checks every offset and final byte count.

The calculator polls HELLO every ~2 seconds and treats the Pi as lost after ~9 seconds without status. Native code receives without blocking and handles partial writes. One background Pi job at a time; cancellation requests signal the active worker, but blocked HTTPS operations may take until socket timeout to exit. Jobs time out after ~100 seconds without progress at the calculator. A fresh USB port results in a new session; no durable idempotency or response replay is implemented.

## Security

Local physical USB trust model; no authentication on the serial interface. The Wi-Fi setup passphrase may be displayed on the physically connected calculator. Key and Wi-Fi password are never sent in chat requests; the API key stays in the Pi's root-only settings.

## OTA addition
Version is major<<16 | minor<<8 | patch. Calculator files are the protected native program payload without the TI transfer header or two-byte variable length. The Pi validates the .8xp header and checksum before transferring that exact inactive-slot payload. The calculator validates each offset, total length, native token, CRC32 and readback before archiving and committing its metadata. OTA is compatible with the existing framing and does not require flashing TI OS. The calculator trusts the connected Pi; the Pi verifies GitHub releases using a pinned Ed25519 public key. See OTA.md.

## v0.3.0 extensions (same frame format)

Modern capability is announced by PREF_STATE after HELLO. Legacy clients may ignore unknown frames. A modern calculator requests CHAT_CURRENT to activate durable history.

| Kind | Command | Payload |
|---:|---|---|
| 10 | PREF_SET | model u8, effort u8, max tokens u16, length u8 |
| 11 | CHAT_LIST | list page u16 |
| 12 | CHAT_OPEN | conversation ID u32 |
| 13 | CHAT_PAGE | page u16 (0=newest) |
| 14 | CHAT_RENAME | conversation ID u32 + ASCII title |
| 15 | CHAT_DELETE | conversation ID u32 |
| 16 | EDIT_CHAT | saved user-message ID u32 + replacement prompt |
| 17 | LIVE_FRAME | Empty; request one 160x120 palette frame |
| 18 | LIVE_STOP | Empty; stop capture process and clear attachment |
| 19 | CHAT_CURRENT | Empty; current saved conversation, newest page |
| 20 | USAGE_GET | Empty |
| 21 | SAVED_PHOTO | saved user-message ID u32 |

| Kind | Response | Payload |
|---:|---|---|
| 140 | PREF_STATE | same five-byte encoding as PREF_SET |
| 141 | LIST_BEGIN | page u16, more u8 |
| 142 | LIST_ROW | conversation ID u32, message count u32, title ASCII |
| 143 | PAGE_BEGIN | conversation ID u32, page u16, older-page flag u8 |
| 144 | MESSAGE_BEGIN | message ID u32, role u8 (0=user, 1=assistant), photo flag u8 |
| 145 | MESSAGE_DATA | ASCII text fragment |
| 146 | MESSAGE_END | Empty |
| 147 | USAGE_STATE | six u32 (minute requests/tokens, day requests/tokens, last input/output), flags u8, cooldown seconds u32 |
| 148 | LIVE_END | Empty; live frame complete |
| 149 | CHAT_TITLE | ASCII title |

Defaults and enums: model 0 GPT-OSS, 1 Qwen, 2 custom (display-only); effort 0 none, 1 low, 2 medium, 3 high; length 0 concise, 1 balanced, 2 detailed. Supported caps 512, 1024, 1536, 2048, 3072, 4096. Usage flags: bit 0 last call exact, bit 1 both rolling-window totals exact. All numeric types are unsigned little endian.

List pages contain at most six conversations; history pages at most six display parts, with each part bounded to 2800 characters. A long response may have multiple parts with the same message ID. Current history and subsequent successful replies are stored only for modern clients; older clients continue to use ephemeral context. SAVED_PHOTO uses PREVIEW_BEGIN/DATA/PREVIEW_END without setting a new attachment. LIVE_FRAME uses PREVIEW_BEGIN/DATA/LIVE_END. CAPTURE stops live preview before obtaining a still image. Both still and live preview are bounded and offset checked. Preference/usage/list/page commands are terminated by DONE or ERROR.

## v0.3.1 reliable calculator OTA and manual GitHub bridge

The frame format is unchanged. A v0.3.1 Pi responds to HELLO with UPDATE_CAPS
(150), ID 0, payload byte 1. Old clients ignore it; new clients fall back to
the five-byte UPDATE_CHECK if it is absent. No protocol version reset is required.

| Kind | Name | Payload |
|---:|---|---|
| 22 | UPDATE_ACK | active request ID; phase byte + LE u16 offset, or phase 3 + ASCII rejection reason |
| 23 | UPDATE_REPORT | ID 0; running slot u8, version u32, receipt code u8, target slot u8, target version u32 |
| 150 | UPDATE_CAPS | ID 0, byte 1 |
| 151 | UPDATE_READY | Empty; receiver has verified payload and Pi has recorded it; calculator may commit |
| 152 | UPDATE_REPORT_OK | ID 0; empty |
| 153 | UPDATE_PROGRESS | ASCII status text |

An extended UPDATE_CHECK (9) consists of the old five bytes plus a flag byte:
1 = receiver-paced automatic/local check; 3 = receiver-paced manual check.
If a local newer version exists, that is sent first. Otherwise a manual check
requests the signed release check through the stable bootstrap. UPDATE_NONE
contains WAIT during probation, RESTART when a new Pi release has been staged
and verified, or a human-readable result (empty for an automatic no-update).

Acknowledged protocol sequence:
1. Pi sends UPDATE_BEGIN (136) with unchanged 11-byte header.
2. Calculator allocates inactive slot's complete size, sends ACK phase 0 offset 0.
3. Pi sends exactly one UPDATE_DATA (137), maximum 512 program bytes plus
   offset. Calculator sends ACK phase 1 with cumulative byte count after write.
   Repeat only after receiving the exact expected ACK.
4. Pi sends UPDATE_END (138). Calculator verifies count, CRC32 and readback;
   sends ACK phase 2 with total byte count.
5. Pi persists awaiting_install and sends UPDATE_READY (151). Calculator exits
   the USB/GraphX context, archives the program, verifies marker and tries to
   launch the target slot directly. Any rejection before commit sends phase 3.
6. After reconnect the running calculator reports the compiled version and
   slot plus optional P84UR diagnostic receipt. The Pi records running_confirmed
   for the expected target only. It acknowledges UPDATE_REPORT with 152.
   Receipt codes 0 no receipt; 1 committing; 2 committed; 3 readback failure;
   4 program archive failure; 5 metadata write failure; 6 metadata verification
   failure; 7 launch failure. Receipt target fields are zero for code 0.
   P84UR is RAM-only and is not an authoritative slot marker.
7. Manual remote restart uses UPDATE_NONE payload RESTART, then ACK phase 4
   offset 0. The backend requests activation through the local root-owned
   bootstrap bridge. The bootstrap stops the old process before changing the
   symlink; the existing 30-second startup probation/rollback applies.

ACK waits are bounded: 12 seconds per step and 95 seconds for transfer.
A wrong offset, missing ACK, CANCEL or link loss stops rather than replaying
a possibly already-written chunk. The next manual attempt begins again.
For legacy clients the Pi paces 256-byte chunks at 25 ms plus a short initial
delay; it cannot know their internal write/archive success, so those transfers
remain unconfirmed until a later version report or version check. No automatic
native USB write is allowed to compete with a recent serial install.

## v0.3.3 conversation ordering

The frame format and OTA protocol remain unchanged.

| Kind | Name | Payload |
|---:|---|---|
| 24 | CHAT_MOVE | chat ID u32, zero-based global destination index u32, commit u8 (0 preview, 1 commit) |
| 154 | FEATURES | ID 0, one byte; bit 0 indicates CHAT_MOVE support |

The Pi advertises FEATURES after HELLO. Older clients ignore this unsolicited
frame; new calculators only offer move mode when the capability is present.
A CHAT_MOVE response uses the existing LIST_BEGIN, LIST_ROW, and DONE frames,
returning the destination page (index divided by six). A preview generates the
prospective order from the persisted list without modifying the database. A
commit applies the same move in one SQLite transaction. Cancel simply reloads
the original page using CHAT_LIST. New chats are inserted at the top; opening,
renaming or replying does not alter their positions. Invalid IDs, destinations,
or commit flags return ERROR. Chat renaming uses the unchanged CHAT_RENAME.
The theme setting is local to the calculator, not sent over USB.

## v0.3.4 system information and power control

| Kind | Name | Payload |
|---:|---|---|
| 25 | SYSTEM_GET | Empty |
| 26 | POWER | Single byte: 0 reboot, 1 poweroff |
| 155 | SYSTEM_STATE | Pi version u32, temperature in tenths C i16, RAM total and available MiB u16 each, CPU percent u8, uptime seconds u32 |

FEATURES (154) bit 0 still advertises conversation ordering; bit 1
advertises system information; bit 2 advertises power controls. Legacy
clients and Pi versions continue to work. The response is followed by
DONE or ERROR. Unavailable values are encoded as temperature -32768,
RAM total 0, CPU 255, or uptime 0xffffffff. The Pi samples CPU counters
over 200 ms and serves telemetry only on request. The calculator refreshes
every three seconds only while its system screen is open.

POWER only accepts enumerated commands on the physical Pi84 link. It
rejects pending OTA probation, a duplicate/pending power action and
invalid payloads. Linux PID 1 schedules an orderly action four seconds
later; DONE means the request was scheduled, not that shutdown is complete.
The calculator requires a confirmation with Cancel selected by default.

## v0.4.0 additions

Existing packet types, preference wire, feature bits 0–2, OTA CRC and signed
manifest format remain compatible. Feature bit 3 advertises tools. Newer
calculator apps hide tools on older Pi runtimes.

- Request 27 TOOL_LIST: u8 category, u16 page, optional <=100 ASCII search
  characters (only category 3). Categories 0 nearby Wi-Fi, 1 saved Wi-Fi,
  2 favorites, 3 search, 4 gallery, 5 dashboard, 6 providers, 7 instructions.
- Response 156 TOOL_BEGIN: u8 category, u16 page, u8 more. Response 157
  TOOL_ROW: u32 id, u32 auxiliary, title (max 40) + newline + detail
  (max 78). Up to six rows. Response 158 TOOL_TEXT: bounded ASCII <=480,
  used for dashboard credentials, instruction editor, favorite text.
- Request 28 TOOL_ACTION: u8 action plus data. 1 saved profile index u32
  (session cache validated against NetworkManager), 2 fetch favorite u32,
  3 save favorite body <=480, 4 delete favorite u32, 5 photo (chat u32,
  message u32) with ordinary preview frames, 6 provider selection u8,
  7 save custom instructions <=480, 8 close dashboard (no body).
- Response 159 PROVIDER_STATE: u8 vision-enabled then provider/model label
  ASCII. Existing PREF_STATE model index 2 means custom; active custom
  token/length settings can be saved without selecting a different provider.
- Response 160 QUOTA_STATE: five u32 values (request remaining/limit,
  token remaining/limit, snapshot age seconds); 0xffffffff means absent.
- Request 29 ROLLBACK: empty body. The updated stable bootstrap stages only
  the previously recorded installed runtime and requires existing restart
  ACK phase 4. With the old bootstrap, respond with clear upgrade-required
  information. No lower calculator binary is sent.


## v0.4.2 standalone updater

FEATURES (154) adds bit 4 (0x10). The main app uses six-byte UPDATE_CHECK
with flags 5 (receiver-paced, probe-only) when this bit is advertised;
flags 7 is also accepted as a probe. A probe returns UPDATE_NONE with
UPDATER when an installed newer calculator payload exists, WAIT during
probation or an empty payload when current. The Pi sends no program bytes
for a probe. The main app launches P84UPD with a local one-shot handoff,
then the helper uses the existing flags 1/3 transfer and restart
acknowledgement. On real reconnect the running chat app, never the helper,
reports its executing version. The signed runtime layout and slot marker
format remain unchanged.


## v0.4.4 consent-aware update probes

FEATURES adds bit 5 (0x20). A new calculator sends UPDATE_CHECK flags 13
(receiver paced + probe + consent capable) only when both dedicated updater
and consent capabilities are advertised. A newer local payload produces
UPDATE_NONE with ASCII OFFER followed by its 4-byte little-endian version.
WAIT and empty results are unchanged; no payload data accompanies a probe.
The calculator validates the offer, displays a modal with Dismiss selected,
and only an explicit Update action opens the existing helper. An archived
P84DEFR record remembers the highest dismissed or attempted version across
slots. The manual menu action ignores this record.

A v0.4.4 Pi returns empty (or WAIT during probation) for old flags 5/7,
rather than UPDATER, because v0.4.2/0.4.3 apps would auto-launch. A matching
running report from a pre-v0.4.2 modern chat app also suppresses an automatic
flags-1 request. Explicit flags 3 and dedicated-helper flags 1 without a
matching legacy chat report retain the existing wire transfer. Old backends
are safe to contact manually; new clients do not send flags 13 to them.

## v0.4.5 appearance sync

FEATURES bit 6 (0x40) advertises optional appearance sync. Requests 30 LOOK_GET (empty), 31 LOOK_SET (152-byte record). LOOK_GET replies 161 LOOK_STATE then DONE. LOOK_SET validates and atomically saves the library, then DONE. Errors leave the previous valid Pi snapshot unchanged. Neither request includes API keys or chat contents. The calculator explicitly confirms replacement in each direction.

The P84L record is magic (4), active theme (1), font, spacing, shape, full width, scrollbar, animation (6), four profiles (each 13-byte NUL-terminated ASCII name and 21 RGB bytes: background, user, AI, text, accent, bar, selection), reserved zero bytes (4), XOR of bytes 0–150 with 0xA5 (1). Frame CRC protects the wire; the record checksum detects simple storage corruption, not malicious tampering. Invalid selections, unreadable text, and invalid options are rejected.

## v0.4.6 automatic Pi restart reservation

The signed-runtime scheduler reuses the existing root-owned update bridge. It never changes the active runtime symlink itself. Bridge requests from automatic checks, manual checks and rollback have one exclusive lease. A pending staged ticket expires after 60 seconds on the runtime side (the stable bridge allows 90); renew on idle or at the normal 15-minute interval.

- 162 RESTART_QUERY: unsolicited request ID 0, payload 5 bytes: mode (0 = idle inquiry for ticket renewal; 1 = reserve for immediate activation), 4-byte random nonce. Issued only to a reported 0.4.6+ chat slot, with no active worker, attached photo, live preview, queued output or unsafe network/dashboard/power state.
- 32 RESTART_IDLE: request ID 0, identical five bytes, sent only on an idle chat screen (no prompt, selection, attached photo, draft, active request or key activity for 10 seconds). Mode 1 temporarily reserves chat UI for restart, mode 0 does not. Unknown queries are ignored by older clients. The Pi accepts only its exact fresh nonce for the same live session within four seconds, checks idle again, then submits the signed apply ticket. Calculator reservation times out after 15 seconds or disconnect; Pi admission is blocked during the restart, with bounded recovery if the bootstrap does not stop the runtime.
- Without a compatible attached calculator, automatic activation is deferred until the serial port has been absent for at least 15 seconds and no previous worker or recent calculator transfer remains. Manual update ACKs keep their existing semantics.

The calculator's periodic metadata probe is still local only; after the Pi activates a signed release, its offer/dismiss workflow applies unchanged.


## v0.4.8 optional update activity indication

Pi sends kind 163 (UPDATE_ACTIVITY), request ID 0, one byte: 0 = no known
update activity, 1 = checking/staging/manual update, 2 = restarting or
startup probation. Sent only to chat slots reporting v0.4.8 or newer.
The calculator displays a warning while active and retains it across a
disconnect until a compatible response clears it. This is advisory, not
a hardware power-off permission, and does not alter the authenticated
release format or calculator transfer protocol.

## v0.5.0 platform extensions

Feature bit 7 is advertised after a v0.5.0-or-newer running slot report. Older peers retain the v0.4.8 capability byte. GRAPH (33): three signed little-endian i32 viewport values in thousandths (center X, center Y, half-span), 1–100 ASCII equation characters. GRAPH_STATE (164): curve count, horizontal axis y (0–159 or 255), vertical axis sample x (0–150 or 255), 151 y pixels per curve (255 indicates a gap). TERMINAL (34): action 0 start, 1 ASCII line up to 240 bytes, 2 poll, 3 close, 4 interrupt. TERMINAL_TEXT (165): alive byte plus up to 900 sanitized text bytes. Explicit local opt-in and SSH authentication required; no command bridge. SYSTEM_GET with payload 01 adds SYSTEM_EXTRA (166): disk %, Wi-Fi quality % (255 unknown), ASCII local IPv4. Empty payload retains old 15-byte telemetry only. LIVE_FRAME and CAPTURE payload 01 select independent preview, empty payload retains vision-model checks. TOOL_LIST kind 9 searches Brave with bounded query; TOOL_ACTION 9 selects result detail. No remote page retrieval or automatic AI submission.

## v0.5.1 terminal and launcher changes

Graph request 33 and graph response 164 remain reserved; the app and handler are removed. Web-search tool-list/action kind 9 is no longer supported. Saved conversation search remains unchanged.
Terminal request 34 retains actions 0 (open), 1 (legacy line), 2 (poll), 3 (close), and 4 (interrupt); action 5 is a checked line with one expected-flags byte followed by the ASCII line (maximum 240 bytes, newline added by the backend). The service drains bounded nonblocking PTY output and compares current flags to the expectation before writing checked input. A mode mismatch refuses the line. For a calculator reporting v0.5.1 or later the response is 167 (TERMINAL_STATE), one alive byte, one flags byte, then bounded text. Flags: bit 0 READY, bit 1 SECRET, bit 2 authenticated interactive mode (AUTH). Legacy clients receive 165 (TERMINAL_TEXT), alive byte then text. New clients fall back to conservative manual masking when receiving a legacy reply. Password detection is best effort for arbitrary remote applications. No changes to OTA wire format, signing or release trust.

### 0.7.2 Music Remote extension

The native official Music Remote uses the existing TOOL_ACTION/TOOL_LIST
exchange and APP_VIEW mode 4 native screen. On calculators reporting 0x702
or later only, APP_VIEW payload [6, poll_enabled, artwork_state] follows the
text/rows on the now-playing page. artwork_state 0 clears, 1 starts a new
64x64 image, 2 retains the previously completed image on a metadata poll.
APP_VIEW mode 7 contains [7, offset:u16 little endian, bytes...] in order,
at most 768 image bytes per frame; pixels use the existing 216-color cube
(indices 16..231). The receiver displays only a complete 4096-byte image;
invalid offsets, out-of-range indices and overflowing chunks are rejected.
The calculator stores accepted pixels in a 3072-byte packed 64-color buffer
and expands a scanline at draw time to stay within its static RAM budget.
TOOL_ACTION 19 (no extra payload) refreshes only a running native Music
Remote page; it cannot execute a media command or request artwork. The older
native app protocol receives only text and rows, never the new frame modes.
