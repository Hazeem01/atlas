"""Application-level authentication orchestration.

Later modules depend on get_current_principal / AuthenticatedPrincipal only —
not on password hashing or a particular AuthProvider implementation (D9).
"""

from __future__ import annotations

from dataclasses import dataclass

from atlas.modules.identity.domain import AuthenticatedPrincipal, UnauthenticatedError
from atlas.modules.identity.ports import AuthProvider, SessionTokenStore


@dataclass(frozen=True, slots=True)
class AuthSessionResult:
    """Principal plus raw session token for Set-Cookie (token never in JSON body)."""

    principal: AuthenticatedPrincipal
    raw_token: str


class AuthService:
    """Register / login / logout / resolve using replaceable identity ports."""

    def __init__(
        self,
        auth_provider: AuthProvider,
        sessions: SessionTokenStore,
    ) -> None:
        self._auth_provider = auth_provider
        self._sessions = sessions

    def register(self, email: str, password: str) -> AuthSessionResult:
        principal = self._auth_provider.register(email, password)
        raw_token = self._sessions.create(principal.user_id)
        return AuthSessionResult(principal=principal, raw_token=raw_token)

    def login(self, email: str, password: str) -> AuthSessionResult:
        principal = self._auth_provider.authenticate(email, password)
        raw_token = self._sessions.create(principal.user_id)
        return AuthSessionResult(principal=principal, raw_token=raw_token)

    def logout(self, raw_token: str | None) -> None:
        if raw_token:
            self._sessions.revoke(raw_token)

    def resolve_principal(self, raw_token: str | None) -> AuthenticatedPrincipal | None:
        if not raw_token:
            return None
        return self._sessions.resolve(raw_token)

    def require_principal(self, raw_token: str | None) -> AuthenticatedPrincipal:
        principal = self.resolve_principal(raw_token)
        if principal is None:
            raise UnauthenticatedError
        return principal
