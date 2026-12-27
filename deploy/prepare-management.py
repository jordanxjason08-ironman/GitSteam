"""Provision the private channel only on the GitSteam host. Do not print the key."""
import hmac
import os
import secrets
import stat
from pathlib import Path


def ensure_private(path, create):
    if not path.exists():
        with path.open("xb") as output:
            output.write(create())
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or stat.S_IMODE(info.st_mode) != 0o600:
        raise RuntimeError("Expected a root-only regular file at " + str(path))
    return path.read_bytes()


def main():
    if os.geteuid() != 0:
        raise RuntimeError("Run only as the GitSteam host administrator")
    os.umask(0o077)
    directory = Path("/etc/gitsteam")
    directory.mkdir(mode=0o700, exist_ok=True)
    key = ensure_private(directory / "owner.key", lambda: secrets.token_hex(32).encode("ascii"))
    if len(key) != 64 or any(c not in b"0123456789abcdef" for c in key):
        raise RuntimeError("Invalid management key format")
    directive = b'proxy_set_header X-Atlas-Management-Session "' + key + b'";\n'
    snippet = Path("/etc/nginx/snippets/gitsteam-owner-session.conf")
    if not hmac.compare_digest(ensure_private(snippet, lambda: directive), directive):
        raise RuntimeError("Existing management header does not match. No existing file was replaced.")


if __name__ == "__main__":
    main()
