# Pi84 community store — development candidate

Preview locally: `cd appstore/public && python3 -m http.server 8080`; open
http://localhost:8080. The local preview uses demo-catalog.json and does not
claim live data; its two pixel icons and game definitions come from the Pi SDK.

Deployment (not performed):
* Create a separate Cloudflare D1 database and apply migrations/0001_catalog.sql.
* Copy wrangler.toml.example to wrangler.toml and fill the actual D1 ID.
* Configure an edge rate limiting binding WRITE_LIMITER appropriate to the free
  plan. Public review/download writes fail closed without it. Set DEVICE_SALT
  and ADMIN_TOKEN as Worker secrets. Apply free-plan limits / disable writes
  before incurring cost. Do not use customer/order DB or credentials.
* Generate a separate Ed25519 community signing key offline. Only the public
  key's raw 32-byte Base64 belongs in APP_PUBLIC_KEY_BASE64. Do not reuse the
  firmware signing key. The owner reviews exact manifest JSON then signs it.
  The dashboard accepts that exact signed JSON and detached Base64 signature.
* Deploy Worker with the public directory as static assets and verify the API.
* On Pi, root-owned /var/lib/pi84/community-catalog.json:
  {"url":"https://YOUR-CATALOG-ORIGIN"} and community-public.pem (separate public
  key in PEM). The Pi defaults to the built-in-only catalog if unconfigured.
* Download counts deduplicate each random device token per app/day, not unique
  people. Reviews are one per token, not authenticated user accounts. Neither
  is abuse-proof. Do not label ratings verified users.
* Catalog is not yet integrated with the existing public Pi84 website or a
  separate GitHub submissions repository. Real user accounts, submission
  queue/review moderation, signed revocations, and production quota testing are
  release blockers. Unpublished/revoked remote listings disappear on refresh;
  installed packages are not remotely deleted.
