"""Stage 6 portfolio API, ownership, persistence, and snapshot integration tests."""

from __future__ import annotations

from collections.abc import Generator
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from atlas.api.deps import get_db, get_fixture_provider_for_tests
from atlas.config import clear_settings_cache, get_settings
from atlas.infrastructure.db import reset_engine
from atlas.infrastructure.identity.rate_limit import reset_all_rate_limiters
from atlas.infrastructure.instruments import seed_fixture_instruments
from atlas.infrastructure.persistence.models import Holding, Instrument, Portfolio
from atlas.main import create_app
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


def _auth(client: TestClient, email: str | None = None) -> dict[str, Any]:
    response = _register(client, email=email)
    assert response.status_code == 201
    assert COOKIE in response.cookies
    return response.json()["user"]


def _as_user_b(client: TestClient, email: str) -> dict[str, Any]:
    prior = client.cookies.get(COOKIE)
    assert prior is not None
    client.cookies.clear()
    user = _auth(client, email=email)
    assert client.cookies.get(COOKIE) != prior
    return user


# --- Auth ---


def test_portfolio_requires_authentication(api_client: TestClient) -> None:
    response = api_client.get("/api/v1/portfolio")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


# --- Happy path CRUD + maths ---


def test_get_empty_portfolio_auto_creates(api_client: TestClient, db_session: Session) -> None:
    user = _auth(api_client)
    response = api_client.get("/api/v1/portfolio")
    assert response.status_code == 200
    body = response.json()
    assert body["portfolio"]["base_currency"] == "USD"
    assert body["holdings"] == []
    assert Decimal(body["totals"]["total_priced_market_value"]) == Decimal("0")
    assert body["totals"]["concentration"]["holding_count"] == 0
    assert body["totals"]["concentration"]["largest_weight"] is None

    count = db_session.scalar(
        select(func.count()).select_from(Portfolio).where(Portfolio.user_id == user["id"])
    )
    assert count == 1


def test_one_portfolio_per_user(api_client: TestClient, db_session: Session) -> None:
    user = _auth(api_client)
    api_client.get("/api/v1/portfolio")
    api_client.get("/api/v1/portfolio")
    api_client.post(
        "/api/v1/portfolio/holdings",
        json={"symbol": "AAPL", "quantity": "1"},
    )
    count = db_session.scalar(
        select(func.count()).select_from(Portfolio).where(Portfolio.user_id == user["id"])
    )
    assert count == 1


def test_add_equity_etf_and_verify_snapshot(api_client: TestClient) -> None:
    _auth(api_client)
    equity = api_client.post(
        "/api/v1/portfolio/holdings",
        json={
            "symbol": "AAPL",
            "quantity": "10",
            "average_cost": "180.00",
            "acquired_on": "2026-01-15",
        },
    )
    assert equity.status_code == 201
    etf = api_client.post(
        "/api/v1/portfolio/holdings",
        json={"symbol": "SPY", "quantity": "5", "average_cost": "400"},
    )
    assert etf.status_code == 201

    body = api_client.get("/api/v1/portfolio").json()
    assert len(body["holdings"]) == 2
    by_symbol = {h["instrument"]["symbol"]: h for h in body["holdings"]}

    aapl = by_symbol["AAPL"]
    spy = by_symbol["SPY"]
    assert aapl["instrument"]["instrument_type"] == "EQUITY"
    assert spy["instrument"]["instrument_type"] == "ETF"
    assert aapl["pricing_status"] == "PRICED"
    assert spy["pricing_status"] == "PRICED"
    assert aapl["acquired_on"] == "2026-01-15"

    aapl_price = Decimal(aapl["price"]["value"])
    spy_price = Decimal(spy["price"]["value"])
    aapl_mv = Decimal("10") * aapl_price
    spy_mv = Decimal("5") * spy_price
    total = aapl_mv + spy_mv

    assert Decimal(aapl["market_value"]) == aapl_mv
    assert Decimal(spy["market_value"]) == spy_mv
    assert Decimal(body["totals"]["total_priced_market_value"]) == total
    assert Decimal(aapl["weight"]) == aapl_mv / total
    assert Decimal(spy["weight"]) == spy_mv / total
    assert Decimal(aapl["weight"]) + Decimal(spy["weight"]) == Decimal("1")

    aapl_pnl = (aapl_price - Decimal("180.00")) * Decimal("10")
    assert Decimal(aapl["unrealised_pnl"]) == aapl_pnl

    largest = max(Decimal(aapl["weight"]), Decimal(spy["weight"]))
    assert Decimal(body["totals"]["concentration"]["largest_weight"]) == largest
    assert body["totals"]["concentration"]["holding_count"] == 2
    assert body["totals"]["concentration"]["priced_holding_count"] == 2
    assert "average cost" in body["valuation_note"].lower()


