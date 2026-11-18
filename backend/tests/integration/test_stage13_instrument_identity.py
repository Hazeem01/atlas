"""Stage 13 pre-implementation remediation — instrument identity integrity (PF-02).

Proves the silent-split behaviour cannot occur through the ingestion path: a
ticker rename must never create a second Atlas instrument that divides holdings,
watchlist entries, notes, quotes, price history, research artifacts or Evidence
across two UUIDs.

D18 invariants asserted here:
- the Atlas UUID is canonical and is never re-issued for a known symbol;
- the symbol is a lookup key, not identity;
- a provider identifier never becomes Atlas identity.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from atlas.infrastructure.instruments import SqlAlchemyInstrumentRepository
from atlas.infrastructure.instruments.seed import seed_fixture_instruments
from atlas.infrastructure.market_data import SqlAlchemyMarketDataStore
from atlas.infrastructure.persistence.models import Instrument
from atlas.modules.instruments.domain import (
    INSTRUMENT_TYPE_EQUITY,
    InstrumentIdentityConflictError,
    InstrumentIdentityUnresolvedError,
    InstrumentIngestionRecord,
)
from atlas.modules.market_data.domain.models import Quote
from atlas.shared.currency import USD
from atlas.shared.time import utc_now
from sqlalchemy import select
from sqlalchemy.orm import Session


def _ingestion(symbol: str, *, name: str | None = None, canonical_id: object = None):
    return InstrumentIngestionRecord(
        symbol=symbol,
        name=name or f"{symbol} Test Instrument",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
        exchange="NASDAQ",
        currency=USD,
        is_active=True,
        canonical_id=canonical_id,  # type: ignore[arg-type]
    )


def _unique_symbol(prefix: str = "ZID") -> str:
    return f"{prefix}{uuid4().hex[:5].upper()}"


def _count_rows(session: Session, *symbols: str) -> int:
    stmt = select(Instrument).where(Instrument.symbol.in_(symbols))
    return len(session.execute(stmt).scalars().all())


def test_known_symbol_updates_in_place_and_keeps_canonical_uuid(db_session: Session) -> None:
    repo = SqlAlchemyInstrumentRepository(db_session)
    symbol = _unique_symbol()
    created = repo.upsert_ingested(_ingestion(symbol), allow_create=True)

    updated = repo.upsert_ingested(
        _ingestion(symbol, name="Renamed Company Inc."), allow_create=True
    )

    assert updated.id == created.id
    assert updated.name == "Renamed Company Inc."
    assert _count_rows(db_session, symbol) == 1


def test_unknown_symbol_without_canonical_id_is_quarantined(db_session: Session) -> None:
    repo = SqlAlchemyInstrumentRepository(db_session)
    symbol = _unique_symbol()

    with pytest.raises(InstrumentIdentityUnresolvedError) as excinfo:
        repo.upsert_ingested(_ingestion(symbol))

    assert "rename" in str(excinfo.value)
    assert _count_rows(db_session, symbol) == 0


def test_ticker_rename_without_canonical_id_cannot_split_identity(db_session: Session) -> None:
    """The pre-flight hazard: a renamed ticker arriving as a bare symbol."""
    repo = SqlAlchemyInstrumentRepository(db_session)
    old_symbol = _unique_symbol("ZOLD")
    new_symbol = _unique_symbol("ZNEW")
    original = repo.upsert_ingested(_ingestion(old_symbol), allow_create=True)

    with pytest.raises(InstrumentIdentityUnresolvedError):
        repo.upsert_ingested(_ingestion(new_symbol, name="Renamed Corp"))

    # No second instrument, and the original identity is untouched.
    assert _count_rows(db_session, old_symbol, new_symbol) == 1
    assert repo.get_by_symbol(old_symbol) is not None
    assert repo.get_by_symbol(new_symbol) is None
    assert repo.get_by_id(original.id) is not None


def test_authorised_rename_moves_the_symbol_and_preserves_dependent_rows(
    db_session: Session,
) -> None:
    repo = SqlAlchemyInstrumentRepository(db_session)
    store = SqlAlchemyMarketDataStore(db_session)
    old_symbol = _unique_symbol("ZOLD")
    new_symbol = _unique_symbol("ZNEW")
    original = repo.upsert_ingested(_ingestion(old_symbol), allow_create=True)

    now = utc_now()
    store.append_quote(
        Quote(
            instrument_id=original.id,
            symbol=old_symbol,
            price=Decimal("12.34"),
            currency=USD,
            as_of=now - timedelta(minutes=15),
            observed_at=now,
            source="fixture-dev",
            is_delayed=True,
            cadence="DELAYED",
            availability="AVAILABLE",
        )
    )

    renamed = repo.upsert_ingested(
        _ingestion(new_symbol, name="Renamed Corp", canonical_id=original.id),
        allow_create=False,
    )

    assert renamed.id == original.id
    assert renamed.symbol == new_symbol
    assert _count_rows(db_session, old_symbol, new_symbol) == 1
    # Market history stays attached to the canonical UUID, not to the ticker.
    assert store.latest_quote(original.id) is not None


def test_rename_onto_an_occupied_symbol_fails_closed(db_session: Session) -> None:
    repo = SqlAlchemyInstrumentRepository(db_session)
    first = repo.upsert_ingested(_ingestion(_unique_symbol("ZAAA")), allow_create=True)
    occupied = _unique_symbol("ZBBB")
    repo.upsert_ingested(_ingestion(occupied), allow_create=True)

    with pytest.raises(InstrumentIdentityConflictError):
        repo.upsert_ingested(
            _ingestion(occupied, canonical_id=first.id),
            allow_create=True,
        )

    assert repo.get_by_id(first.id) is not None
    assert repo.get_by_symbol(occupied) is not None
    assert repo.get_by_symbol(occupied).id != first.id  # type: ignore[union-attr]


def test_unknown_canonical_id_for_an_owned_symbol_is_rejected(db_session: Session) -> None:
    """A provider-supplied identifier must never become Atlas identity."""
    repo = SqlAlchemyInstrumentRepository(db_session)
    symbol = _unique_symbol()
    original = repo.upsert_ingested(_ingestion(symbol), allow_create=True)

    with pytest.raises(InstrumentIdentityConflictError):
        repo.upsert_ingested(
            _ingestion(symbol, canonical_id=uuid4()),
            allow_create=True,
        )

    assert _count_rows(db_session, symbol) == 1
    assert repo.get_by_symbol(symbol).id == original.id  # type: ignore[union-attr]


def test_upsert_resolves_identity_by_uuid_not_symbol(db_session: Session) -> None:
    from atlas.modules.instruments.domain import InstrumentRecord

    repo = SqlAlchemyInstrumentRepository(db_session)
    symbol = _unique_symbol()
    created = repo.upsert_ingested(_ingestion(symbol), allow_create=True)

    with pytest.raises(InstrumentIdentityConflictError):
        repo.upsert(
            InstrumentRecord(
                id=uuid4(),
                symbol=symbol,
                name="Impostor",
                instrument_type=INSTRUMENT_TYPE_EQUITY,
                exchange="NASDAQ",
                currency=USD,
                is_active=True,
            )
        )

    assert _count_rows(db_session, symbol) == 1
    assert repo.get_by_symbol(symbol).id == created.id  # type: ignore[union-attr]


def test_seed_is_idempotent_on_a_non_empty_database(db_session: Session) -> None:
    first = seed_fixture_instruments(db_session)
    ids_first = {record.symbol: record.id for record in first}

    second = seed_fixture_instruments(db_session)
    ids_second = {record.symbol: record.id for record in second}

    assert ids_first == ids_second
    for symbol in ids_first:
        assert _count_rows(db_session, symbol) == 1
