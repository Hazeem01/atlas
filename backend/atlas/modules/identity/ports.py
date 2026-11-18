"""identity repository and service interfaces.

Implementations live under atlas.infrastructure.identity.
Cross-module imports must use published ports only.

D9 remains open: AuthProvider is the replaceable authentication boundary.
The rest of Atlas depends on AuthenticatedPrincipal / user_id only.
"""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from atlas.modules.identity.domain import AuthenticatedPrincipal


class PasswordHasher(Protocol):
    """Slow password hashing (Argon2id for the deferred password fallback)."""

    def hash_password(self, password: str) -> str:
        """Return a one-way hash. Never log password or hash."""
        ...

    def verify_password(self, password_hash: str, password: str) -> bool:
        """Return True if password matches hash."""
        ...


class AuthProvider(Protocol):
    """Replaceable authentication mechanism (PRD D9).

    Current v0.1 deferred fallback: email + password.
    Future providers (magic link, hosted IdP) implement this port.
    """

    def register(self, email: str, password: str) -> AuthenticatedPrincipal:
        """Create an account. Raise EmailTakenError / ValidationFailedError."""
        ...

    def authenticate(self, email: str, password: str) -> AuthenticatedPrincipal:
        """Verify credentials. Raise InvalidCredentialsError on any failure."""
        ...


class SessionTokenStore(Protocol):
    """Server-side session lifecycle. Stores token_hash only — never raw tokens."""

    def create(self, user_id: UUID) -> str:
        """Create a session; return the raw token (caller sets cookie)."""
        ...

    def resolve(self, raw_token: str) -> AuthenticatedPrincipal | None:
        """Return principal for a valid, non-expired, non-revoked session."""
        ...

    def revoke(self, raw_token: str) -> bool:
        """Revoke session if present. Return True when a row was revoked."""
        ...
