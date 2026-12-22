> **v0.4.7 candidate:** See [OTA security review](OTA-SECURITY.md) for the optional environment variable PI84_SIGNING_PUBLIC_SHA256, manual asset cross-check, and requirement to synchronize rebuilt binaries before tagging/publishing. Never add or expose a private key to chat.

# GitHub Actions for Pi84

The build workflow automatically compiles and tests pushes to main and
pi84/** branches. It also accepts a manual dispatch. It never publishes on
push. Download the **pi84-tested-unsigned** artifact from the Actions run
to inspect the built programs, runtime, hash manifest and release notes.

## One-time release protection

1. In repository Settings > Environments create `Pi84-Release`.
2. Add the repository owner as a required reviewer, restrict deployment
   branches to the exact branch `main`, and save the protection rules.
   For a solo project, leave Prevent self-review unchecked. Do not
   bypass the approval gate.
3. First run and inspect an **unsigned** build. Review the workflow and
   dependencies before enabling signing. The existing manual/offline
   signing method in OTA.md remains the safer choice.
4. If you deliberately choose cloud signing, add the existing Ed25519
   private PEM under **Environment secrets** in `Pi84-Release`, with
   the exact name `PI84_SIGNING_KEY`. Do not add it as a repository
   variable, commit it, upload it as an artifact, paste it into chat,
   or put it in a local project folder. Keep a secure original backup.
   A workflow with access to the secret could exfiltrate the key, and
   the key authorizes code execution on attached Pi84 devices. Audit
   changes to main and the workflow before every release approval.

## Run the release

1. Update the version in pi/pi84/__init__.py and the matching
   calculator/release_notes.json. Replace docs/RELEASE-SUMMARY.md with
   that release's short paragraph.
2. Merge the tested version into main. Actions > Pi84 build and signed
   release > Run workflow. Choose main; to dry-run leave publish false.
   To publish, check publish and enter the exact expected version
   (e.g. 0.4.0). The signing job is separate and runs only after successful
   compilation/tests. Review the deployment request before approving.
3. The job compares against Latest and rejects an existing tag or
   non-newer version; checks the artifact hash and version; signs the
   tested manifest; creates a draft release; verifies that all eight
   assets (including P84UPD.8xp) are present; publishes it as Latest. The GitHub description is
   the short paragraph from docs/RELEASE-SUMMARY.md.
4. The Pi checks a signed Latest at startup or when the calculator
   requests an update. Confirm both versions with
   `cd /opt/pi84-current && sudo python3 -m pi84 --update-status`.

The automation uses the existing release format and pinned CEdev v15.0
archive SHA-256. GitHub-hosted CI does not test physical USB, the actual
camera or your real calculator. Do not add secrets until you've inspected
the build output. CI will never publish a release without explicit
workflow dispatch and environment approval as configured by the owner.
