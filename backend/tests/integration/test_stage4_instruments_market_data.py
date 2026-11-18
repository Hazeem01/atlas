"""Stage 4 instruments + market-data API and persistence integration tests."""

from __future__ import annotations

from collections.abc import Generator
from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from atlas.api.deps import get_db, get_fixture_provider_for_tests
from atlas.config import clear_settings_cache, get_settings
from atlas.infrastructure.db import reset_engine
from atlas.infrastructure.identity.rate_limit import reset_all_rate_limiters
from atlas.infrastructure.instruments import seed_fixture_instruments
from atlas.infrastructure.persistence.models import Instrument, MarketPriceHistory, MarketQuote
from atlas.main import create_app
from atlas.modules.instruments.domain import INSTRUMENT_TYPE_EQUITY
from atlas.shared.currency import USD
from atlas.shared.time import utc_now
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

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


def _register(client: TestClient, email: str | None = None) -> Any:
    return client.post(
        "/api/v1/auth/register",
        json={
            "email": email or f"user-{uuid4().hex[:8]}@example.com",
            "password": "correct-horse-1",
        },
    )


def _auth_headers_cookie(client: TestClient) -> None:
    response = _register(client)
    assert response.status_code == 201
    assert COOKIE in response.cookies


# --- Persistence ---


def test_quote_and_history_persistence(api_client: TestClient, db_session: Session) -> None:
    _auth_headers_cookie(api_client)
    quote_resp = api_client.get("/api/v1/market-data/quotes/AAPL")
    assert quote_resp.status_code == 200
    body = quote_resp.json()
    assert body["currency"] == USD
    assert body["as_of"]
    assert body["source"] == "fixture-dev"
    assert body["cadence"] in {"DELAYED", "EOD"}

    # Scoped to AAPL: unrelated market-data rows may already exist.
    aapl_id = db_session.execute(
        select(Instrument.id).where(Instrument.symbol == "AAPL")
    ).scalar_one()

    count = db_session.execute(
        select(func.count()).select_from(MarketQuote).where(MarketQuote.instrument_id == aapl_id)
    ).scalar_one()
    assert count >= 1

    start = (utc_now() - timedelta(days=7)).date()
    end = utc_now().date()
    hist_resp = api_client.get(
        f"/api/v1/market-data/history/AAPL?from={start.isoformat()}&to={end.isoformat()}"
    )
    assert hist_resp.status_code == 200
    hist = hist_resp.json()
    assert hist["adjustment_policy"] == "SPLIT_ADJUSTED"
    assert len(hist["points"]) >= 1

    hist_count = db_session.execute(
        select(func.count())
        .select_from(MarketPriceHistory)
        .where(MarketPriceHistory.instrument_id == aapl_id)
    ).scalar_one()
    assert hist_count >= 1

    # Upsert: second call does not explode unique constraint
    hist_resp2 = api_client.get(
        f"/api/v1/market-data/history/AAPL?from={start.isoformat()}&to={end.isoformat()}"
    )
    assert hist_resp2.status_code == 200
    hist_count2 = db_session.execute(
        select(func.count())
        .select_from(MarketPriceHistory)
        .where(MarketPriceHistory.instrument_id == aapl_id)
    ).scalar_one()
    assert hist_count2 == hist_count


def test_instrument_market_data_relationship(api_client: TestClient, db_session: Session) -> None:
    _auth_headers_cookie(api_client)
    api_client.get("/api/v1/market-data/quotes/SPY")
    instrument = db_session.execute(
        select(Instrument).where(Instrument.symbol == "SPY")
    ).scalar_one()
    quote = (
        db_session.execute(
            select(MarketQuote)
            .where(MarketQuote.instrument_id == instrument.id)
            .order_by(MarketQuote.as_of.desc())
        )
        .scalars()
        .first()
    )
    assert quote is not None
    assert quote.instrument_id == instrument.id
    assert quote.as_of.tzinfo is not None


def test_correct_timestamps_on_persisted_quote(api_client: TestClient, db_session: Session) -> None:
    _auth_headers_cookie(api_client)
    before = utc_now()
    api_client.get("/api/v1/market-data/quotes/MSFT")
    after = utc_now()
    # Scoped to MSFT: the newest row in the whole table may belong to another test.
    msft_id = db_session.execute(
        select(Instrument.id).where(Instrument.symbol == "MSFT")
    ).scalar_one()
    quote = (
        db_session.execute(
            select(MarketQuote)
            .where(MarketQuote.instrument_id == msft_id)
            .order_by(MarketQuote.observed_at.desc())
        )
        .scalars()
        .first()
    )
    assert quote is not None
    assert quote.observed_at >= before
    assert quote.observed_at <= after
    assert quote.as_of.tzinfo is not None


# --- API ---


def test_authenticated_instrument_search(api_client: TestClient) -> None:
    unauth = api_client.get("/api/v1/instruments?query=AAPL")
    assert unauth.status_code == 401
    assert unauth.json()["error"]["code"] == "UNAUTHENTICATED"

    _auth_headers_cookie(api_client)
    response = api_client.get("/api/v1/instruments?query=AAPL")
    assert response.status_code == 200
    items = response.json()["items"]
    assert any(i["symbol"] == "AAPL" and i["instrument_type"] == "EQUITY" for i in items)

    by_name = api_client.get("/api/v1/instruments?query=Vanguard")
    assert by_name.status_code == 200
    assert any(
        i["symbol"] == "VTI" and i["instrument_type"] == "ETF" for i in by_name.json()["items"]
    )


