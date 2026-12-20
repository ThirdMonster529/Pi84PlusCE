"""Configure OTA source and pinned public key. Private key never touches the Pi."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile
import ota

def main():
    parser=argparse.ArgumentParser(description="Configure Pi84 signed OTA updates")
    parser.add_argument("repo",help="Public GitHub owner/repo")
    parser.add_argument("public_key",type=Path)
    args=parser.parse_args()
    if os.geteuid()!=0:parser.error("Run as root using sudo.")
    repo=args.repo.removeprefix("https://github.com/").rstrip("/")
    if not ota.REPO_RE.fullmatch(repo) or any(x in (".","..") for x in repo.split("/")):
        parser.error("Provide a public GitHub repository as owner/repo.")
    data=args.public_key.read_bytes()
    if len(data)>4096 or b"PRIVATE KEY" in data:parser.error("Provide an Ed25519 PUBLIC key only.")
    result=subprocess.run(["openssl","pkey","-pubin","-in",str(args.public_key),"-noout","-text"],
                          capture_output=True,timeout=5)
    if result.returncode or b"ED25519" not in result.stdout.upper():parser.error("Invalid Ed25519 public key.")
    fd,file=tempfile.mkstemp(prefix=".public-",dir=ota.STATE)
    with os.fdopen(fd,"wb") as f:
        f.write(data);f.flush();os.fsync(f.fileno())
    os.replace(file,ota.PUBLIC)
    ota.atomic_json(ota.CONFIG,{"repo":repo})
    print("OTA enabled. On next Pi84 service startup it checks signed releases in",repo)
    print("Keep the private signing key on your development PC, never in GitHub or on the Pi.")

if __name__=="__main__":main()
