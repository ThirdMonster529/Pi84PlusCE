# Pi84 v0.6.1 — Community Store and Developer Studio

- Real package downloads from the configured HTTPS catalog with byte counts,
  transfer rate, verification and install stages, plus a minimum one-second
  install display. Offline built-in installs are explicitly marked local.
- Browser catalog with search, sorting, reviews, package downloads, and a
  developer studio with SDK reference, editor, preview and submission queue.
- Optional Cloudflare Workers AI helps create SDK v1 tile games using a
  server-defined SDK prompt, strict validation and capped requests.
- Community packages require a separately pinned Ed25519 key; firmware OTA
  signing, rollback protection and owner-approved releases are unchanged.
- SDK v1 apps are declarative games, not arbitrary Python or shell programs.
  Live catalog setup and community public-key provisioning are documented in
  appstore/README.md. No unsigned third-party packages can be installed.
