"""Populate a database with unrelated data (Stage 12.1 §6, State B).

Development tooling only. Creates *committed* rows owned by accounts that no
test knows about, so the acceptance suite must remain reliable in their
presence. Includes the exact shapes that previously broke the suite:

- a pending ``research.generate`` job that ``claim_next`` will pick up first;
- a READY artifact with linked Evidence;
- unrelated users, holdings, watchlist entries and notes.

    DATABASE_URL=... python3 -m scripts.populate_state_b
"""

from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from atlas.config import get_settings
from atlas.infrastructure.instruments import seed_fixture_instruments
from atlas.infrastructure.persistence.models import (
    Evidence,
    Instrument,
    Job,
    Note,
    Portfolio,
    Holding,
    ResearchArtifact,
    ResearchArtifactEvidence,
    User,
    WatchlistItem,
)
from atlas.shared.horizons import HORIZON_LONG, HORIZON_SHORT
from atlas.shared.time import utc_now

PREFIX = "stateb-"


def populate(session: Session) -> None:
    seed_fixture_instruments(session)
    aapl = session.execute(select(Instrument).where(Instrument.symbol == "AAPL")).scalar_one()
    spy = session.execute(select(Instrument).where(Instrument.symbol == "SPY")).scalar_one()
    now = utc_now()

    for index in range(3):
        user = User(email=f"{PREFIX}{index}-{uuid4().hex[:8]}@example.com")
        session.add(user)
        session.flush()

        portfolio = Portfolio(user_id=user.id, base_currency="USD")
        session.add(portfolio)
        session.flush()
        session.add(
            Holding(
                portfolio_id=portfolio.id,
                instrument_id=aapl.id if index % 2 == 0 else spy.id,
                quantity=Decimal("7"),
                average_cost=Decimal("123.45"),
            )
        )
        session.add(WatchlistItem(user_id=user.id, instrument_id=spy.id))
        session.add(
            Note(
                user_id=user.id,
                instrument_id=aapl.id,
                body=f"Unrelated State B note {index}",
            )
        )

        # A READY artifact with Evidence: exercises read paths and row counts.
        ready = ResearchArtifact(
            instrument_id=aapl.id,
            horizon=HORIZON_LONG,
            status="READY",
            body="Unrelated State B research body.",
            model_version="state-b",
            prompt_version="state-b",
            generated_at=now,
            user_id=user.id,
        )
        session.add(ready)
        session.flush()
        evidence = Evidence(
            source="State B corpus",
            source_type="VENDOR_FUNDAMENTAL",
            source_url="fixture://state-b/unrelated",
            # Ordered per NFR-13: published before capture.
            source_published_at=now,
            captured_at=now,
            instrument_id=aapl.id,
            horizon=HORIZON_LONG,
            claim_excerpt="Unrelated State B evidence claim.",
            generated_artifact_id=ready.id,
            model_version="state-b",
            prompt_version="state-b",
        )
        session.add(evidence)
        session.flush()
        session.add(
            ResearchArtifactEvidence(
                research_artifact_id=ready.id,
                evidence_id=evidence.id,
            )
        )

        # A pending artifact plus its queued job — the residue shape that broke
        # eight tests before Stage 12.1.
        pending = ResearchArtifact(
            instrument_id=spy.id,
            horizon=HORIZON_SHORT,
            status="PENDING",
            user_id=user.id,
        )
        session.add(pending)
        session.flush()
        session.add(
            Job(
                job_class="research.generate",
                payload={
                    "artifact_id": str(pending.id),
                    "instrument_id": str(spy.id),
                    "horizon": HORIZON_SHORT,
                    "user_id": str(user.id),
                    "symbol": "SPY",
                },
                status="PENDING",
                idempotency_key=f"research.generate:{pending.id}",
                available_at=now,
            )
        )

    session.commit()
    print("State B populated: 3 unrelated users with holdings, watchlist, notes,")
    print("READY artifacts + Evidence, and 3 PENDING research.generate jobs.")


def main() -> None:
    engine = create_engine(get_settings().database_url, future=True)
    with Session(engine) as session:
        populate(session)
    engine.dispose()


if __name__ == "__main__":
    main()
