"""Shared helpers for Stage 11 security integration tests."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from uuid import uuid4

from atlas.api.deps import get_db, get_fixture_provider_for_tests
from atlas.config import clear_settings_cache, get_settings
from atlas.infrastructure.db import reset_engine
from atlas.infrastructure.identity.rate_limit import reset_all_rate_limiters
from atlas.infrastructure.instruments import seed_fixture_instruments
from atlas.main import create_app
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session


def make_api_client(db_session: Session) -> Generator[TestClient]:
    """Yield a TestClient bound to the rolled-back DB with safe Origin header."""
    clear_settings_cache()
    reset_engine()
    reset_all_rate_limiters()
    get_fixture_provider_for_tests().set_fail_closed(False)
    seed_fixture_instruments(db_session)

    def override_get_db() -> Generator[Session]:
        yield db_session

    application = create_app()
    application.dependency_overrides[get_db] = override_get_db
    client = TestClient(application, headers={"Origin": get_settings().web_origin})
    try:
        yield client
    finally:
        get_fixture_provider_for_tests().set_fail_closed(False)
        application.dependency_overrides.clear()
        clear_settings_cache()
        reset_engine()
        reset_all_rate_limiters()


def register_user(
    client: TestClient,
    *,
    email: str | None = None,
    password: str = "correct-horse-1",
) -> dict[str, Any]:
    email = email or f"user-{uuid4().hex[:10]}@example.com"
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    return {"email": email, "password": password, "user": body["user"]}


def switch_user(
    client: TestClient,
    *,
    email: str,
    password: str = "correct-horse-1",
) -> dict[str, Any]:
    """Logout current session (if any) and register a fresh account."""
    client.post("/api/v1/auth/logout")
    client.cookies.clear()
    return register_user(client, email=email, password=password)
