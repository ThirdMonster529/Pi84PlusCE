# Pi84 community store and Developer Studio

The browser studio creates declarative SDK v1 tile games, not executable
Python or native calculator programs. The preview uses the same board rules.
Drafts are saved locally in the browser; exported files are not automatically
published. The AI receives the SDK rules and supplied draft, not Pi credentials.

Local preview: `cd appstore/public && python3 -m http.server 8080`, open
http://localhost:8080. Static preview labels its bundled demo catalog as offline.
Backend tests: `node --test appstore/tests/*.test.mjs` (Node 22+).

## Cloudflare deployment and owner setup

- Use the separate D1 database pi84-community-catalog. Apply both SQL files
  in migrations in order, once (they are idempotent). Do not use the old
  order database. The committed wrangler.toml references this deployment;
  wrangler.toml.example is for other owners.
- Run `npx wrangler deploy` from appstore. Set DEVICE_SALT and ADMIN_TOKEN
  as encrypted Worker secrets with `npx wrangler secret put SECRET_NAME`.
  Generate independent cryptographically random 32-byte values locally.
  Never commit, transmit in chat, or reuse firmware/API credentials.
- Workers AI uses a capped global daily allowance and per-IP daily cap.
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
- Pi84 0.6.1 defaults to the official live catalog. To override it, configure root-owned mode-0600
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
