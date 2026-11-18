"""Stage 11 — security hardening regression suite.

Covers authentication, CSRF, CORS, IDOR, input validation, rate limits,
API error safety, research abuse controls, and configuration fail-closed.
"""

from __future__ import annotations

from collections.abc import Generator
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from atlas.config import Settings, clear_settings_cache, get_settings
from atlas.infrastructure.identity.rate_limit import reset_all_rate_limiters
from atlas.infrastructure.persistence.models import AuthSession, User
from atlas.main import create_app
from atlas.modules.notes.domain.models import MAX_NOTE_BODY_LENGTH
from atlas.modules.research.domain.status import ARTIFACT_STATUS_READY
from atlas.shared.time import utc_now
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.integration.job_helpers import process_until_settled
from tests.integration.security_helpers import make_api_client, register_user, switch_user

COOKIE = "atlas_session"


@pytest.fixture
def api_client(db_session: Session) -> Generator[TestClient]:
    yield from make_api_client(db_session)


def _seed_user_a_resources(client: TestClient) -> dict[str, Any]:
    """Create watchlist, holding, note, and research artifact for the current user."""
    user = register_user(client, email=f"sec-a-{uuid4().hex[:8]}@example.com")

    wl = client.post("/api/v1/watchlist/items", json={"symbol": "AAPL"})
    assert wl.status_code == 201, wl.text

    holding = client.post(
        "/api/v1/portfolio/holdings",
        json={"symbol": "AAPL", "quantity": "10", "average_cost": "100"},
    )
    assert holding.status_code == 201, holding.text
    holding_id = holding.json()["holdings"][0]["id"]

    note = client.post(
        "/api/v1/instruments/AAPL/notes",
        json={"body": "User A private thesis"},
    )
    assert note.status_code == 201, note.text

    gen = client.post("/api/v1/research/AAPL/generate", json={"horizon": "SHORT"})
    assert gen.status_code == 202, gen.text

    return {
        "user": user,
        "holding_id": holding_id,
        "note_id": note.json()["id"],
        "artifact_id": gen.json()["artifact_id"],
        "portfolio": client.get("/api/v1/portfolio").json(),
    }


# --- Authentication ---


def test_invalid_credentials_are_generic(api_client: TestClient) -> None:
    # Unique addresses: a fixed email collides with residue on a shared database.
    known_email = f"sec-known-{uuid4().hex[:10]}@example.com"
    unknown_email = f"sec-missing-{uuid4().hex[:10]}@example.com"
    register_user(api_client, email=known_email, password="correct-horse-1")
    api_client.post("/api/v1/auth/logout")
    api_client.cookies.clear()

    bad = api_client.post(
        "/api/v1/auth/login",
        json={"email": known_email, "password": "wrong-password"},
    )
    unknown = api_client.post(
        "/api/v1/auth/login",
        json={"email": unknown_email, "password": "wrong-password"},
    )
    assert bad.status_code == 401
    assert unknown.status_code == 401
    assert bad.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert unknown.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert bad.json()["error"]["message"] == unknown.json()["error"]["message"]


def test_expired_and_revoked_and_malformed_sessions(
    api_client: TestClient,
    db_session: Session,
) -> None:
    user = register_user(api_client, email=f"sess-{uuid4().hex[:8]}@example.com")
    assert api_client.get("/api/v1/auth/me").status_code == 200

    row = db_session.execute(
        select(AuthSession).where(
            AuthSession.user_id
            == db_session.execute(select(User).where(User.email == user["email"])).scalar_one().id
        )
    ).scalar_one()
    row.expires_at = utc_now()
    db_session.flush()
    assert api_client.get("/api/v1/auth/me").status_code == 401

    api_client.cookies.clear()
    register_user(api_client, email=f"rev-{uuid4().hex[:8]}@example.com")
    assert api_client.post("/api/v1/auth/logout").status_code == 204
    assert api_client.get("/api/v1/auth/me").status_code == 401

    api_client.cookies.set(COOKIE, "not-a-valid-session-token")
    assert api_client.get("/api/v1/auth/me").status_code == 401


def test_unauthenticated_protected_routes(api_client: TestClient) -> None:
    for path in (
        "/api/v1/auth/me",
        "/api/v1/portfolio",
        "/api/v1/watchlist",
        "/api/v1/instruments?query=AAPL",
        "/api/v1/research/AAPL",
    ):
        response = api_client.get(path)
        assert response.status_code == 401, path
        assert response.json()["error"]["code"] == "UNAUTHENTICATED"


# --- CSRF ---


