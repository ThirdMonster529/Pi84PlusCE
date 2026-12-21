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
