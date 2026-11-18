"""SQLAlchemy-backed server-side sessions (identity.sessions)."""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from atlas.infrastructure.identity.token_hash import generate_session_token, hash_session_token
from atlas.infrastructure.persistence.models import AuthSession, User
from atlas.modules.identity.domain import AuthenticatedPrincipal
from atlas.shared.time import utc_now


class SqlAlchemySessionTokenStore:
    """Create / resolve / revoke sessions. Persists token_hash only."""

    def __init__(
        self,
        db: Session,
        *,
        session_secret: str,
        ttl_seconds: int,
    ) -> None:
        self._db = db
        self._session_secret = session_secret
        self._ttl_seconds = ttl_seconds

    def create(self, user_id: UUID) -> str:
        raw_token = generate_session_token()
        token_digest = hash_session_token(raw_token, self._session_secret)
        now = utc_now()
        row = AuthSession(
            user_id=user_id,
            token_hash=token_digest,
            expires_at=now + timedelta(seconds=self._ttl_seconds),
            created_at=now,
            revoked_at=None,
        )
        self._db.add(row)
        self._db.flush()
        return raw_token

    def resolve(self, raw_token: str) -> AuthenticatedPrincipal | None:
        if not raw_token:
            return None
        token_digest = hash_session_token(raw_token, self._session_secret)
        stmt = (
            select(AuthSession, User)
            .join(User, User.id == AuthSession.user_id)
            .where(AuthSession.token_hash == token_digest)
        )
        result = self._db.execute(stmt).first()
        if result is None:
            return None
        session_row, user = result
        now = utc_now()
        if session_row.revoked_at is not None:
            return None
        if session_row.expires_at <= now:
            return None
        return AuthenticatedPrincipal(user_id=user.id, email=str(user.email))

    def revoke(self, raw_token: str) -> bool:
        if not raw_token:
            return False
        token_digest = hash_session_token(raw_token, self._session_secret)
        stmt = select(AuthSession).where(AuthSession.token_hash == token_digest)
        session_row = self._db.execute(stmt).scalar_one_or_none()
        if session_row is None:
            return False
        if session_row.revoked_at is not None:
            return False
        session_row.revoked_at = utc_now()
        self._db.flush()
        return True
