"""Stage 13 pre-implementation remediation — quote persistence and labelling.

Confirms the existing schema can safely store repeated delayed observations from
the same source (so no migration is required for the remediation), that the
batch cache read works against PostgreSQL, and that the non-production label is
driven by provider metadata on the API surface.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest
from atlas.infrastructure.instruments.seed import seed_fixture_instruments
from atlas.infrastructure.market_data import SqlAlchemyMarketDataStore
from atlas.modules.market_data.domain.models import (
    NON_PRODUCTION_MARKET_DATA_NOTICE,
    Quote,
)
from atlas.shared.currency import USD
from atlas.shared.time import utc_now
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.integration.security_helpers import make_api_client, register_user


@pytest.fixture
def api_client(db_session: Session):
    yield from make_api_client(db_session)


def _quote(instrument_id: object, symbol: str, *, price: str, minutes_ago: int) -> Quote:
    now = utc_now()
    return Quote(
        instrument_id=instrument_id,  # type: ignore[arg-type]
        symbol=symbol,
        price=Decimal(price),
        currency=USD,
        as_of=now - timedelta(minutes=15 + minutes_ago),
        observed_at=now - timedelta(minutes=minutes_ago),
        source="fixture-dev",
        is_delayed=True,
        cadence="DELAYED",
        availability="AVAILABLE",
    )


def test_repeated_delayed_observations_from_one_source_coexist(db_session: Session) -> None:
    instruments = seed_fixture_instruments(db_session)
    target = next(i for i in instruments if i.symbol == "AAPL")
    store = SqlAlchemyMarketDataStore(db_session)

    store.append_quote(_quote(target.id, target.symbol, price="190.25", minutes_ago=20))
    store.append_quote(_quote(target.id, target.symbol, price="190.50", minutes_ago=10))
    store.append_quote(_quote(target.id, target.symbol, price="190.75", minutes_ago=0))

    latest = store.latest_quote(target.id)
    assert latest is not None
    assert latest.price == Decimal("190.75")


def test_append_quote_returns_provenance_the_columns_cannot_hold(db_session: Session) -> None:
    instruments = seed_fixture_instruments(db_session)
    target = next(i for i in instruments if i.symbol == "MSFT")
    store = SqlAlchemyMarketDataStore(db_session)
    now = utc_now()
    quote = Quote(
        instrument_id=target.id,
        symbol=target.symbol,
        price=Decimal("420.50"),
        currency=USD,
        as_of=now - timedelta(hours=12),
        observed_at=now,
        source="fixture-dev",
        is_delayed=False,
        cadence="EOD",
        availability="AVAILABLE",
        provider_native_as_of=now - timedelta(hours=12, minutes=1),
        provider_metadata={"label": "development_test_fixture"},
    )

    stored = store.append_quote(quote)

    assert stored.cadence == "EOD"
    assert stored.provider_native_as_of == quote.provider_native_as_of
    assert stored.provider_metadata == quote.provider_metadata
    # Read back from columns alone, cadence is derived and metadata is absent —
    # the documented limitation that a future migration would remove.
    reloaded = store.latest_quote(target.id)
    assert reloaded is not None
    assert reloaded.cadence == "EOD"
    assert reloaded.provider_metadata is None


def test_latest_quotes_batches_and_honours_ttl(db_session: Session) -> None:
    instruments = seed_fixture_instruments(db_session)
    first = next(i for i in instruments if i.symbol == "AAPL")
    second = next(i for i in instruments if i.symbol == "SPY")
    store = SqlAlchemyMarketDataStore(db_session)

    store.append_quote(_quote(first.id, first.symbol, price="1.00", minutes_ago=0))
    store.append_quote(_quote(second.id, second.symbol, price="2.00", minutes_ago=45))

    fresh = store.latest_quotes([first.id, second.id], max_age=timedelta(minutes=5))
    assert set(fresh) == {first.id}

    both = store.latest_quotes([first.id, second.id], max_age=timedelta(hours=2))
    assert set(both) == {first.id, second.id}

    assert store.latest_quotes([]) == {}


def test_instrument_detail_labels_non_production_provider(api_client: TestClient) -> None:
    register_user(api_client, email="stage13-label@example.com")
    response = api_client.get("/api/v1/instruments/AAPL")
    assert response.status_code == 200
    provider = response.json()["market_data_provider"]

    assert provider["is_production"] is False
    assert provider["non_production_notice"] == NON_PRODUCTION_MARKET_DATA_NOTICE
    # The provider name is metadata, not a UI trigger, and no secret is exposed.
    assert "api_key" not in str(response.json()).lower()
