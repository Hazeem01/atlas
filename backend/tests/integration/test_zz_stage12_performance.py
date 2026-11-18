"""Stage 12 — NFR-10 beta-scale performance sanity check.

This is a *sanity check*, not a load test and not an SLA (NFR-7 forbids a
99.9% claim in v0.1). It exercises the beta-scale book size named in NFR-10
(<= 50 holdings) against the fixture provider and records approximate
in-process latencies so regressions are visible.

Thresholds are deliberately loose. They exist to catch an order-of-magnitude
regression (for example an N+1 quote fetch), not to certify performance.
"""

from __future__ import annotations

import time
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
from atlas.infrastructure.persistence.models import Instrument
from atlas.main import create_app
from atlas.modules.instruments.domain import INSTRUMENT_TYPE_EQUITY
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.integration.job_helpers import process_until_settled

# NFR-10 names a book of <= 50 holdings as the beta target.
BETA_BOOK_SIZE = 50

# Loose ceilings: an order-of-magnitude guard, not a product SLA.
PORTFOLIO_SNAPSHOT_BUDGET_SECONDS = 10.0
SINGLE_REQUEST_BUDGET_SECONDS = 5.0


@pytest.fixture(autouse=True)
def _reset_limiters() -> Generator[None]:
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
        application.dependency_overrides.clear()
        clear_settings_cache()
        reset_engine()


def _timed(label: str, call: Any) -> tuple[float, Any]:
    started = time.perf_counter()
    result = call()
    elapsed = time.perf_counter() - started
    print(f"[stage12-perf] {label}: {elapsed * 1000:.1f} ms")
    return elapsed, result


def _seed_book_instruments(db_session: Session, count: int) -> list[str]:
    """Create `count` priced fixture-shaped equities to fill a beta-scale book."""
    symbols: list[str] = []
    for index in range(count):
        symbol = f"PF{index:03d}"
        db_session.add(
            Instrument(
                symbol=symbol,
                name=f"Perf Fixture {index}",
                instrument_type=INSTRUMENT_TYPE_EQUITY,
                exchange="NASDAQ",
                currency="USD",
                is_active=True,
            )
        )
        symbols.append(symbol)
    db_session.flush()
    return symbols


def test_nfr10_portfolio_snapshot_at_beta_book_size(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """NFR-10: a 50-holding book renders a snapshot in a few seconds."""
    api_client.post(
        "/api/v1/auth/register",
        json={"email": f"perf-{uuid4().hex[:8]}@example.com", "password": "correct-horse-1"},
    )

    symbols = _seed_book_instruments(db_session, BETA_BOOK_SIZE)
    for symbol in symbols:
        response = api_client.post(
            "/api/v1/portfolio/holdings",
            json={"symbol": symbol, "quantity": "10", "average_cost": "100"},
        )
        assert response.status_code == 201, response.text

    elapsed, response = _timed(
        f"GET /portfolio ({BETA_BOOK_SIZE} holdings)",
        lambda: api_client.get("/api/v1/portfolio"),
    )
    assert response.status_code == 200
    book = response.json()
    assert len(book["holdings"]) == BETA_BOOK_SIZE
    assert elapsed < PORTFOLIO_SNAPSHOT_BUDGET_SECONDS, (
        f"portfolio snapshot took {elapsed:.2f}s for {BETA_BOOK_SIZE} holdings"
    )


def test_nfr10_instrument_and_research_read_paths(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """NFR-10: search, instrument page and research retrieval stay responsive."""
    api_client.post(
        "/api/v1/auth/register",
        json={"email": f"perf-{uuid4().hex[:8]}@example.com", "password": "correct-horse-1"},
    )

    search_elapsed, search = _timed(
        "GET /instruments?query=AAPL",
        lambda: api_client.get("/api/v1/instruments", params={"query": "AAPL"}),
    )
    assert search.status_code == 200
    assert search_elapsed < SINGLE_REQUEST_BUDGET_SECONDS

    detail_elapsed, detail = _timed(
        "GET /instruments/AAPL",
        lambda: api_client.get("/api/v1/instruments/AAPL"),
    )
    assert detail.status_code == 200
    assert detail_elapsed < SINGLE_REQUEST_BUDGET_SECONDS

    history_elapsed, history = _timed(
        "GET /market-data/history/AAPL",
        lambda: api_client.get(
            "/api/v1/market-data/history/AAPL",
            params={"from": "2024-01-01", "to": "2026-08-28"},
        ),
    )
    assert history.status_code == 200
    assert history_elapsed < SINGLE_REQUEST_BUDGET_SECONDS

    # Watchlist with a realistic number of entries.
    for symbol in ("AAPL", "MSFT", "SPY", "VTI", "ZZNQ", "ZZST"):
        api_client.post("/api/v1/watchlist/items", json={"symbol": symbol})
    watchlist_elapsed, watchlist = _timed(
        "GET /watchlist (6 entries)",
        lambda: api_client.get("/api/v1/watchlist"),
    )
    assert watchlist.status_code == 200
    assert len(watchlist.json()["items"]) == 6
    assert watchlist_elapsed < SINGLE_REQUEST_BUDGET_SECONDS

    # Research retrieval after generation (the read path users actually wait on).
    generate = api_client.post("/api/v1/research/AAPL/generate", json={"horizon": "SHORT"})
    assert generate.status_code == 202
    assert process_until_settled(db_session, generate.json()["artifact_id"]) == "READY"

    research_elapsed, research = _timed(
        "GET /research/AAPL (all lenses)",
        lambda: api_client.get("/api/v1/research/AAPL"),
    )
    assert research.status_code == 200
    assert research_elapsed < SINGLE_REQUEST_BUDGET_SECONDS