def test_authenticated_instrument_detail_and_quote(api_client: TestClient) -> None:
    _auth_headers_cookie(api_client)
    response = api_client.get("/api/v1/instruments/SPY")
    assert response.status_code == 200
    body = response.json()
    assert body["symbol"] == "SPY"
    assert body["instrument_type"] == "ETF"
    assert body["currency"] == USD
    assert body["quote"]["availability"] in {"AVAILABLE", "STALE"}
    assert body["quote"]["price"] is not None
    assert body["quote"]["as_of"]
    assert body["quote"]["cadence"] in {"DELAYED", "EOD"}
    assert "live" not in str(body).lower()
    assert "real-time" not in str(body).lower()
    assert "real_time" not in str(body).lower()


def test_unknown_ticker_no_fabrication(api_client: TestClient) -> None:
    _auth_headers_cookie(api_client)
    response = api_client.get("/api/v1/instruments/NOTAREALTICKER")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_IN_UNIVERSE"
    assert "price" not in response.json().get("error", {})


def test_unsupported_instrument_in_db(api_client: TestClient, db_session: Session) -> None:
    _auth_headers_cookie(api_client)
    row = Instrument(
        symbol="OPTX",
        name="Unsupported Option Placeholder",
        instrument_type="OPTION",
        exchange="OPRA",
        currency=USD,
        is_active=True,
    )
    db_session.add(row)
    db_session.flush()

    response = api_client.get("/api/v1/instruments/OPTX")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "UNSUPPORTED_INSTRUMENT"

    search = api_client.get("/api/v1/instruments?query=OPTX")
    assert search.status_code == 200
    assert search.json()["items"] == []


def test_missing_quote_api(api_client: TestClient) -> None:
    _auth_headers_cookie(api_client)
    detail = api_client.get("/api/v1/instruments/ZZNQ")
    assert detail.status_code == 200
    assert detail.json()["quote"]["availability"] == "MISSING"
    assert detail.json()["quote"]["price"] is None

    quote = api_client.get("/api/v1/market-data/quotes/ZZNQ")
    assert quote.status_code == 404
    assert quote.json()["error"]["code"] == "NO_DATA"


def test_missing_history_and_stale(api_client: TestClient) -> None:
    _auth_headers_cookie(api_client)
    start = date(2026, 1, 1)
    end = date(2026, 1, 10)
    missing = api_client.get(
        f"/api/v1/market-data/history/ZZNH?from={start.isoformat()}&to={end.isoformat()}"
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "NO_DATA"

    stale = api_client.get("/api/v1/market-data/quotes/ZZST")
    assert stale.status_code == 200
    assert stale.json()["availability"] == "STALE"
    assert stale.json()["stale"] is True


def test_provider_failure_api(api_client: TestClient) -> None:
    _auth_headers_cookie(api_client)
    get_fixture_provider_for_tests().set_fail_closed(True)
    try:
        response = api_client.get("/api/v1/market-data/quotes/AAPL")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "PROVIDER_UNAVAILABLE"
        blob = str(response.json()).lower()
        assert "api_key" not in blob
        assert "secret" not in blob
        assert "password" not in blob
        assert "traceback" not in blob
    finally:
        get_fixture_provider_for_tests().set_fail_closed(False)


def test_no_provider_credentials_exposed(api_client: TestClient) -> None:
    _auth_headers_cookie(api_client)
    for path in (
        "/api/v1/instruments/AAPL",
        "/api/v1/market-data/quotes/AAPL",
    ):
        body = str(api_client.get(path).json()).lower()
        assert "market_data_api_key" not in body
        assert "api_key" not in body
        assert "credential" not in body


def test_equity_etf_search_distinct(api_client: TestClient) -> None:
    _auth_headers_cookie(api_client)
    equity = api_client.get("/api/v1/instruments?query=Apple").json()["items"]
    etf = api_client.get("/api/v1/instruments?query=SPDR").json()["items"]
    assert equity[0]["instrument_type"] == "EQUITY"
    assert etf[0]["instrument_type"] == "ETF"
    assert equity[0]["instrument_type"] != etf[0]["instrument_type"]


def test_future_instrument_class_persistable(db_session: Session) -> None:
    """DB remains structurally open for OPTION/CRYPTO (POD-6); app rejects them."""
    row = Instrument(
        symbol="BTCUSD",
        name="Bitcoin Placeholder",
        instrument_type="CRYPTO",
        exchange=None,
        currency=USD,
        is_active=True,
    )
    db_session.add(row)
    db_session.flush()
    loaded = db_session.execute(
        select(Instrument).where(Instrument.symbol == "BTCUSD")
    ).scalar_one()
    assert loaded.instrument_type == "CRYPTO"
    assert loaded.instrument_type != INSTRUMENT_TYPE_EQUITY


def test_history_range_deterministic(api_client: TestClient) -> None:
    _auth_headers_cookie(api_client)
    start = date(2026, 2, 2)
    end = date(2026, 2, 6)
    first = api_client.get(
        f"/api/v1/market-data/history/VTI?from={start.isoformat()}&to={end.isoformat()}"
    ).json()
    second = api_client.get(
        f"/api/v1/market-data/history/VTI?from={start.isoformat()}&to={end.isoformat()}"
    ).json()
    assert [p["close"] for p in first["points"]] == [p["close"] for p in second["points"]]
    assert all(Decimal(p["close"]) > 0 for p in first["points"])
