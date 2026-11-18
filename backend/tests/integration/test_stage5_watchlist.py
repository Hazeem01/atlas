"""Stage 5 watchlist API, ownership, and persistence integration tests."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from uuid import uuid4

import pytest
from atlas.api.deps import get_db, get_fixture_provider_for_tests
from atlas.config import clear_settings_cache, get_settings
from atlas.infrastructure.db import reset_engine
from atlas.infrastructure.identity.rate_limit import reset_all_rate_limiters
from atlas.infrastructure.instruments import seed_fixture_instruments
from atlas.infrastructure.persistence.models import Instrument, User, WatchlistItem
from atlas.main import create_app
from atlas.modules.instruments.domain import INSTRUMENT_TYPE_EQUITY
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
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


def _register_second_user(
    client: TestClient,
    *,
    email: str,
) -> dict[str, Any]:
    """Register a second user on a shared client by swapping the session cookie."""
    prior = client.cookies.get(COOKIE)
    assert prior is not None
    client.cookies.clear()
    user = _auth(client, email=email)
    # Leave client authenticated as the second user.
    assert client.cookies.get(COOKIE) != prior
    return user


# --- API happy path ---


def test_get_watchlist_empty(api_client: TestClient) -> None:
    _auth(api_client)
    response = api_client.get("/api/v1/watchlist")
    assert response.status_code == 200
    assert response.json() == {"items": []}


def test_post_and_get_watchlist(api_client: TestClient, db_session: Session) -> None:
    user = _auth(api_client)
    add = api_client.post("/api/v1/watchlist/items", json={"symbol": "AAPL"})
    assert add.status_code == 201
    body = add.json()
    assert body["symbol"] == "AAPL"
    assert body["instrument_type"] == "EQUITY"
    assert body["quote"]["availability"] in {"AVAILABLE", "STALE"}
    assert body["quote"]["price"] is not None
    assert body["quote"]["as_of"]

    listed = api_client.get("/api/v1/watchlist")
    assert listed.status_code == 200
    items = listed.json()["items"]
    assert len(items) == 1
    assert items[0]["symbol"] == "AAPL"

    count = db_session.scalar(
        select(func.count()).select_from(WatchlistItem).where(WatchlistItem.user_id == user["id"])
    )
    assert count == 1


def test_post_by_instrument_id(api_client: TestClient, db_session: Session) -> None:
    _auth(api_client)
    instrument = db_session.execute(
        select(Instrument).where(Instrument.symbol == "SPY")
    ).scalar_one()
    add = api_client.post(
        "/api/v1/watchlist/items",
        json={"instrument_id": str(instrument.id)},
    )
    assert add.status_code == 201
    assert add.json()["symbol"] == "SPY"
    assert add.json()["instrument_type"] == "ETF"


def test_delete_watchlist_item(api_client: TestClient) -> None:
    _auth(api_client)
    api_client.post("/api/v1/watchlist/items", json={"symbol": "MSFT"})
    deleted = api_client.delete("/api/v1/watchlist/items/MSFT")
    assert deleted.status_code == 204
    listed = api_client.get("/api/v1/watchlist")
    assert listed.json()["items"] == []


def test_duplicate_post(api_client: TestClient) -> None:
    _auth(api_client)
    first = api_client.post("/api/v1/watchlist/items", json={"symbol": "VTI"})
    assert first.status_code == 201
    second = api_client.post("/api/v1/watchlist/items", json={"symbol": "VTI"})
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "ALREADY_ON_WATCHLIST"
    listed = api_client.get("/api/v1/watchlist")
    assert len(listed.json()["items"]) == 1


def test_unsupported_instrument_response(api_client: TestClient, db_session: Session) -> None:
    _auth(api_client)
    db_session.add(
        Instrument(
            symbol="OPTX",
            name="Unsupported Option",
            instrument_type="OPTION",
            currency="USD",
            is_active=True,
        )
    )
    db_session.flush()
    response = api_client.post("/api/v1/watchlist/items", json={"symbol": "OPTX"})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "UNSUPPORTED_INSTRUMENT"


def test_unknown_instrument_response(api_client: TestClient) -> None:
    _auth(api_client)
    response = api_client.post("/api/v1/watchlist/items", json={"symbol": "NOSUCH"})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_IN_UNIVERSE"


def test_missing_quote_state(api_client: TestClient) -> None:
    _auth(api_client)
    add = api_client.post("/api/v1/watchlist/items", json={"symbol": "ZZNQ"})
    assert add.status_code == 201
    assert add.json()["quote"]["availability"] == "MISSING"
    assert add.json()["quote"]["price"] is None

    listed = api_client.get("/api/v1/watchlist")
    item = listed.json()["items"][0]
    assert item["symbol"] == "ZZNQ"
    assert item["quote"]["availability"] == "MISSING"
    assert item["quote"]["price"] is None


def test_stale_quote_surfaced(api_client: TestClient) -> None:
    _auth(api_client)
    add = api_client.post("/api/v1/watchlist/items", json={"symbol": "ZZST"})
    assert add.status_code == 201
    quote = add.json()["quote"]
    assert quote["availability"] == "STALE"
    assert quote["stale"] is True
    assert quote["as_of"]
    assert quote["price"] is not None


# --- Ownership / security ---


def test_unauthenticated_rejected(api_client: TestClient) -> None:
    assert api_client.get("/api/v1/watchlist").status_code == 401
    assert api_client.post("/api/v1/watchlist/items", json={"symbol": "AAPL"}).status_code == 401
    assert api_client.delete("/api/v1/watchlist/items/AAPL").status_code == 401


def test_user_a_cannot_see_user_b_watchlist(api_client: TestClient) -> None:
    _auth(api_client, email="owner-a@example.com")
    api_client.post("/api/v1/watchlist/items", json={"symbol": "AAPL"})

    _register_second_user(api_client, email="owner-b@example.com")
    listed = api_client.get("/api/v1/watchlist")
    assert listed.status_code == 200
    assert listed.json()["items"] == []


def test_user_a_cannot_delete_user_b_item(
    api_client: TestClient,
    db_session: Session,
) -> None:
    user_a = _auth(api_client, email="del-a@example.com")
    added = api_client.post("/api/v1/watchlist/items", json={"symbol": "MSFT"})
    assert added.status_code == 201

    _register_second_user(api_client, email="del-b@example.com")
    deleted = api_client.delete("/api/v1/watchlist/items/MSFT")
    assert deleted.status_code == 404
    assert deleted.json()["error"]["code"] == "WATCHLIST_ITEM_NOT_FOUND"

    count = db_session.scalar(
        select(func.count()).select_from(WatchlistItem).where(WatchlistItem.user_id == user_a["id"])
    )
    assert count == 1


def test_client_supplied_user_id_ignored(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """POST body must not accept a user_id field (extra=forbid)."""
    actor = _auth(api_client, email=f"no-spoof-{uuid4().hex[:8]}@example.com")
    other = User(email=f"spoof-target-{uuid4().hex[:8]}@example.com")
    db_session.add(other)
    db_session.flush()

    response = api_client.post(
        "/api/v1/watchlist/items",
        json={"symbol": "AAPL", "user_id": str(other.id)},
    )
    # Stage 11: unexpected ownership fields are rejected, not silently ignored.
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION"

    ok = api_client.post("/api/v1/watchlist/items", json={"symbol": "AAPL"})
    assert ok.status_code == 201
    # Scoped to the acting user: other users may legitimately watch AAPL too.
    item = db_session.execute(
        select(WatchlistItem).where(
            WatchlistItem.instrument_id == ok.json()["instrument_id"],
            WatchlistItem.user_id == actor["id"],
        )
    ).scalar_one()
    assert item.user_id != other.id


# --- Persistence ---


def test_watchlist_persists_across_requests(api_client: TestClient) -> None:
    _auth(api_client)
    api_client.post("/api/v1/watchlist/items", json={"symbol": "AAPL"})
    api_client.post("/api/v1/watchlist/items", json={"symbol": "SPY"})
    first = api_client.get("/api/v1/watchlist")
    second = api_client.get("/api/v1/watchlist")
    assert {i["symbol"] for i in first.json()["items"]} == {"AAPL", "SPY"}
    assert {i["symbol"] for i in second.json()["items"]} == {"AAPL", "SPY"}


def test_unique_constraint_prevents_duplicates(
    api_client: TestClient,
    db_session: Session,
) -> None:
    user = _auth(api_client)
    api_client.post("/api/v1/watchlist/items", json={"symbol": "AAPL"})
    instrument = db_session.execute(
        select(Instrument).where(Instrument.symbol == "AAPL")
    ).scalar_one()
    db_session.add(WatchlistItem(user_id=user["id"], instrument_id=instrument.id))
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_instrument_delete_restricted_while_watched(
    api_client: TestClient,
    db_session: Session,
) -> None:
    _auth(api_client)
    api_client.post("/api/v1/watchlist/items", json={"symbol": "AAPL"})
    instrument = db_session.execute(
        select(Instrument).where(Instrument.symbol == "AAPL")
    ).scalar_one()
    assert instrument.instrument_type == INSTRUMENT_TYPE_EQUITY

    def watching_count() -> int:
        return db_session.execute(
            select(func.count())
            .select_from(WatchlistItem)
            .where(WatchlistItem.instrument_id == instrument.id)
        ).scalar_one()

    before = watching_count()
    assert before >= 1

    # Instrument delete is RESTRICT while watchlist rows reference it.
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.delete(instrument)
        db_session.flush()

    still = watching_count()
    assert still == before


def test_deleting_user_cascades_watchlist(
    api_client: TestClient,
    db_session: Session,
) -> None:
    user_payload = _auth(api_client, email="cascade-wl@example.com")
    api_client.post("/api/v1/watchlist/items", json={"symbol": "AAPL"})
    user = db_session.get(User, user_payload["id"])
    assert user is not None
    db_session.delete(user)
    db_session.flush()
    remaining = db_session.scalar(
        select(func.count())
        .select_from(WatchlistItem)
        .where(WatchlistItem.user_id == user_payload["id"])
    )
    assert remaining == 0


def test_validation_requires_identifier(api_client: TestClient) -> None:
    _auth(api_client)
    both = api_client.post(
        "/api/v1/watchlist/items",
        json={"symbol": "AAPL", "instrument_id": str(uuid4())},
    )
    assert both.status_code == 400
    assert both.json()["error"]["code"] == "VALIDATION"
    neither = api_client.post("/api/v1/watchlist/items", json={})
    assert neither.status_code == 400
