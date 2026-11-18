"""SQLAlchemy InstrumentRepository (Stage 2 instruments.instruments)."""

from __future__ import annotations

from uuid import UUID, uuid4

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from atlas.infrastructure.persistence.models import Instrument
from atlas.modules.instruments.domain.errors import (
    InstrumentIdentityConflictError,
    InstrumentIdentityUnresolvedError,
)
from atlas.modules.instruments.domain.instrument_type import require_enabled_instrument_type
from atlas.modules.instruments.domain.models import (
    InstrumentIngestionRecord,
    InstrumentRecord,
)
from atlas.shared.time import utc_now


def _to_record(row: Instrument) -> InstrumentRecord:
    return InstrumentRecord(
        id=row.id,
        symbol=row.symbol,
        name=row.name,
        instrument_type=row.instrument_type,
        exchange=row.exchange,
        currency=row.currency,
        is_active=row.is_active,
        profile=row.profile_json,
    )


class SqlAlchemyInstrumentRepository:
    """Canonical instrument identity store. Vendor ids are never the PK."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, instrument_id: UUID) -> InstrumentRecord | None:
        row = self._session.get(Instrument, instrument_id)
        return _to_record(row) if row is not None else None

    def get_by_symbol(self, symbol: str) -> InstrumentRecord | None:
        key = symbol.strip().upper()
        row = self._session.execute(
            select(Instrument).where(Instrument.symbol == key)
        ).scalar_one_or_none()
        return _to_record(row) if row is not None else None

    def search(self, query: str, *, limit: int = 25) -> list[InstrumentRecord]:
        needle = query.strip()
        if not needle:
            return []
        pattern = f"%{needle}%"
        stmt = (
            select(Instrument)
            .where(
                Instrument.is_active.is_(True),
                or_(
                    Instrument.symbol.startswith(needle.upper()),
                    Instrument.name.ilike(pattern),
                ),
            )
            .order_by(Instrument.symbol)
            .limit(limit)
        )
        rows = self._session.execute(stmt).scalars().all()
        return [_to_record(row) for row in rows]

    def upsert(self, record: InstrumentRecord) -> InstrumentRecord:
        """Insert or update, resolving identity by canonical id first.

        Resolving by symbol first (the previous behaviour) meant a renamed ticker
        created a second UUID and split every instrument-scoped table. Identity
        now comes from ``record.id``; the symbol is only a lookup key.
        """
        return self.upsert_ingested(
            InstrumentIngestionRecord(
                symbol=record.symbol,
                name=record.name,
                instrument_type=record.instrument_type,
                exchange=record.exchange,
                currency=record.currency,
                is_active=record.is_active,
                profile=record.profile,
                canonical_id=record.id,
            ),
            allow_create=True,
        )

    def upsert_ingested(
        self,
        record: InstrumentIngestionRecord,
        *,
        allow_create: bool = False,
    ) -> InstrumentRecord:
        require_enabled_instrument_type(record.instrument_type)
        symbol = record.symbol.strip().upper()
        if not symbol:
            raise InstrumentIdentityUnresolvedError(record.symbol, "empty symbol")

        owner_of_symbol = self._session.execute(
            select(Instrument).where(Instrument.symbol == symbol)
        ).scalar_one_or_none()

        target: Instrument | None = None
        if record.canonical_id is not None:
            target = self._session.get(Instrument, record.canonical_id)
            if target is None:
                if owner_of_symbol is not None:
                    # A payload asserting an unknown UUID for a symbol Atlas
                    # already owns is exactly the silent-split case.
                    raise InstrumentIdentityConflictError(
                        symbol,
                        "supplied canonical id is unknown but the symbol is already owned",
                    )
                if not allow_create:
                    raise InstrumentIdentityUnresolvedError(
                        symbol,
                        "supplied canonical id does not exist",
                    )
        else:
            target = owner_of_symbol

        if target is None:
            if not allow_create:
                raise InstrumentIdentityUnresolvedError(
                    symbol,
                    "unknown symbol with no canonical id — cannot distinguish a new "
                    "listing from a ticker rename",
                )
            return self._insert(record, symbol)

        if target.symbol != symbol:
            if record.canonical_id is None:
                raise InstrumentIdentityConflictError(
                    symbol,
                    "ticker rename requires an explicit canonical id",
                )
            if owner_of_symbol is not None and owner_of_symbol.id != target.id:
                raise InstrumentIdentityConflictError(
                    symbol,
                    "target symbol already belongs to a different canonical id",
                )
            target.symbol = symbol
        elif owner_of_symbol is not None and owner_of_symbol.id != target.id:
            raise InstrumentIdentityConflictError(
                symbol,
                "symbol already belongs to a different canonical id",
            )

        target.name = record.name
        target.instrument_type = record.instrument_type
        target.exchange = record.exchange
        target.currency = record.currency
        target.is_active = record.is_active
        target.profile_json = record.profile
        target.updated_at = utc_now()
        self._session.flush()
        return _to_record(target)

    def _insert(self, record: InstrumentIngestionRecord, symbol: str) -> InstrumentRecord:
        row = Instrument(
            id=record.canonical_id or uuid4(),
            symbol=symbol,
            name=record.name,
            instrument_type=record.instrument_type,
            exchange=record.exchange,
            currency=record.currency,
            is_active=record.is_active,
            profile_json=record.profile,
        )
        self._session.add(row)
        self._session.flush()
        return _to_record(row)
