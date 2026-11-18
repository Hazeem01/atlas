"""Seed fixture instruments into the configured database.

Usage (from backend/):
  python -m atlas.scripts.seed_instruments

This populates the Stage 4 development/test universe only.
D4 (production universe cutoff) remains open.
"""

from __future__ import annotations

from sqlalchemy.orm import sessionmaker

from atlas.config import get_settings
from atlas.infrastructure.db import get_engine
from atlas.infrastructure.instruments import seed_fixture_instruments


def main() -> None:
    settings = get_settings()
    engine = get_engine(settings)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    session = factory()
    try:
        seeded = seed_fixture_instruments(session)
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
    print(f"Seeded {len(seeded)} fixture instruments (development/test only).")
    for record in seeded:
        print(f"  {record.symbol:6} {record.instrument_type:6} {record.name}")


if __name__ == "__main__":
    main()
