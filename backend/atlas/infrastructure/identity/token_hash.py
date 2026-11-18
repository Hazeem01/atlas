"""Session token hashing helpers.

Raw session tokens are secrets. Only HMAC/SHA digests are persisted
(identity.sessions.token_hash). Never log raw tokens or hashes.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets


def generate_session_token() -> str:
    """Return a high-entropy opaque session credential."""
    return secrets.token_urlsafe(32)


def hash_session_token(raw_token: str, secret: str) -> str:
    """HMAC-SHA256 digest of the raw token using SESSION_SECRET."""
    return hmac.new(
        secret.encode("utf-8"),
        raw_token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
