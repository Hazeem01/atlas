"""Insert helpers for Research Foundation persistence tests."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

from atlas.infrastructure.persistence.models import (
    Evidence,
    Holding,
    Instrument,
    Note,
    Portfolio,
    ResearchArtifact,
    User,
    WatchlistItem,
)
from atlas.modules.research.domain import ARTIFACT_STATUS_PENDING
from atlas.shared import HORIZON_SHORT, USD
from sqlalchemy.orm import Session


def create_user(session: Session, email: str | None = None) -> User:
    user = User(email=email or f"user-{uuid4().hex[:12]}@example.com")
    session.add(user)
    session.flush()
    return user


def create_instrument(
    session: Session,
    *,
    symbol: str,
    instrument_type: str,
    name: str | None = None,
    exchange: str | None = "NYSE",
) -> Instrument:
    instrument = Instrument(
        symbol=symbol.upper(),
        name=name or symbol.upper(),
        instrument_type=instrument_type,
        exchange=exchange,
        currency=USD,
        is_active=True,
    )
    session.add(instrument)
    session.flush()
    return instrument


def create_portfolio(session: Session, user: User) -> Portfolio:
    portfolio = Portfolio(user_id=user.id, base_currency=USD)
    session.add(portfolio)
    session.flush()
    return portfolio


def create_holding(
    session: Session,
    portfolio: Portfolio,
    instrument: Instrument,
    *,
    quantity: Decimal = Decimal("10"),
    average_cost: Decimal | None = Decimal("100.50"),
    acquired_on: date | None = date(2026, 1, 15),
) -> Holding:
    holding = Holding(
        portfolio_id=portfolio.id,
        instrument_id=instrument.id,
        quantity=quantity,
        average_cost=average_cost,
        acquired_on=acquired_on,
    )
    session.add(holding)
    session.flush()
    return holding


def create_watchlist_item(session: Session, user: User, instrument: Instrument) -> WatchlistItem:
    item = WatchlistItem(user_id=user.id, instrument_id=instrument.id)
    session.add(item)
    session.flush()
    return item


def create_note(session: Session, user: User, instrument: Instrument, body: str = "thesis") -> Note:
    note = Note(user_id=user.id, instrument_id=instrument.id, body=body)
    session.add(note)
    session.flush()
    return note


def create_artifact(
    session: Session,
    instrument: Instrument,
    *,
    user: User | None = None,
    horizon: str = HORIZON_SHORT,
    status: str = ARTIFACT_STATUS_PENDING,
) -> ResearchArtifact:
    artifact = ResearchArtifact(
        instrument_id=instrument.id,
        horizon=horizon,
        status=status,
        user_id=user.id if user is not None else None,
    )
    session.add(artifact)
    session.flush()
    return artifact


def create_evidence(
    session: Session,
    *,
    source: str = "SEC 10-K",
    source_type: str = "FILING",
    claim_excerpt: str = "Revenue grew year over year.",
    instrument: Instrument | None = None,
    horizon: str | None = HORIZON_SHORT,
    artifact: ResearchArtifact | None = None,
    model_version: str | None = "test-model-1",
    prompt_version: str | None = "research-v0.1",
    source_url: str | None = "https://example.com/10k",
) -> Evidence:
    now = datetime.now(UTC)
    evidence = Evidence(
        source=source,
        source_type=source_type,
        source_url=source_url,
        source_published_at=now,
        captured_at=now,
        instrument_id=instrument.id if instrument is not None else None,
        horizon=horizon,
        claim_excerpt=claim_excerpt,
        generated_artifact_id=artifact.id if artifact is not None else None,
        model_version=model_version,
        prompt_version=prompt_version,
        integrity_hash="abc123",
    )
    session.add(evidence)
    session.flush()
    return evidence
