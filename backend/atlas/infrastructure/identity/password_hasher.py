"""Argon2id password hashing (System Architecture §10.1; Tech Spec §13.1)."""

from __future__ import annotations

from argon2 import PasswordHasher as Argon2Hasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError


class Argon2PasswordHasher:
    """Memory-hard slow hash. Passwords are never recoverable as plaintext (NFR-4)."""

    def __init__(self) -> None:
        self._hasher = Argon2Hasher()

    def hash_password(self, password: str) -> str:
        return self._hasher.hash(password)

    def verify_password(self, password_hash: str, password: str) -> bool:
        try:
            return self._hasher.verify(password_hash, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False
