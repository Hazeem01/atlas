"""Stage 10 — integrated J1–J9 API journey (User A + User B isolation).

Browser UX is covered by the Next.js app; this smoke asserts the API contract
the frontend relies on for the end-to-end acceptance flow.
"""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from uuid import uuid4

import pytest
from atlas.api.deps import (
    get_db,
    get_fixture_provider_for_tests,
    get_fixture_research_provider_for_tests,
)
from atlas.config import clear_settings_cache, get_settings
from atlas.infrastructure.db import reset_engine
from atlas.infrastructure.identity.rate_limit import reset_all_rate_limiters
from atlas.infrastructure.instruments import seed_fixture_instruments
from atlas.main import create_app
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.integration.job_helpers import process_until_settled

COOKIE = "atlas_session"


@pytest.fixture(autouse=True)
def _reset_auth_limiter() -> Generator[None]:
    reset_all_rate_limiters()
    yield
    reset_all_rate_limiters()


@pytest.fixture
def api_client(db_session: Session) -> Generator[TestClient]:
    clear_settings_cache()
    reset_engine()
    get_fixture_provider_for_tests().set_fail_closed(False)
    get_fixture_research_provider_for_tests().set_fail_closed(False)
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
        get_fixture_research_provider_for_tests().set_fail_closed(False)
        application.dependency_overrides.clear()
        clear_settings_cache()
        reset_engine()


def _register(client: TestClient, email: str) -> dict[str, Any]:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "correct-horse-1"},
    )
    assert response.status_code == 201, response.text
    assert COOKIE in response.cookies
    return response.json()["user"]


def _logout(client: TestClient) -> None:
    response = client.post("/api/v1/auth/logout")
    assert response.status_code == 204
    client.cookies.clear()


def _settle(db_session: Session, artifact_id: Any) -> str:
    """Drain the shared queue until this artifact is terminal; return its status."""
    return process_until_settled(db_session, artifact_id)