def test_edit_and_delete_holding(api_client: TestClient, db_session: Session) -> None:
    user = _auth(api_client)
    created = api_client.post(
        "/api/v1/portfolio/holdings",
        json={"symbol": "MSFT", "quantity": "2", "average_cost": "300"},
    )
    holding_id = created.json()["holdings"][0]["id"]

    patched = api_client.patch(
        f"/api/v1/portfolio/holdings/{holding_id}",
        json={"quantity": "4", "average_cost": "310.5", "acquired_on": "2026-03-01"},
    )
    assert patched.status_code == 200
    holding = patched.json()["holdings"][0]
    assert Decimal(holding["quantity"]) == Decimal("4")
    assert Decimal(holding["average_cost"]) == Decimal("310.5")
    assert holding["acquired_on"] == "2026-03-01"

    deleted = api_client.delete(f"/api/v1/portfolio/holdings/{holding_id}")
    assert deleted.status_code == 200
    assert deleted.json()["holdings"] == []

    count = db_session.scalar(
        select(func.count())
        .select_from(Holding)
        .join(Portfolio)
        .where(Portfolio.user_id == user["id"])
    )
    assert count == 0

    # Instrument must still exist.
    instrument = db_session.execute(
        select(Instrument).where(Instrument.symbol == "MSFT")
    ).scalar_one()
    assert instrument is not None


def test_persistence_after_reload(api_client: TestClient) -> None:
    _auth(api_client)
    api_client.post(
        "/api/v1/portfolio/holdings",
        json={"symbol": "VTI", "quantity": "7"},
    )
    reloaded = api_client.get("/api/v1/portfolio")
    assert len(reloaded.json()["holdings"]) == 1
    assert reloaded.json()["holdings"][0]["instrument"]["symbol"] == "VTI"


# --- Validation / errors ---


def test_duplicate_holding_rejected(api_client: TestClient) -> None:
    _auth(api_client)
    first = api_client.post(
        "/api/v1/portfolio/holdings",
        json={"symbol": "AAPL", "quantity": "1"},
    )
    assert first.status_code == 201
    second = api_client.post(
        "/api/v1/portfolio/holdings",
        json={"symbol": "AAPL", "quantity": "2"},
    )
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "DUPLICATE_HOLDING"


def test_zero_and_negative_quantity_rejected(api_client: TestClient) -> None:
    _auth(api_client)
    zero = api_client.post(
        "/api/v1/portfolio/holdings",
        json={"symbol": "AAPL", "quantity": "0"},
    )
    assert zero.status_code == 400
    assert zero.json()["error"]["code"] == "INVALID_QUANTITY"

    negative = api_client.post(
        "/api/v1/portfolio/holdings",
        json={"symbol": "AAPL", "quantity": "-1"},
    )
    assert negative.status_code == 400
    assert negative.json()["error"]["code"] == "INVALID_QUANTITY"


