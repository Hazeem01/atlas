"""Email/password AuthProvider — D9 deferred fallback (Tech Spec §13.1).

Isolated behind the AuthProvider port so magic-link / hosted IdP can replace
this implementation without rewriting ownership FKs or API auth dependencies.
"""

from __future__ import annotations

import logging
import re

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from atlas.infrastructure.persistence.models import User
from atlas.modules.identity.domain import (
    AuthenticatedPrincipal,
    EmailTakenError,
    InvalidCredentialsError,
    ValidationFailedError,
    validate_password,
)
from atlas.modules.identity.ports import PasswordHasher
from atlas.shared.time import utc_now

logger = logging.getLogger("atlas.identity")

# Precomputed Argon2 hash used only to keep verify timing closer when no user exists.
# Not a real credential; password material is never logged.
_TIMING_PAD_PASSWORD = "atlas-timing-pad-not-a-real-password"
_timing_pad_hash: str | None = None


def _timing_pad(hasher: PasswordHasher) -> str:
    global _timing_pad_hash
    if _timing_pad_hash is None:
        _timing_pad_hash = hasher.hash_password(_TIMING_PAD_PASSWORD)
    return _timing_pad_hash


class EmailPasswordAuthProvider:
    """First-party email + password registration and login."""

    def __init__(
        self,
        db: Session,
        password_hasher: PasswordHasher,
        *,
        password_min_length: int,
        password_max_length: int,
    ) -> None:
        self._db = db
        self._hasher = password_hasher
        self._password_min_length = password_min_length
        self._password_max_length = password_max_length

    def register(self, email: str, password: str) -> AuthenticatedPrincipal:
        normalized_email = self._normalize_email(email)
        validate_password(
            password,
            min_length=self._password_min_length,
            max_length=self._password_max_length,
        )

        existing = self._db.execute(
            select(User.id).where(User.email == normalized_email)
        ).scalar_one_or_none()
        if existing is not None:
            logger.info("registration rejected: email already registered")
            raise EmailTakenError

        password_hash = self._hasher.hash_password(password)
        user = User(
            email=normalized_email,
            password_hash=password_hash,
            auth_subject=None,
            last_login_at=utc_now(),
        )
        try:
            with self._db.begin_nested():
                self._db.add(user)
                self._db.flush()
        except IntegrityError as exc:
            logger.info("registration rejected: email already registered")
            raise EmailTakenError from exc

        logger.info("user registered user_id=%s", user.id)
        return AuthenticatedPrincipal(user_id=user.id, email=str(user.email))

    def authenticate(self, email: str, password: str) -> AuthenticatedPrincipal:
        try:
            normalized_email = self._normalize_email(email)
        except ValidationFailedError as exc:
            self._hasher.verify_password(_timing_pad(self._hasher), password)
            raise InvalidCredentialsError from exc

        stmt = select(User).where(User.email == normalized_email)
        user = self._db.execute(stmt).scalar_one_or_none()
        if user is None or not user.password_hash:
            self._hasher.verify_password(_timing_pad(self._hasher), password)
            logger.info("login failed: unknown account or missing credential")
            raise InvalidCredentialsError

        if not self._hasher.verify_password(user.password_hash, password):
            logger.info("login failed: credential mismatch user_id=%s", user.id)
            raise InvalidCredentialsError

        user.last_login_at = utc_now()
        self._db.flush()
        logger.info("login succeeded user_id=%s", user.id)
        return AuthenticatedPrincipal(user_id=user.id, email=str(user.email))

    def _normalize_email(self, email: str) -> str:
        if not isinstance(email, str) or not email.strip():
            raise ValidationFailedError("A valid email is required.")
        # Reject obviously unsafe control characters without echoing input.
        if re.search(r"[\x00-\x1f\x7f]", email):
            raise ValidationFailedError("A valid email is required.")
        try:
            result = validate_email(email, check_deliverability=False)
        except EmailNotValidError as exc:
            raise ValidationFailedError("A valid email is required.") from exc
        return result.normalized
