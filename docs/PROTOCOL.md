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
