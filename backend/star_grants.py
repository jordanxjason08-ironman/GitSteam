"""Session-bound storage for opt-in Star credentials. No login tokens are stored."""
import hashlib
import hmac
import json
import secrets
from dataclasses import asdict, dataclass, replace

try:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
except ImportError:
    AESGCM = None  # Optional for self-hosted instances without Star sync.


WINDOW = 15 * 86400


@dataclass(frozen=True, repr=False)
class Grant:
    access: str
    refresh: str
    renew_at: int
    expires: int
    pending: bool = False

    def limit(self, deadline):
        return replace(self, expires=min(self.expires, deadline))


def _cipher(key, cookie):
    # The database contains only the session digest. Even a key + DB backup
    # lacks the random HttpOnly cookie required to use these credentials.
    material = hmac.new(key, b"gitsteam/star/v1\x00" + cookie.encode(), hashlib.sha256).digest()
    return AESGCM(material)


def _binding(client, member, github_id, expires):
    return json.dumps([client, member, github_id, expires]).encode()


def seal(grant, key, cookie, client, member, github_id):
    nonce = secrets.token_bytes(12)
    binding = _binding(client, member, github_id, grant.expires)
    data = json.dumps(asdict(grant)).encode()
    return nonce + _cipher(key, cookie).encrypt(nonce, data, binding)


def unseal(row, key, cookie, client):
    if AESGCM is None or not isinstance(row["sealed"], bytes):
        return None
    blob = row["sealed"]
    binding = _binding(client, row["member"], row["github_id"], row["expires"])
    try:
        data = _cipher(key, cookie).decrypt(blob[:12], blob[12:], binding)
        return Grant(**json.loads(data))
    except (InvalidTag, TypeError, ValueError):
        return None
