"""Normalize only a dedicated Ed25519 PKCS#8 private key secret.

Never print, log or transmit this input. The caller provides a mode-0600
temporary file, and the publisher separately checks its pinned public key.
"""
import base64
import os
from pathlib import Path
import sys

BEGIN = "-----BEGIN PRIVATE KEY-----"
END = "-----END PRIVATE KEY-----"
PREFIX = "PI84-PKCS8-BASE64:"
PKCS8 = bytes.fromhex("302e020100300506032b657004220420")

def normalized_pem(secret):
    if not isinstance(secret,str) or not 1<=len(secret)<=4096:
        raise ValueError("Empty or oversized native signing key secret")
    value=secret.replace("\\r\\n","\n").replace("\\n","\n").strip()
    if value.startswith(BEGIN) and value.endswith(END):
        body=value[len(BEGIN):-len(END)]
    elif value.startswith(PREFIX):
        body=value[len(PREFIX):]
    else:
        raise ValueError("Native signing secret must be Ed25519 private PEM or PI84-PKCS8-BASE64 encoding")
    try:der=base64.b64decode("".join(body.split()),validate=True)
    except (ValueError,UnicodeError):
        raise ValueError("Invalid native private key encoding") from None
    if len(der)!=48 or not der.startswith(PKCS8):
        raise ValueError("Expected unencrypted Ed25519 PKCS#8 private key")
    encoded=base64.b64encode(der).decode("ascii")
    return (BEGIN+"\n"+encoded+"\n"+END+"\n").encode("ascii")

def main():
    try:
        # Read only the specifically scoped secret; no generic environment dump.
        key=normalized_pem(os.environ.pop("NATIVE_APP_KEY",""))
        path=Path(sys.argv[1])
        if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077:
            raise ValueError("Native key destination is not a private temporary file")
        path.write_bytes(key)
    except (ValueError,OSError,IndexError) as exc:
        # No offending value, private bytes or exception details from parsers.
        print("Native signing secret could not be normalized; use the documented key encoding.",file=sys.stderr)
        return 1
    print("Native signing secret format validated.")
    return 0
if __name__=="__main__":raise SystemExit(main())
