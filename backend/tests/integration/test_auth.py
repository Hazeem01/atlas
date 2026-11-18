"""Stage 3 authentication API integration tests (PostgreSQL)."""

from __future__ import annotations

import logging
from collections.abc import Generator
from datetime import timedelta
from typing import Any
from uuid import uuid4

import pytest
from atlas.api.deps import get_db
from atlas.config import clear_settings_cache, get_settings
from atlas.infrastructure.db import reset_engine
from atlas.infrastructure.identity.rate_limit import reset_all_rate_limiters
from atlas.infrastructure.identity.token_hash import hash_session_token
from atlas.infrastructure.persistence.models import AuthSession, User
from atlas.main import create_app
from atlas.shared.time import utc_now
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

COOKIE = "atlas_session"


@pytest.fixture(autouse=True)
def _reset_auth_limiter() -> Generator[None]:
    reset_all_rate_limiters()
    yield
    reset_all_rate_limiters()


@pytest.fixture
def auth_client(db_session: Session) -> Generator[TestClient]:
    """API client bound to the rolled-back integration DB session."""
    clear_settings_cache()
    reset_engine()

    def override_get_db() -> Generator[Session]:
        yield db_session

    application = create_app()
    application.dependency_overrides[get_db] = override_get_db
    client = TestClient(application, headers={"Origin": get_settings().web_origin})
    try:
        yield client
    finally:
        application.dependency_overrides.clear()
        clear_settings_cache()
        reset_engine()


def _register(
    client: TestClient,
    email: str = "user@example.com",
    password: str = "correct-horse-1",
) -> Any:
    return client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password},
    )


def _login(
    client: TestClient,
    email: str = "user@example.com",
    password: str = "correct-horse-1",
) -> Any:
    return client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )


def _assert_safe_user_payload(body: dict[str, Any]) -> None:
    assert "user" in body
    assert set(body["user"].keys()) == {"id", "email"}
    blob = str(body).lower()
    assert "password" not in blob
    assert "password_hash" not in blob
    assert "token_hash" not in blob
    assert "argon2" not in blob


# --- Registration ---


def test_register_success(auth_client: TestClient, db_session: Session) -> None:
    email = f"user-{uuid4().hex[:10]}@example.com"
    response = _register(auth_client, email=email)
    assert response.status_code == 201
    body = response.json()
    _assert_safe_user_payload(body)
    assert body["user"]["email"].lower() == email.lower()
    assert COOKIE in response.cookies

    user = db_session.execute(select(User).where(User.email == email.lower())).scalar_one()
    assert user.password_hash is not None
    assert user.password_hash != "correct-horse-1"
    assert user.password_hash.startswith("$argon2")


def test_register_duplicate_email(auth_client: TestClient) -> None:
    email = f"dup-{uuid4().hex[:10]}@example.com"
    assert _register(auth_client, email=email).status_code == 201
    response = _register(auth_client, email=email.upper())
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "EMAIL_TAKEN"
    _assert_safe_user_payload_absent(response.json())


def test_register_invalid_email(auth_client: TestClient) -> None:
    response = _register(auth_client, email="not-an-email")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION"


def test_register_invalid_password(auth_client: TestClient) -> None:
    response = _register(auth_client, password="short")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION"


def test_register_password_hash_stored_not_plaintext(
    auth_client: TestClient,
    db_session: Session,
) -> None:
    password = "plaintext-must-not-persist"
    email = f"hash-{uuid4().hex[:10]}@example.com"
    assert _register(auth_client, email=email, password=password).status_code == 201
    user = db_session.execute(select(User).where(User.email == email)).scalar_one()
    assert user.password_hash is not None
    assert password not in user.password_hash
    assert user.password_hash.startswith("$argon2")


def test_register_password_hash_never_returned(auth_client: TestClient) -> None:
    response = _register(auth_client)
    assert response.status_code == 201
    _assert_safe_user_payload(response.json())


# --- Login ---


def test_login_correct_credentials(auth_client: TestClient) -> None:
    assert _register(auth_client).status_code == 201
    auth_client.cookies.clear()
    response = _login(auth_client)
    assert response.status_code == 200
    _assert_safe_user_payload(response.json())
    assert COOKIE in response.cookies


