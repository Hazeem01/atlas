"""Unit tests for password policy and Argon2 hashing."""

from __future__ import annotations

import pytest
from atlas.infrastructure.identity import Argon2PasswordHasher
from atlas.infrastructure.identity.token_hash import generate_session_token, hash_session_token
from atlas.modules.identity.domain import ValidationFailedError, validate_password


def test_validate_password_accepts_valid() -> None:
    assert validate_password("securepass1") == "securepass1"


def test_validate_password_rejects_short() -> None:
    with pytest.raises(ValidationFailedError):
        validate_password("short")


def test_validate_password_rejects_blank() -> None:
    with pytest.raises(ValidationFailedError):
        validate_password("        ")


def test_validate_password_rejects_too_long() -> None:
    with pytest.raises(ValidationFailedError):
        validate_password("x" * 200)


def test_argon2_hash_not_plaintext() -> None:
    hasher = Argon2PasswordHasher()
    password = "correct-horse-battery"
    digest = hasher.hash_password(password)
    assert password not in digest
    assert digest.startswith("$argon2")
    assert hasher.verify_password(digest, password) is True
    assert hasher.verify_password(digest, "wrong-password") is False


def test_session_token_hash_is_deterministic_hmac() -> None:
    token = generate_session_token()
    a = hash_session_token(token, "secret-a")
    b = hash_session_token(token, "secret-a")
    c = hash_session_token(token, "secret-b")
    assert a == b
    assert a != c
    assert a != token
