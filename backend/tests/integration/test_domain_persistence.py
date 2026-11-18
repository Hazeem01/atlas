"""PostgreSQL behaviour for the Research Foundation schema."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from atlas.infrastructure.persistence.models import (
    AuthSession,
    Evidence,
    Holding,
    Instrument,
    Note,
    Portfolio,
    ResearchArtifact,
    ResearchArtifactEvidence,
    User,
    WatchlistItem,
)
from atlas.modules.research.domain import ARTIFACT_STATUS_PENDING, ARTIFACT_STATUS_READY
from atlas.shared import HORIZON_LONG, HORIZON_MEDIUM, HORIZON_SHORT
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from tests.integration.factories import (
    create_artifact,
    create_evidence,
    create_holding,
    create_instrument,
    create_note,
    create_portfolio,
    create_user,
    create_watchlist_item,
)


def test_user_creation(db_session: Session) -> None:
    user = create_user(db_session, email="alice@example.com")
    loaded = db_session.get(User, user.id)
    assert loaded is not None
    assert loaded.email == "alice@example.com"
    assert loaded.created_at.tzinfo is not None
    assert loaded.password_hash is None


def test_one_portfolio_per_user_constraint(db_session: Session) -> None:
    user = create_user(db_session)
    create_portfolio(db_session, user)
    db_session.add(Portfolio(user_id=user.id))
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_instrument_creation(db_session: Session) -> None:
    symbol = f"T{uuid4().hex[:7]}".upper()
    instrument = create_instrument(
        db_session,
        symbol=symbol,
        instrument_type="EQUITY",
        name="Test Equity Inc.",
    )
    loaded = db_session.get(Instrument, instrument.id)
    assert loaded is not None
    assert loaded.symbol == symbol
    assert loaded.instrument_type == "EQUITY"
    assert loaded.currency == "USD"


def test_equity_and_etf_instrument_types(db_session: Session) -> None:
    equity = create_instrument(
        db_session,
        symbol=f"E{uuid4().hex[:7]}".upper(),
        instrument_type="EQUITY",
    )
    etf = create_instrument(
        db_session,
        symbol=f"F{uuid4().hex[:7]}".upper(),
        instrument_type="ETF",
    )
    assert equity.instrument_type == "EQUITY"
    assert etf.instrument_type == "ETF"


@pytest.mark.parametrize("future_type,symbol", [("OPTION", "AAPL26C"), ("CRYPTO", "BTCUSD")])
def test_future_instrument_types_are_not_structurally_impossible(
    db_session: Session,
    future_type: str,
    symbol: str,
) -> None:
    """DB must accept additional classes; v0.1 rejection is application-layer."""
    instrument = create_instrument(db_session, symbol=symbol, instrument_type=future_type)
    loaded = db_session.get(Instrument, instrument.id)
    assert loaded is not None
    assert loaded.instrument_type == future_type


def test_holding_creation(db_session: Session) -> None:
    user = create_user(db_session)
    portfolio = create_portfolio(db_session, user)
    instrument = create_instrument(db_session, symbol="NVDA", instrument_type="EQUITY")
    holding = create_holding(
        db_session,
        portfolio,
        instrument,
        quantity=Decimal("15"),
        average_cost=Decimal("120.25"),
    )
    loaded = db_session.get(Holding, holding.id)
    assert loaded is not None
    assert loaded.quantity == Decimal("15")
    assert loaded.average_cost == Decimal("120.25")
    assert loaded.acquired_on is not None
    assert loaded.portfolio_id == portfolio.id
    assert loaded.instrument_id == instrument.id


@pytest.mark.parametrize("quantity", [Decimal("0"), Decimal("-1"), Decimal("-10")])
def test_invalid_non_positive_quantity_rejected(db_session: Session, quantity: Decimal) -> None:
    user = create_user(db_session)
    portfolio = create_portfolio(db_session, user)
    instrument = create_instrument(
        db_session,
        symbol=f"Q{uuid4().hex[:6]}",
        instrument_type="EQUITY",
    )
    db_session.add(
        Holding(
            portfolio_id=portfolio.id,
            instrument_id=instrument.id,
            quantity=quantity,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_long_only_semantics(db_session: Session) -> None:
    user = create_user(db_session)
    portfolio = create_portfolio(db_session, user)
    instrument = create_instrument(db_session, symbol="LONG1", instrument_type="EQUITY")
    holding = create_holding(db_session, portfolio, instrument, quantity=Decimal("1"))
    assert holding.quantity > 0
    assert not hasattr(holding, "side")
    assert not hasattr(holding, "is_short")


def test_watchlist_ownership(db_session: Session) -> None:
    owner = create_user(db_session, email="owner-wl@example.com")
    other = create_user(db_session, email="other-wl@example.com")
    instrument = create_instrument(db_session, symbol="WATCH1", instrument_type="ETF")
    item = create_watchlist_item(db_session, owner, instrument)

    owner_items = db_session.scalars(
        select(WatchlistItem).where(WatchlistItem.user_id == owner.id)
    ).all()
    other_items = db_session.scalars(
        select(WatchlistItem).where(WatchlistItem.user_id == other.id)
    ).all()
    assert [row.id for row in owner_items] == [item.id]
    assert other_items == []
    assert item.user_id == owner.id
    assert item.user_id != other.id


def test_note_ownership(db_session: Session) -> None:
    owner = create_user(db_session, email="owner-note@example.com")
    other = create_user(db_session, email="other-note@example.com")
    instrument = create_instrument(db_session, symbol="NOTE1", instrument_type="EQUITY")
    note = create_note(db_session, owner, instrument, body="why I hold this")

    owner_notes = db_session.scalars(select(Note).where(Note.user_id == owner.id)).all()
    other_notes = db_session.scalars(select(Note).where(Note.user_id == other.id)).all()
    assert [row.id for row in owner_notes] == [note.id]
    assert other_notes == []
    assert note.body == "why I hold this"
    assert note.created_at.tzinfo is not None


def test_evidence_persistence(db_session: Session) -> None:
    evidence = create_evidence(db_session, horizon=None, instrument=None)
    loaded = db_session.get(Evidence, evidence.id)
    assert loaded is not None
    assert loaded.claim_excerpt == "Revenue grew year over year."
    assert loaded.id is not None
    assert loaded.source == "SEC 10-K"
    assert loaded.source_type == "FILING"


def test_evidence_provenance(db_session: Session) -> None:
    user = create_user(db_session)
    instrument = create_instrument(db_session, symbol="PROV1", instrument_type="EQUITY")
    artifact = create_artifact(
        db_session,
        instrument,
        user=user,
        horizon=HORIZON_MEDIUM,
        status=ARTIFACT_STATUS_READY,
    )
    published = datetime(2026, 3, 1, 15, 0, tzinfo=UTC)
    captured = published + timedelta(hours=2)
    evidence = Evidence(
        source="Vendor fundamentals",
        source_type="VENDOR_FUNDAMENTAL",
        source_url="https://example.com/fundamentals/PROV1",
        source_published_at=published,
        captured_at=captured,
        instrument_id=instrument.id,
        horizon=HORIZON_MEDIUM,
        claim_excerpt="Operating margin expanded.",
        generated_artifact_id=artifact.id,
        model_version="atlas-extract-1",
        prompt_version="evidence-v1",
        integrity_hash="hash-1",
    )
    db_session.add(evidence)
    db_session.flush()
    db_session.add(
        ResearchArtifactEvidence(
            research_artifact_id=artifact.id,
            evidence_id=evidence.id,
        )
    )
    db_session.flush()

    loaded = db_session.get(Evidence, evidence.id)
    assert loaded is not None
    assert loaded.source == "Vendor fundamentals"
    assert loaded.source_type == "VENDOR_FUNDAMENTAL"
    assert loaded.source_url is not None
    assert loaded.source_published_at == published
    assert loaded.captured_at == captured
    assert loaded.created_at.tzinfo is not None
    assert loaded.created_at != loaded.source_published_at
    assert loaded.model_version == "atlas-extract-1"
    assert loaded.prompt_version == "evidence-v1"
    assert loaded.instrument_id == instrument.id
    assert loaded.horizon == HORIZON_MEDIUM
    assert loaded.generated_artifact_id == artifact.id

    link = db_session.get(ResearchArtifactEvidence, (artifact.id, evidence.id))
    assert link is not None


def test_portfolio_requires_existing_user(db_session: Session) -> None:
    db_session.add(Portfolio(user_id=uuid4()))
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_holding_requires_existing_portfolio_and_instrument(db_session: Session) -> None:
    db_session.add(
        Holding(
            portfolio_id=uuid4(),
            instrument_id=uuid4(),
            quantity=Decimal("1"),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_holding_foreign_keys_resolve(db_session: Session) -> None:
    user = create_user(db_session)
    portfolio = create_portfolio(db_session, user)
    instrument = create_instrument(db_session, symbol="FK1", instrument_type="EQUITY")
    holding = create_holding(db_session, portfolio, instrument)
    assert holding.portfolio.user_id == user.id
    assert holding.instrument.symbol == "FK1"


def test_unique_email_case_insensitive(db_session: Session) -> None:
    create_user(db_session, email="unique@example.com")
    db_session.add(User(email="UNIQUE@example.com"))
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_unique_holding_per_instrument(db_session: Session) -> None:
    user = create_user(db_session)
    portfolio = create_portfolio(db_session, user)
    instrument = create_instrument(db_session, symbol="UNIQ1", instrument_type="EQUITY")
    create_holding(db_session, portfolio, instrument)
    db_session.add(
        Holding(
            portfolio_id=portfolio.id,
            instrument_id=instrument.id,
            quantity=Decimal("2"),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_unique_watchlist_item(db_session: Session) -> None:
    user = create_user(db_session)
    instrument = create_instrument(db_session, symbol="UNIQWL", instrument_type="ETF")
    create_watchlist_item(db_session, user, instrument)
    db_session.add(WatchlistItem(user_id=user.id, instrument_id=instrument.id))
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_unique_instrument_symbol(db_session: Session) -> None:
    create_instrument(db_session, symbol="DUP1", instrument_type="EQUITY")
    db_session.add(
        Instrument(
            symbol="DUP1",
            name="Duplicate",
            instrument_type="ETF",
            currency="USD",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_sessions_belong_to_user(db_session: Session) -> None:
    user = create_user(db_session)
    session_row = AuthSession(
        user_id=user.id,
        token_hash="hashed-token-value",
        expires_at=datetime.now(UTC) + timedelta(days=1),
    )
    db_session.add(session_row)
    db_session.flush()
    assert session_row.user_id == user.id


def test_horizon_vocabulary_accepted_on_artifacts(db_session: Session) -> None:
    instrument = create_instrument(db_session, symbol="HOR1", instrument_type="EQUITY")
    short = create_artifact(db_session, instrument, horizon=HORIZON_SHORT)
    medium = create_artifact(db_session, instrument, horizon=HORIZON_MEDIUM)
    long = create_artifact(db_session, instrument, horizon=HORIZON_LONG)
    assert {short.horizon, medium.horizon, long.horizon} == {
        HORIZON_SHORT,
        HORIZON_MEDIUM,
        HORIZON_LONG,
    }


def test_invalid_horizon_rejected(db_session: Session) -> None:
    instrument = create_instrument(db_session, symbol="HORX", instrument_type="EQUITY")
    db_session.add(
        ResearchArtifact(
            instrument_id=instrument.id,
            horizon="INTRADAY",
            status=ARTIFACT_STATUS_PENDING,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_user_owned_rows_queryable_by_user_id(db_session: Session) -> None:
    """Ownership columns support server-side authorisation (no cross-user leakage)."""
    user_a = create_user(db_session, email="a-iso@example.com")
    user_b = create_user(db_session, email="b-iso@example.com")
    inst = create_instrument(db_session, symbol="ISO1", instrument_type="EQUITY")
    create_portfolio(db_session, user_a)
    create_portfolio(db_session, user_b)
    create_note(db_session, user_a, inst, body="a")
    create_note(db_session, user_b, inst, body="b")
    create_watchlist_item(db_session, user_a, inst)

    a_notes = db_session.scalars(select(Note).where(Note.user_id == user_a.id)).all()
    b_notes = db_session.scalars(select(Note).where(Note.user_id == user_b.id)).all()
    assert [n.body for n in a_notes] == ["a"]
    assert [n.body for n in b_notes] == ["b"]
    a_count = db_session.scalar(
        select(func.count()).select_from(Portfolio).where(Portfolio.user_id == user_a.id)
    )
    b_count = db_session.scalar(
        select(func.count()).select_from(Portfolio).where(Portfolio.user_id == user_b.id)
    )
    b_watch = db_session.scalar(
        select(func.count()).select_from(WatchlistItem).where(WatchlistItem.user_id == user_b.id)
    )
    assert b_watch == 0
    assert a_count == 1
    assert b_count == 1