def test_login_incorrect_credentials(auth_client: TestClient) -> None:
    assert _register(auth_client).status_code == 201
    response = _login(auth_client, password="wrong-password-99")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_login_unknown_account_fails_safely(auth_client: TestClient) -> None:
    response = _login(auth_client, email="nobody@example.com")
    assert response.status_code == 401
    err = response.json()["error"]
    assert err["code"] == "INVALID_CREDENTIALS"
    assert "exist" not in err["message"].lower()
    assert "unknown" not in err["message"].lower()


def test_login_creates_session(auth_client: TestClient, db_session: Session) -> None:
    email = f"login-session-{uuid4().hex[:10]}@example.com"
    assert _register(auth_client, email=email).status_code == 201
    user = db_session.execute(select(User).where(User.email == email)).scalar_one()
    auth_client.cookies.clear()
    before = len(
        db_session.execute(select(AuthSession).where(AuthSession.user_id == user.id))
        .scalars()
        .all()
    )
    response = _login(auth_client, email=email)
    assert response.status_code == 200
    after = len(
        db_session.execute(select(AuthSession).where(AuthSession.user_id == user.id))
        .scalars()
        .all()
    )
    assert after == before + 1
    sessions = (
        db_session.execute(select(AuthSession).where(AuthSession.user_id == user.id))
        .scalars()
        .all()
    )
    assert all(s.token_hash and s.revoked_at is None for s in sessions)


def test_login_session_credential_not_in_json(auth_client: TestClient) -> None:
    assert _register(auth_client).status_code == 201
    auth_client.cookies.clear()
    response = _login(auth_client)
    body = response.json()
    cookie_val = response.cookies.get(COOKIE)
    assert cookie_val
    assert cookie_val not in str(body)
    assert "token" not in str(body).lower()


# --- Session ---


def test_valid_session_authenticates(auth_client: TestClient) -> None:
    assert _register(auth_client).status_code == 201
    response = auth_client.get("/api/v1/auth/me")
    assert response.status_code == 200
    assert response.json()["user"]["email"].lower() == "user@example.com"


