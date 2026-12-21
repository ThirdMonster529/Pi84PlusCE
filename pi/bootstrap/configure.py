"""Configure the local OTA trust root. Private keys never touch the Pi."""
import argparse
import os
from pathlib import Path
import tempfile
import ota


def configure(repo, public, *, replace=False, state=ota.STATE):
    repo=ota.validate_repo(repo)
    public=ota.canonical_public(public)
    state=ota.secure_dir(state)
    config=state/"ota.json"; key=state/"ota-public.pem"
    # Re-running ordinary setup must not silently switch the pinned trust root.
    # Re-enabling a deliberately disabled config with the same existing key is OK.
    if key.exists() or key.is_symlink():
        saved=ota.canonical_public(ota.secure_bytes(key,4096))
        if public!=saved and not replace:
            raise ValueError("Pinned key differs; an intentional local --replace-trust is required.")
    if config.exists() or config.is_symlink():
        import json
        existing=json.loads(ota.secure_bytes(config,4096))
        if not isinstance(existing,dict) or set(existing)!={"repo"}:
            raise ValueError("Invalid existing OTA configuration; inspect it locally.")
        if ota.validate_repo(existing["repo"])!=repo and not replace:
            raise ValueError("Pinned repository differs; an intentional local --replace-trust is required.")
    fd,file=tempfile.mkstemp(prefix=".public-",dir=state)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(public);f.flush();os.fsync(f.fileno())
        os.replace(file,key)
        ota.atomic_json(config,{"repo":repo})
        d=os.open(state,os.O_DIRECTORY)
        try:os.fsync(d)
        finally:os.close(d)
    finally:
        if os.path.exists(file):os.unlink(file)


def main():
    parser=argparse.ArgumentParser(description="Configure Pi84 signed OTA updates")
    parser.add_argument("repo",help="Public GitHub owner/repo")
    parser.add_argument("public_key",type=Path)
    parser.add_argument("--replace-trust",action="store_true",help="Intentionally replace an existing pinned repo/key (local administrator only)")
    args=parser.parse_args()
    if os.geteuid()!=0:parser.error("Run as root using sudo.")
    repo=args.repo.removeprefix("https://github.com/").rstrip("/")
    try:
        # The explicitly supplied input is a public key; bound reads before parsing.
        with args.public_key.open("rb") as f:data=f.read(4097)
        configure(repo,data,replace=args.replace_trust)
    except (ValueError,OSError) as exc:parser.error(str(exc))
    print("OTA enabled. On next Pi84 service startup it checks signed releases in",repo)
    print("Keep the private signing key secret; only the public key belongs on the Pi.")


if __name__=="__main__":main()