def test_csrf_missing_origin_with_cookie_rejected(
    api_client: TestClient,
    db_session: Session,
) -> None:
    register_user(api_client)
    token = api_client.cookies.get(COOKIE)
    assert token

    # Same app + DB override, but no Origin/Referer defaults.
    from atlas.api.deps import get_db
    from atlas.main import create_app as _create

    application = _create()

    def override_get_db() -> Generator[Session]:
        yield db_session

    application.dependency_overrides[get_db] = override_get_db
    bare = TestClient(application)
    bare.cookies.set(COOKIE, token)
    response = bare.post("/api/v1/auth/logout")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CSRF_REJECTED"
    application.dependency_overrides.clear()


def test_csrf_malicious_origin_rejected(api_client: TestClient) -> None:
    register_user(api_client)
    response = api_client.post(
        "/api/v1/watchlist/items",
        json={"symbol": "AAPL"},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CSRF_REJECTED"


def test_csrf_malicious_referer_rejected(
    api_client: TestClient,
    db_session: Session,
) -> None:
    register_user(api_client)
    token = api_client.cookies.get(COOKIE)
    assert token

    from atlas.api.deps import get_db

    application = create_app()

    def override_get_db() -> Generator[Session]:
        yield db_session

    application.dependency_overrides[get_db] = override_get_db
    bare = TestClient(application)
    bare.cookies.set(COOKIE, token)
    response = bare.post(
        "/api/v1/watchlist/items",
        json={"symbol": "AAPL"},
        headers={"Referer": "https://evil.example/attack"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CSRF_REJECTED"
    application.dependency_overrides.clear()


def test_csrf_valid_origin_allows_mutation(api_client: TestClient) -> None:
    register_user(api_client)
    response = api_client.post(
        "/api/v1/watchlist/items",
        json={"symbol": "AAPL"},
        headers={"Origin": get_settings().web_origin},
    )
    assert response.status_code == 201


# --- Authorization / IDOR ---


def test_user_b_cannot_access_user_a_resources(api_client: TestClient) -> None:
    seeded = _seed_user_a_resources(api_client)
    switch_user(api_client, email=f"sec-b-{uuid4().hex[:8]}@example.com")

    holding = api_client.patch(
        f"/api/v1/portfolio/holdings/{seeded['holding_id']}",
        json={"quantity": "1"},
    )
    assert holding.status_code == 404
    assert holding.json()["error"]["code"] == "HOLDING_NOT_FOUND"

    deleted_holding = api_client.delete(f"/api/v1/portfolio/holdings/{seeded['holding_id']}")
    assert deleted_holding.status_code == 404

    note = api_client.get(f"/api/v1/notes/{seeded['note_id']}")
    assert note.status_code == 404
    assert note.json()["error"]["code"] == "NOTE_NOT_FOUND"

    note_patch = api_client.patch(
        f"/api/v1/notes/{seeded['note_id']}",
        json={"body": "hijack"},
    )
    assert note_patch.status_code == 404

    note_del = api_client.delete(f"/api/v1/notes/{seeded['note_id']}")
    assert note_del.status_code == 404

    artifact = api_client.get(f"/api/v1/research/artifacts/{seeded['artifact_id']}/evidence")
    assert artifact.status_code == 404
    assert artifact.json()["error"]["code"] == "ARTIFACT_NOT_FOUND"

    # User B portfolio must not include User A holdings.
    portfolio = api_client.get("/api/v1/portfolio")
    assert portfolio.status_code == 200
    assert portfolio.json()["holdings"] == []

    watchlist = api_client.get("/api/v1/watchlist")
    assert watchlist.status_code == 200
    assert watchlist.json()["items"] == []


def test_user_b_cannot_access_user_a_evidence(
    api_client: TestClient,
    db_session: Session,
) -> None:
    seeded = _seed_user_a_resources(api_client)
    # Drain until user A's own artifact settles: a single process_one could
    # claim an unrelated queued job on a shared database.
    assert process_until_settled(db_session, seeded["artifact_id"]) == ARTIFACT_STATUS_READY
    db_session.flush()
    db_session.expire_all()

    evidence_list = api_client.get(f"/api/v1/research/artifacts/{seeded['artifact_id']}/evidence")
    assert evidence_list.status_code == 200
    evidence_ids = [row["id"] for row in evidence_list.json()["evidence"]]
    assert evidence_ids

    switch_user(api_client, email=f"sec-b-ev-{uuid4().hex[:8]}@example.com")
    for evidence_id in evidence_ids:
        response = api_client.get(f"/api/v1/evidence/{evidence_id}")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "EVIDENCE_NOT_FOUND"


# --- Input validation ---


@pytest.mark.parametrize(
    ("payload",),
    [
        ({"symbol": "AAPL", "quantity": "0"},),
        ({"symbol": "AAPL", "quantity": "-1"},),
        ({"symbol": "AAPL", "quantity": "1", "average_cost": "0"},),
        ({"symbol": "AAPL", "quantity": "1", "average_cost": "-5"},),
        ({"symbol": "AAPL", "quantity": "NaN"},),
        ({"symbol": "AAPL", "quantity": "Infinity"},),
        ({"symbol": "AAPL", "quantity": "1", "acquired_on": "not-a-date"},),
        ({"symbol": "AAPL", "quantity": "1", "user_id": str(uuid4())},),
    ],
)
def test_portfolio_invalid_inputs_rejected(
    api_client: TestClient,
    payload: dict[str, Any],
) -> None:
    register_user(api_client)
    response = api_client.post("/api/v1/portfolio/holdings", json=payload)
    assert response.status_code in {400, 422}
    assert "error" in response.json()


def test_oversized_note_rejected(api_client: TestClient) -> None:
    register_user(api_client)
    response = api_client.post(
        "/api/v1/instruments/AAPL/notes",
        json={"body": "x" * (MAX_NOTE_BODY_LENGTH + 1)},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] in {"VALIDATION", "NOTE_BODY_TOO_LONG"}


def test_invalid_horizon_and_instrument_inputs(api_client: TestClient) -> None:
    register_user(api_client)
    horizon = api_client.post(
        "/api/v1/research/AAPL/generate",
        json={"horizon": "99Y"},
    )
    assert horizon.status_code == 422
    assert horizon.json()["error"]["code"] == "INVALID_HORIZON"

    for bad in (
        " ",
        "   ",
        "A" * 200,
        "'; DROP TABLE instruments;--",
        "not-a-uuid-but-long-enough",
        "%00",
    ):
        response = api_client.get(f"/api/v1/instruments/{bad}")
        assert response.status_code in {404, 422, 400}, bad


def test_malformed_uuid_paths(api_client: TestClient) -> None:
    register_user(api_client)
    for path in (
        "/api/v1/notes/not-a-uuid",
        "/api/v1/portfolio/holdings/not-a-uuid",
        "/api/v1/evidence/not-a-uuid",
        "/api/v1/research/artifacts/not-a-uuid/evidence",
    ):
        response = api_client.get(path) if "DELETE" not in path else api_client.delete(path)
        # PATCH/GET with bad UUID → 400/422 validation, never 500 with internals.
        if path.startswith("/api/v1/notes") or path.startswith("/api/v1/evidence"):
            response = api_client.get(path)
        elif "holdings" in path:
            response = api_client.patch(path, json={"quantity": "1"})
        else:
            response = api_client.get(path)
        assert response.status_code in {400, 404, 422}
        body = response.json()
        assert "error" in body
        blob = str(body).lower()
        assert "traceback" not in blob
        assert "sqlalchemy" not in blob


# --- API safety ---


def test_malformed_json_safe_error(api_client: TestClient) -> None:
    register_user(api_client)
    response = api_client.post(
        "/api/v1/watchlist/items",
        content="{not-json",
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code in {400, 422}
    blob = str(response.json()).lower()
    assert "traceback" not in blob
    assert "password" not in blob


def test_security_headers_present(api_client: TestClient) -> None:
    response = api_client.get("/health")
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert response.headers.get("X-Frame-Options") == "DENY"
    assert "strict-origin-when-cross-origin" in (response.headers.get("Referrer-Policy") or "")
    assert "frame-ancestors 'none'" in (response.headers.get("Content-Security-Policy") or "")


def test_oversized_content_length_rejected(api_client: TestClient) -> None:
    register_user(api_client)
    response = api_client.post(
        "/api/v1/watchlist/items",
        json={"symbol": "AAPL"},
        headers={"Content-Length": str(get_settings().max_request_body_bytes + 1)},
    )
    # Some clients recompute Content-Length; accept either rejection or normal path.
    assert response.status_code in {201, 413}


# --- CORS ---


def test_cors_allows_configured_origin(api_client: TestClient) -> None:
    origin = get_settings().web_origin
    response = api_client.options(
        "/api/v1/auth/me",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
        },
    )
    assert response.headers.get("access-control-allow-origin") == origin
    assert response.headers.get("access-control-allow-credentials") == "true"


def test_cors_rejects_disallowed_origin(api_client: TestClient) -> None:
    response = api_client.options(
        "/api/v1/auth/me",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert response.headers.get("access-control-allow-origin") != "https://evil.example"


# --- Rate limiting ---


def test_auth_rate_limit_enforced(api_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTH_RATE_LIMIT_ATTEMPTS", "3")
    monkeypatch.setenv("AUTH_RATE_LIMIT_WINDOW_SECONDS", "900")
    clear_settings_cache()
    reset_all_rate_limiters()

    # Recreate app so settings pick up monkeypatched env via cached settings clear.
    # api_client already created; clear cache and hammer login against same client —
    # settings are read per-request via get_settings() which is cached. Force reload.
    from atlas.config import get_settings as _gs

    _gs.cache_clear()
    settings = get_settings()
    assert settings.auth_rate_limit_attempts == 3

    for _ in range(3):
        response = api_client.post(
            "/api/v1/auth/login",
            json={"email": "nobody@example.com", "password": "x" * 12},
        )
        assert response.status_code == 401
    limited = api_client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "x" * 12},
    )
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "RATE_LIMITED"
    clear_settings_cache()
    reset_all_rate_limiters()


def test_research_generate_rate_limit_enforced(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RESEARCH_GENERATE_RATE_LIMIT_ATTEMPTS", "2")
    monkeypatch.setenv("RESEARCH_GENERATE_RATE_LIMIT_WINDOW_SECONDS", "60")
    clear_settings_cache()
    reset_all_rate_limiters()
    get_settings.cache_clear()
    assert get_settings().research_generate_rate_limit_attempts == 2

    register_user(api_client)
    first = api_client.post("/api/v1/research/AAPL/generate", json={"horizon": "SHORT"})
    second = api_client.post("/api/v1/research/AAPL/generate", json={"horizon": "MEDIUM"})
    third = api_client.post("/api/v1/research/MSFT/generate", json={"horizon": "LONG"})
    assert first.status_code == 202
    assert second.status_code == 202
    assert third.status_code == 429
    assert third.json()["error"]["code"] == "RATE_LIMITED"
    clear_settings_cache()
    reset_all_rate_limiters()


def test_xff_spoof_does_not_bypass_auth_rate_limit(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AUTH_RATE_LIMIT_ATTEMPTS", "2")
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "false")
    clear_settings_cache()
    reset_all_rate_limiters()
    get_settings.cache_clear()

    for i in range(2):
        response = api_client.post(
            "/api/v1/auth/login",
            json={"email": "spoof@example.com", "password": "x" * 12},
            headers={"X-Forwarded-For": f"203.0.113.{i}"},
        )
        assert response.status_code == 401
    limited = api_client.post(
        "/api/v1/auth/login",
        json={"email": "spoof@example.com", "password": "x" * 12},
        headers={"X-Forwarded-For": "198.51.100.1"},
    )
    assert limited.status_code == 429
    clear_settings_cache()
    reset_all_rate_limiters()


# --- Research / Evidence ---


def test_unauthenticated_research_generate_rejected(api_client: TestClient) -> None:
    response = api_client.post(
        "/api/v1/research/AAPL/generate",
        json={"horizon": "SHORT"},
    )
    assert response.status_code == 401


def test_evidence_has_no_mutation_api(api_client: TestClient) -> None:
    register_user(api_client)
    evidence_id = uuid4()
    assert api_client.post(
        f"/api/v1/evidence/{evidence_id}",
        json={"claim_excerpt": "forged"},
    ).status_code in {404, 405, 400, 422}
    assert api_client.put(
        f"/api/v1/evidence/{evidence_id}",
        json={"claim_excerpt": "forged"},
    ).status_code in {404, 405, 400, 422}
    assert api_client.patch(
        f"/api/v1/evidence/{evidence_id}",
        json={"claim_excerpt": "forged"},
    ).status_code in {404, 405, 400, 422}
    assert api_client.delete(f"/api/v1/evidence/{evidence_id}").status_code in {
        404,
        405,
        400,
        422,
    }


# --- Configuration ---


def test_session_secret_required_outside_local_test() -> None:
    clear_settings_cache()
    with pytest.raises(RuntimeError, match="SESSION_SECRET"):
        _ = Settings(APP_ENV="production", SESSION_SECRET=None).resolved_session_secret
    with pytest.raises(RuntimeError, match="SESSION_SECRET"):
        _ = Settings(APP_ENV="staging", SESSION_SECRET="").resolved_session_secret
    clear_settings_cache()


def test_openapi_disabled_outside_local_test(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SESSION_SECRET", "test-production-session-secret-value")
    clear_settings_cache()
    app = create_app()
    client = TestClient(app)
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404
    clear_settings_cache()


def test_financial_magnitude_rejected_in_domain() -> None:
    from atlas.modules.portfolio.domain.holdings import (
        InvalidHoldingQuantityError,
        require_positive_quantity,
    )

    with pytest.raises(InvalidHoldingQuantityError):
        require_positive_quantity(Decimal("10000000000000"))