def test_expired_session_rejected(auth_client: TestClient, db_session: Session) -> None:
    email = f"expired-{uuid4().hex[:10]}@example.com"
    assert _register(auth_client, email=email).status_code == 201
    user = db_session.execute(select(User).where(User.email == email)).scalar_one()
    session_row = db_session.execute(
        select(AuthSession).where(AuthSession.user_id == user.id)
    ).scalar_one()
    session_row.expires_at = utc_now() - timedelta(seconds=1)
    db_session.flush()
    response = auth_client.get("/api/v1/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


def test_revoked_session_rejected(auth_client: TestClient, db_session: Session) -> None:
    email = f"revoked-{uuid4().hex[:10]}@example.com"
    assert _register(auth_client, email=email).status_code == 201
    user = db_session.execute(select(User).where(User.email == email)).scalar_one()
    session_row = db_session.execute(
        select(AuthSession).where(AuthSession.user_id == user.id)
    ).scalar_one()
    session_row.revoked_at = utc_now()
    db_session.flush()
    response = auth_client.get("/api/v1/auth/me")
    assert response.status_code == 401


def test_invalid_session_rejected(auth_client: TestClient) -> None:
    auth_client.cookies.set(COOKIE, "not-a-real-session-token")
    response = auth_client.get("/api/v1/auth/me")
    assert response.status_code == 401


# --- /auth/me ---


def test_me_returns_safe_identity(auth_client: TestClient) -> None:
    assert _register(auth_client).status_code == 201
    response = auth_client.get("/api/v1/auth/me")
    assert response.status_code == 200
    _assert_safe_user_payload(response.json())


def test_me_unauthenticated_rejected(auth_client: TestClient) -> None:
    response = auth_client.get("/api/v1/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


def test_me_ignores_client_supplied_user_id(auth_client: TestClient) -> None:
    first = _register(auth_client, email="alice@example.com")
    assert first.status_code == 201
    alice_id = first.json()["user"]["id"]
    auth_client.cookies.clear()
    second = _register(auth_client, email="bob@example.com")
    assert second.status_code == 201
    bob_id = second.json()["user"]["id"]
    assert alice_id != bob_id

    # Attempt to substitute Alice via query / body — identity must remain Bob.
    response = auth_client.get(f"/api/v1/auth/me?user_id={alice_id}")
    assert response.status_code == 200
    assert response.json()["user"]["id"] == bob_id
    assert response.json()["user"]["email"].lower() == "bob@example.com"


# --- Logout ---


def test_logout_revokes_session(auth_client: TestClient, db_session: Session) -> None:
    email = f"logout-{uuid4().hex[:10]}@example.com"
    assert _register(auth_client, email=email).status_code == 201
    user = db_session.execute(select(User).where(User.email == email)).scalar_one()
    session_row = db_session.execute(
        select(AuthSession).where(AuthSession.user_id == user.id)
    ).scalar_one()
    assert session_row.revoked_at is None

    response = auth_client.post("/api/v1/auth/logout")
    assert response.status_code == 204
    db_session.refresh(session_row)
    assert session_row.revoked_at is not None


def test_logout_subsequent_me_fails(auth_client: TestClient) -> None:
    assert _register(auth_client).status_code == 201
    assert auth_client.get("/api/v1/auth/me").status_code == 200
    assert auth_client.post("/api/v1/auth/logout").status_code == 204
    response = auth_client.get("/api/v1/auth/me")
    assert response.status_code == 401


# --- Security ---


def test_password_hashes_never_in_api_responses(auth_client: TestClient) -> None:
    responses = [
        _register(auth_client),
        _login(auth_client),
        auth_client.get("/api/v1/auth/me"),
    ]
    for response in responses:
        blob = str(response.json()).lower() if response.content else ""
        assert "password_hash" not in blob
        assert "$argon2" not in blob


def test_passwords_and_tokens_not_in_application_logs(
    auth_client: TestClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    password = "super-secret-password-xyz"
    token_marker = "should-not-appear-as-raw-token"
    with caplog.at_level(logging.DEBUG):
        assert _register(auth_client, password=password).status_code == 201
        raw = auth_client.cookies.get(COOKIE)
        assert raw
        assert auth_client.get("/api/v1/auth/me").status_code == 200
        assert auth_client.post("/api/v1/auth/logout").status_code == 204
        # Force an invalid token path through logging middleware + auth.
        auth_client.cookies.set(COOKIE, token_marker)
        auth_client.get("/api/v1/auth/me")

    combined = "\n".join(r.getMessage() for r in caplog.records)
    assert password not in combined
    assert token_marker not in combined
    assert "$argon2" not in combined


def test_identity_from_session_not_client_user_id(
    auth_client: TestClient,
    db_session: Session,
) -> None:
    email = f"owner-{uuid4().hex[:10]}@example.com"
    assert _register(auth_client, email=email).status_code == 201
    owner = db_session.execute(select(User).where(User.email == email)).scalar_one()
    spoof = uuid4()
    response = auth_client.get(
        "/api/v1/auth/me",
        headers={"X-User-Id": str(spoof)},
        params={"user_id": str(spoof)},
    )
    assert response.status_code == 200
    assert response.json()["user"]["id"] == str(owner.id)


def test_session_stores_hash_not_raw_token(
    auth_client: TestClient,
    db_session: Session,
) -> None:
    email = f"token-hash-{uuid4().hex[:10]}@example.com"
    response = _register(auth_client, email=email)
    raw = response.cookies.get(COOKIE)
    assert raw
    user = db_session.execute(select(User).where(User.email == email)).scalar_one()
    row = db_session.execute(select(AuthSession).where(AuthSession.user_id == user.id)).scalar_one()
    settings = get_settings()
    assert row.token_hash == hash_session_token(raw, settings.resolved_session_secret)
    assert row.token_hash != raw


def test_csrf_rejects_mismatched_origin(auth_client: TestClient) -> None:
    assert _register(auth_client).status_code == 201
    response = auth_client.post(
        "/api/v1/auth/logout",
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CSRF_REJECTED"


def _assert_safe_user_payload_absent(body: dict[str, Any]) -> None:
    blob = str(body).lower()
    assert "password_hash" not in blob
    assert "$argon2" not in blob
    assert "token_hash" not in blob