def test_stage10_j1_j9_user_a_then_user_b_isolation(
    api_client: TestClient,
    db_session: Session,
) -> None:
    # --- User A: full research workstation journey ---
    user_a_email = f"stage10-a-{uuid4().hex[:8]}@example.com"
    user_a = _register(api_client, user_a_email)
    assert user_a["email"] == user_a_email

    me = api_client.get("/api/v1/auth/me")
    assert me.status_code == 200

    # Empty home surfaces
    watchlist = api_client.get("/api/v1/watchlist")
    assert watchlist.status_code == 200
    assert watchlist.json()["items"] == []

    portfolio = api_client.get("/api/v1/portfolio")
    assert portfolio.status_code == 200
    assert portfolio.json()["holdings"] == []

    # Search supported equity
    search = api_client.get("/api/v1/instruments", params={"query": "AAPL"})
    assert search.status_code == 200
    items = search.json()["items"]
    assert any(item["symbol"] == "AAPL" and item["instrument_type"] == "EQUITY" for item in items)

    # ETF distinguishable in search
    etf_search = api_client.get("/api/v1/instruments", params={"query": "SPY"})
    assert etf_search.status_code == 200
    assert any(
        item["symbol"] == "SPY" and item["instrument_type"] == "ETF"
        for item in etf_search.json()["items"]
    )

    detail = api_client.get("/api/v1/instruments/AAPL")
    assert detail.status_code == 200
    aapl = detail.json()
    assert aapl["symbol"] == "AAPL"
    assert aapl["currency"] == "USD"
    assert "quote" in aapl

    history = api_client.get(
        "/api/v1/market-data/history/AAPL",
        params={"from": "2024-01-01", "to": "2026-08-28"},
    )
    assert history.status_code in {200, 404}

    # Watchlist add
    add_wl = api_client.post("/api/v1/watchlist/items", json={"symbol": "AAPL"})
    assert add_wl.status_code == 201
    listed = api_client.get("/api/v1/watchlist")
    assert any(item["symbol"] == "AAPL" for item in listed.json()["items"])

    # Research generate + process for all lenses
    for horizon in ("SHORT", "MEDIUM", "LONG"):
        gen = api_client.post(
            "/api/v1/research/AAPL/generate",
            json={"horizon": horizon},
        )
        assert gen.status_code == 202, gen.text
        assert _settle(db_session, gen.json()["artifact_id"]) == "READY"
        lens = api_client.get(
            "/api/v1/research/AAPL",
            params={"horizon": horizon},
        )
        assert lens.status_code == 200
        payload = lens.json()
        assert payload["status"] == "READY"
        assert payload["body"]
        assert payload["evidence_ids"]
        evidence = api_client.get(f"/api/v1/research/artifacts/{payload['artifact_id']}/evidence")
        assert evidence.status_code == 200
        provenance = evidence.json()
        assert provenance["generated_at"]
        assert provenance["model_version"] or provenance["prompt_version"]
        assert len(provenance["evidence"]) >= 1

    # Notes create + edit
    note_create = api_client.post(
        "/api/v1/instruments/AAPL/notes",
        json={"body": "User A thesis note for Stage 10"},
    )
    assert note_create.status_code == 201
    note_id = note_create.json()["id"]
    note_edit = api_client.patch(
        f"/api/v1/notes/{note_id}",
        json={"body": "User A thesis note edited"},
    )
    assert note_edit.status_code == 200
    assert note_edit.json()["body"] == "User A thesis note edited"

    # Portfolio add with qty + average cost
    add_holding = api_client.post(
        "/api/v1/portfolio/holdings",
        json={
            "symbol": "AAPL",
            "quantity": "10",
            "average_cost": "100",
            "acquired_on": "2024-01-15",
        },
    )
    assert add_holding.status_code == 201, add_holding.text
    book = add_holding.json()
    assert len(book["holdings"]) == 1
    holding = book["holdings"][0]
    assert holding["quantity"].startswith("10")
    if holding["pricing_status"] == "PRICED":
        assert holding["weight"] is not None
        assert holding["unrealised_pnl"] is not None
        assert book["totals"]["concentration"]["largest_weight"] is not None
    else:
        assert holding["market_value"] is None
        assert holding["weight"] is None

    # Logout User A — protected routes fail
    _logout(api_client)
    assert api_client.get("/api/v1/auth/me").status_code == 401
    assert api_client.get("/api/v1/watchlist").status_code == 401
    assert api_client.get("/api/v1/portfolio").status_code == 401

    # --- User B: isolation ---
    user_b_email = f"stage10-b-{uuid4().hex[:8]}@example.com"
    _register(api_client, user_b_email)

    wl_b = api_client.get("/api/v1/watchlist")
    assert wl_b.status_code == 200
    assert wl_b.json()["items"] == []

    pf_b = api_client.get("/api/v1/portfolio")
    assert pf_b.status_code == 200
    assert pf_b.json()["holdings"] == []

    notes_b = api_client.get("/api/v1/instruments/AAPL/notes")
    assert notes_b.status_code == 200
    assert notes_b.json()["items"] == []

    stolen = api_client.get(f"/api/v1/notes/{note_id}")
    assert stolen.status_code == 404

    # Research private state for User B starts empty
    lenses_b = api_client.get("/api/v1/research/AAPL")
    assert lenses_b.status_code == 200
    assert all(item["status"] == "EMPTY" for item in lenses_b.json()["lenses"])

    # Negative paths
    unknown = api_client.get("/api/v1/instruments/ZZZZNOTREAL")
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] in {"NOT_IN_UNIVERSE", "NOT_FOUND"}

    empty_note = api_client.post(
        "/api/v1/instruments/AAPL/notes",
        json={"body": "   "},
    )
    assert empty_note.status_code in {400, 422}

    bad_holding = api_client.post(
        "/api/v1/portfolio/holdings",
        json={"symbol": "AAPL", "quantity": "0"},
    )
    assert bad_holding.status_code in {400, 422}

    # No recommendation/prediction surfaces in research lens payload
    body = lenses_b.text.lower()
    assert "you should buy" not in body
    assert "target price" not in body
    assert "atlas recommends" not in body
