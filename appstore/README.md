# Pi84 community store and Developer Studio

The browser studio creates declarative SDK v1 tile games, not executable
Python or native calculator programs. The preview uses the same board rules.
Drafts are saved locally in the browser; exported files are not automatically
published. The AI receives the SDK rules and supplied draft, not Pi credentials.

Local preview: `cd appstore/public && python3 -m http.server 8080`, open
http://localhost:8080. Static preview labels its bundled demo catalog as offline.
Backend tests: `node --test appstore/tests/*.test.mjs` (Node 22+).

## Owner setup (Windows, macOS or Linux)

On your own computer with Node.js 22 or newer, download/extract the Pi84
source and open a terminal in its root. Run:

```sh
node appstore/tools/owner.mjs init
```

This creates `~/.pi84-community-owner` (outside the repository) with a separate
Ed25519 key pair and a random admin token. The command prints **only** the
raw public key in Base64. Send only that public key to the firmware maintainer
to pin it in the signed firmware. Do not send the private key or admin token
in chat, GitHub, or to the AI. Back up the owner folder offline; protect it
with OS access controls, especially on Windows. Re-running init will refuse
to overwrite any existing key. The public key can be printed again with
`node appstore/tools/owner.mjs public`.

In Cloudflare's Worker settings for **pi84-community-store**, set
`APP_PUBLIC_KEY_BASE64` to that public key (plain text variable), and
`ADMIN_TOKEN` as an encrypted secret using the value from
`~/.pi84-community-owner/admin-token.txt`. Do not paste the token anywhere
else except the owner's login dialog. For Windows PowerShell, this copies the
token to the clipboard without displaying it:

```powershell
(Get-Content -Raw "$HOME/.pi84-community-owner/admin-token.txt").Trim() | Set-Clipboard
```

Then open the store's Owner dialog, paste the token, load the queue, inspect
and test the submitted package, and export its exact review file. After manual
approval, sign that file locally (the signature can be pasted in the Owner
dialog):

```sh
node appstore/tools/owner.mjs sign "PATH-TO-DOWNLOADED-review.json" --approve
```

Click Publish only after reviewing the package and copying the detached
signature. Clear the clipboard after using the admin token. The private key
never needs to leave your computer. If the key is lost or compromised, stop
publishing and issue a signed firmware update with a new pinned public key.

## Cloudflare deployment and advanced setup

- Use the separate D1 database pi84-community-catalog. Apply both SQL files
  in migrations in order, once (they are idempotent). Do not use the old
  order database. The committed wrangler.toml references this deployment;
  wrangler.toml.example is for other owners.
- Run `npx wrangler deploy` from appstore. Set DEVICE_SALT and ADMIN_TOKEN
  as encrypted Worker secrets with `npx wrangler secret put SECRET_NAME`.
  Generate independent cryptographically random 32-byte values locally.
  Never commit, transmit in chat, or reuse firmware/API credentials.
- Workers AI uses up to 20 attempts per IP and 100 attempts globally per UTC day, with remaining counts and local reset time shown in Studio. Calls dispatched to AI count even if generation fails; locally denied requests do not. Provider quota and short-term rate limits are reported separately.
  The free plan allowance is shared across account models and workloads;
  keep the account on free and disable AI_ENABLED if the quota is exhausted.
- Admin review: inspect the exact submitted package and test in browser
  preview. Generate a dedicated Ed25519 key offline (not the firmware key):
  `openssl genpkey -algorithm ED25519 -out community-private.pem` then
  `openssl pkey -in community-private.pem -pubout -out community-public.pem`.
  Store the private key offline with restricted permissions. The raw 32-byte
  public key encoded as Base64 goes in APP_PUBLIC_KEY_BASE64 (Worker var).
  One way to obtain it is
  `openssl pkey -pubin -in community-public.pem -outform DER | tail -c 32 | base64`.
  The admin UI exports the exact review bytes. Sign those bytes:
  `openssl pkeyutl -sign -inkey community-private.pem -rawin -in app.json | base64 -w0`.
  Paste the detached signature into the admin review entry; do not reformat
  the JSON after signing. Revoke/reject suspect submissions; do not
  automatically publish AI-generated content.
- Pi84 0.6.1 defaults to the official live catalog. Its authentic firmware can pin the official community public key so users do not need to install it manually. Until that key is pinned, the candidate permits only the trusted built-in demos by default. To override the catalog, configure root-owned mode-0600
  /var/lib/pi84/community-catalog.json as
  `{"url":"https://YOUR-CATALOG-ORIGIN"}`. Install the separate public PEM at
  /var/lib/pi84/community-public.pem owned by root, mode 0644. Set `{"url":null}` to opt out of online catalog requests and download stats. No third-party
  install is allowed without a pinned public key. Built-in demos have a
  firmware-authenticated offline fallback.
- Download counts deduplicate a random device token per app per day; reviews
  are one per token, not verified accounts. Abuse limits are not a guarantee
  of unique people. A revoked remote listing disappears on refresh; installed
  packages are not deleted remotely. Review and revoke responsibly.

No downgrade of the firmware updater's trust, signed manifest or program
size checks is needed. Test the new calculator build on physical hardware
before broad distribution.
