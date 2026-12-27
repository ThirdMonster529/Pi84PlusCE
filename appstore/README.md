# Pi84 community store and Developer Studio

The browser studio creates SDK 1 tile games and SDK 2 declarative interactive apps, not executable Python or native calculator programs. SDK 2 browser preview simulates local page/data logic; it does not simulate live phone or network services.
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

- Use the separate D1 database pi84-community-catalog. Apply all three SQL files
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
- Pi84 0.6.2 and 0.7.0 default to the official live catalog. Its authenticated firmware pins the official community public key so users do not need to install it manually. To override the catalog, configure root-owned mode-0600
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


## SDK 2 developer and review workflow

Choose SDK 2 in Developer Studio. The schema is in public/sdk2.mjs and pi/pi84/sdk2.py. Pages (up to 64) have a title, body and up to five labeled actions. Actions: page, asset, save/load (private-data), weather, wikipedia. Requests to weather and Wikipedia go to fixed HTTPS providers and require explicit app permissions. There is no generic internet/LAN/Bluetooth/camera API, raw command or arbitrary executable runtime in this revision. App-provided labels use ASCII; assets are plain text. The browser simulates local actions only.

- A signed SDK 2 package has a default 5,000,000-byte allocation (MB, not MiB); the owner may approve a larger allocation up to 10,000,000 bytes in this version. Explain the request before submitting. The owner signs the exact canonical JSON with `--approve-large` instead of `--approve`, and checks the large allocation confirmation in the Owner dialog. The approval is part of the signed package. The Pi verifies the signature, version, exact size and SHA-256 and rechecks disk availability before atomic installation.
- D1 stores large packages in 500,000-character chunks, rather than a single row. SDK 2 catalog responses contain only metadata, size, hash and detached signature. Package bytes are verified before installing. The review queue has a separate 50 MB pending-storage guard. SDK 1 endpoints remain usable for older calculators.
- Updates require increasing version and same publisher; the App Store owner's review must establish developer authorship because publisher names are self-declared. Individual updates display permissions; update-all skips new permissions. App data is separate (256 KB per SDK 2 app), scoped to publisher and local installation identity. Keep/cull data independently on uninstall. The free-space guard reserves 500 MB across Pi84 app writes, not across unrelated Linux processes.
- For local testing create a local developer key in Studio, download it, and use Sign local test package with that key. Keep private keys offline; the local developer key never leaves the browser except for a local key file download. Copy the signed envelope to your own Pi using SCP. The SSH user needs to create the inbox first:

```sh
ssh pi@pi.local
mkdir -p ~/pi84-dev/inbox
exit
scp my-notes-v1.pi84dev.json pi@pi.local:~/pi84-dev/inbox/
ssh pi@pi.local
cd /opt/pi84-current
sudo python3 -m pi84 --dev-install /home/pi/pi84-dev/inbox/my-notes-v1.pi84dev.json
```

Read the permissions and key fingerprint, then type INSTALL. Reuse the same local key and increment version for updates; developer packages are isolated from the community catalog and official apps. Local app keys cannot authenticate OTA firmware or App Store publications. Delete a developer app from My Apps or remove its data with DEL twice in the confirmation.

Existing first-party firmware apps remain built-in. Pi84 0.7.2 adds an independent, signed official-native Python package channel; Music Remote is the first app. Only the dedicated official-native public key pinned in the signed firmware can authorize these packages; firmware, community and developer keys cannot. An owner-configured GitHub Actions environment automatically publishes reviewed app changes on main without a firmware build or per-app approval. See [native app publication and security](../docs/V072.md).

### Deploy candidate on existing Cloudflare Worker

From the tested source, authenticated as the existing Cloudflare account:
```sh
cd appstore
npx wrangler d1 migrations apply pi84-community-catalog --remote
npx wrangler deploy
```
Do not rotate existing keys or overwrite secrets. Test catalog, SDK 1 downloads, SDK 2 review/sign/publish and quota on a staging deployment or test ID before public release.
