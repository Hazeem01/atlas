"""Seed the development/test fixture instrument universe into PostgreSQL.

D4 (universe cutoff) remains open — this seed is a temporary engineering
universe for Stage 4, not a product decision on coverage.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from atlas.infrastructure.instruments.sqlalchemy_repository import (
    SqlAlchemyInstrumentRepository,
)
from atlas.infrastructure.market_data.fixture_universe import FIXTURE_INSTRUMENTS
from atlas.modules.instruments.domain.models import (
    InstrumentIngestionRecord,
    InstrumentRecord,
)


def seed_fixture_instruments(session: Session) -> list[InstrumentRecord]:
    """Upsert fixture EQUITY/ETF instruments. Idempotent.

    Goes through the ingestion contract, so re-seeding updates existing rows in
    place and never re-issues a canonical UUID for a symbol Atlas already owns.
    """
    repo = SqlAlchemyInstrumentRepository(session)
    seeded: list[InstrumentRecord] = []
    for item in FIXTURE_INSTRUMENTS:
        record = InstrumentIngestionRecord(
            symbol=item.symbol,
            name=item.name,
            instrument_type=item.instrument_type,
            exchange=item.exchange,
            currency=item.currency,
            is_active=True,
            profile={"fixture": True, "not_production": True},
        )
        seeded.append(repo.upsert_ingested(record, allow_create=True))
    return seeded