def test_invalid_average_cost_rejected(api_client: TestClient) -> None:
    _auth(api_client)
    response = api_client.post(
        "/api/v1/portfolio/holdings",
        json={"symbol": "AAPL", "quantity": "1", "average_cost": "0"},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_AVERAGE_COST"


def test_unsupported_instrument_rejected(api_client: TestClient, db_session: Session) -> None:
    _auth(api_client)
    symbol = f"OPT{uuid4().hex[:6].upper()}"
    db_session.add(
        Instrument(
            symbol=symbol,
            name="Unsupported Option",
            instrument_type="OPTION",
            currency="USD",
            is_active=True,
        )
    )
    db_session.flush()
    response = api_client.post(
        "/api/v1/portfolio/holdings",
        json={"symbol": symbol, "quantity": "1"},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "UNSUPPORTED_INSTRUMENT"


def test_unknown_instrument_rejected(api_client: TestClient) -> None:
    _auth(api_client)
    response = api_client.post(
        "/api/v1/portfolio/holdings",
        json={"symbol": "NOSUCH", "quantity": "1"},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_IN_UNIVERSE"


def test_add_by_instrument_id(api_client: TestClient, db_session: Session) -> None:
    _auth(api_client)
    instrument = db_session.execute(
        select(Instrument).where(Instrument.symbol == "SPY")
    ).scalar_one()
    response = api_client.post(
        "/api/v1/portfolio/holdings",
        json={"instrument_id": str(instrument.id), "quantity": "1"},
    )
    assert response.status_code == 201
    assert response.json()["holdings"][0]["instrument"]["symbol"] == "SPY"


# --- Missing quote / provider ---


def test_missing_quote_handled(api_client: TestClient) -> None:
    _auth(api_client)
    api_client.post(
        "/api/v1/portfolio/holdings",
        json={"symbol": "AAPL", "quantity": "1"},
    )
    response = api_client.post(
        "/api/v1/portfolio/holdings",
        json={"symbol": "ZZNQ", "quantity": "10"},
    )
    assert response.status_code == 201
    by_symbol = {h["instrument"]["symbol"]: h for h in response.json()["holdings"]}
    assert by_symbol["ZZNQ"]["pricing_status"] == "MISSING_PRICE"
    assert by_symbol["ZZNQ"]["market_value"] is None
    assert by_symbol["ZZNQ"]["weight"] is None
    assert by_symbol["ZZNQ"]["price"] is None
    assert Decimal(by_symbol["AAPL"]["weight"]) == Decimal("1")
    assert response.json()["totals"]["concentration"]["priced_holding_count"] == 1
    assert response.json()["totals"]["concentration"]["holding_count"] == 2


def test_provider_failure_preserves_holdings(api_client: TestClient) -> None:
    _auth(api_client)
    api_client.post(
        "/api/v1/portfolio/holdings",
        json={"symbol": "AAPL", "quantity": "3", "average_cost": "100"},
    )
    provider = get_fixture_provider_for_tests()
    provider.set_fail_closed(True)
    try:
        response = api_client.get("/api/v1/portfolio")
    finally:
        provider.set_fail_closed(False)

    assert response.status_code == 200
    body = response.json()
    assert len(body["holdings"]) == 1
    holding = body["holdings"][0]
    assert Decimal(holding["quantity"]) == Decimal("3")
    assert Decimal(holding["average_cost"]) == Decimal("100")
    assert holding["pricing_status"] == "MISSING_PRICE"
    assert holding["pricing_reason"] == "PROVIDER_UNAVAILABLE"
    assert holding["market_value"] is None


# --- Ownership isolation ---


def test_cross_user_isolation(api_client: TestClient) -> None:
    _auth(api_client, email="owner-a@example.com")
    created = api_client.post(
        "/api/v1/portfolio/holdings",
        json={"symbol": "AAPL", "quantity": "1"},
    )
    holding_id = created.json()["holdings"][0]["id"]

    _as_user_b(api_client, email="owner-b@example.com")
    empty = api_client.get("/api/v1/portfolio")
    assert empty.json()["holdings"] == []

    patched = api_client.patch(
        f"/api/v1/portfolio/holdings/{holding_id}",
        json={"quantity": "99", "average_cost": None, "acquired_on": None},
    )
    assert patched.status_code == 404
    assert patched.json()["error"]["code"] == "HOLDING_NOT_FOUND"

    deleted = api_client.delete(f"/api/v1/portfolio/holdings/{holding_id}")
    assert deleted.status_code == 404
    assert deleted.json()["error"]["code"] == "HOLDING_NOT_FOUND"

    # Original owner's holding intact — switch cookies back by re-login.
    api_client.cookies.clear()
    login = api_client.post(
        "/api/v1/auth/login",
        json={"email": "owner-a@example.com", "password": "correct-horse-1"},
    )
    assert login.status_code == 200
    listed = api_client.get("/api/v1/portfolio")
    assert len(listed.json()["holdings"]) == 1
    assert Decimal(listed.json()["holdings"][0]["quantity"]) == Decimal("1")
