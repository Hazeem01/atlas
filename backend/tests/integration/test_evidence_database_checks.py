"""Evidence database CHECK constraints — persistence integrity only.

Each assertion is scoped to rows created by the test. Direct ORM inserts
bypass the repository so the CHECK itself is proven, not application gates.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from atlas.infrastructure.evidence import SqlAlchemyEvidenceRepository
from atlas.infrastructure.persistence.models import Evidence
from atlas.modules.instruments.domain.instrument_type import INSTRUMENT_TYPE_EQUITY
from atlas.shared.time import utc_now
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from tests.integration.factories import create_evidence, create_instrument


def _assert_check_named(exc: IntegrityError, constraint_name: str) -> None:
    detail = str(exc.orig) if exc.orig is not None else str(exc)
    assert constraint_name in detail, detail


def _count_for_instrument(session: Session, instrument_id: object) -> int:
    return len(
        list(
            session.execute(select(Evidence).where(Evidence.instrument_id == instrument_id))
            .scalars()
            .all()
        )
    )


def test_valid_evidence_row_accepted(db_session: Session) -> None:
    instrument = create_instrument(
        db_session,
        symbol=f"EV{uuid4().hex[:4].upper()}",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
    )
    row = create_evidence(db_session, instrument=instrument, source_url=None)
    assert row.id is not None
    assert row.source_published_at is not None
    assert row.source_published_at <= row.captured_at
    assert row.source_url is None


def test_db_rejects_blank_source(db_session: Session) -> None:
    instrument = create_instrument(
        db_session,
        symbol=f"ES{uuid4().hex[:4].upper()}",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
    )
    with pytest.raises(IntegrityError) as exc_info, db_session.begin_nested():
        create_evidence(db_session, instrument=instrument, source="   ")
    _assert_check_named(exc_info.value, "ck_evidence_source_not_blank")
    assert _count_for_instrument(db_session, instrument.id) == 0


def test_db_rejects_blank_source_type(db_session: Session) -> None:
    instrument = create_instrument(
        db_session,
        symbol=f"ET{uuid4().hex[:4].upper()}",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
    )
    with pytest.raises(IntegrityError) as exc_info, db_session.begin_nested():
        create_evidence(db_session, instrument=instrument, source_type="")
    _assert_check_named(exc_info.value, "ck_evidence_source_type_not_blank")
    assert _count_for_instrument(db_session, instrument.id) == 0


def test_db_rejects_blank_claim_excerpt(db_session: Session) -> None:
    instrument = create_instrument(
        db_session,
        symbol=f"EC{uuid4().hex[:4].upper()}",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
    )
    with pytest.raises(IntegrityError) as exc_info, db_session.begin_nested():
        create_evidence(db_session, instrument=instrument, claim_excerpt="\t  \n")
    _assert_check_named(exc_info.value, "ck_evidence_claim_excerpt_not_blank")
    assert _count_for_instrument(db_session, instrument.id) == 0


def test_db_rejects_blank_source_url(db_session: Session) -> None:
    instrument = create_instrument(
        db_session,
        symbol=f"EU{uuid4().hex[:4].upper()}",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
    )
    with pytest.raises(IntegrityError) as exc_info, db_session.begin_nested():
        create_evidence(db_session, instrument=instrument, source_url=" ")
    _assert_check_named(exc_info.value, "ck_evidence_source_url_not_blank")
    assert _count_for_instrument(db_session, instrument.id) == 0


def test_db_rejects_source_published_after_capture(db_session: Session) -> None:
    """DB temporal CHECK is defence in depth; bypass the repository gate."""
    instrument = create_instrument(
        db_session,
        symbol=f"EA{uuid4().hex[:4].upper()}",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
    )
    captured = datetime(2026, 8, 1, 12, 0, tzinfo=UTC)
    published = captured + timedelta(seconds=1)
    with pytest.raises(IntegrityError) as exc_info, db_session.begin_nested():
        db_session.add(
            Evidence(
                source="DB temporal probe",
                source_type="VENDOR_FUNDAMENTAL",
                source_url=None,
                source_published_at=published,
                captured_at=captured,
                instrument_id=instrument.id,
                claim_excerpt="Publication after capture must not persist.",
            )
        )
        db_session.flush()
    _assert_check_named(exc_info.value, "ck_evidence_source_published_at_not_after_capture")
    assert _count_for_instrument(db_session, instrument.id) == 0


def test_db_accepts_null_and_equal_source_published_at(db_session: Session) -> None:
    instrument = create_instrument(
        db_session,
        symbol=f"EQ{uuid4().hex[:4].upper()}",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
    )
    captured = utc_now()
    null_row = Evidence(
        source="DB null published",
        source_type="VENDOR_FUNDAMENTAL",
        source_url=None,
        source_published_at=None,
        captured_at=captured,
        instrument_id=instrument.id,
        claim_excerpt="Missing publication stays missing.",
    )
    equal_row = Evidence(
        source="DB equal published",
        source_type="VENDOR_FUNDAMENTAL",
        source_url="fixture://evidence/equal",
        source_published_at=captured,
        captured_at=captured,
        instrument_id=instrument.id,
        claim_excerpt="Equality is not look-ahead.",
    )
    db_session.add_all([null_row, equal_row])
    db_session.flush()
    assert null_row.source_published_at is None
    assert equal_row.source_published_at == captured
    assert _count_for_instrument(db_session, instrument.id) == 2


def test_failed_check_does_not_leave_partial_evidence_rows(db_session: Session) -> None:
    """A CHECK failure rolls back the savepoint; prior valid inserts stay only
    if they were flushed outside the failing unit of work — prove the failing
    multi-row write leaves zero new rows for the instrument.
    """
    instrument = create_instrument(
        db_session,
        symbol=f"EP{uuid4().hex[:4].upper()}",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
    )
    captured = utc_now()
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.add(
            Evidence(
                source="First of a rejected batch",
                source_type="VENDOR_FUNDAMENTAL",
                source_published_at=captured,
                captured_at=captured,
                instrument_id=instrument.id,
                claim_excerpt="Valid first row in the same failing transaction.",
            )
        )
        db_session.flush()
        db_session.add(
            Evidence(
                source="",
                source_type="VENDOR_FUNDAMENTAL",
                source_published_at=captured,
                captured_at=captured,
                instrument_id=instrument.id,
                claim_excerpt="Second row blank source must abort the batch.",
            )
        )
        db_session.flush()

    assert _count_for_instrument(db_session, instrument.id) == 0


def test_repository_path_still_persists_valid_evidence(db_session: Session) -> None:
    repo = SqlAlchemyEvidenceRepository(db_session)
    instrument = create_instrument(
        db_session,
        symbol=f"ER{uuid4().hex[:4].upper()}",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
    )
    captured = utc_now()
    record = repo.create(
        source="Repository + DB checks",
        source_type="VENDOR_FUNDAMENTAL",
        claim_excerpt="Application and database gates both accept this row.",
        captured_at=captured,
        source_published_at=captured,
        instrument_id=instrument.id,
        source_url=None,
    )
    row = db_session.get(Evidence, record.id)
    assert row is not None
    assert row.source_url is None


def test_new_evidence_check_constraints_are_present(db_session: Session) -> None:
    names = set(
        db_session.execute(
            text(
                """
                SELECT con.conname
                FROM pg_constraint con
                JOIN pg_class rel ON rel.oid = con.conrelid
                JOIN pg_namespace nsp ON nsp.oid = rel.relnamespace
                WHERE nsp.nspname = 'evidence'
                  AND rel.relname = 'evidence'
                  AND con.contype = 'c'
                """
            )
        ).scalars()
    )
    expected = {
        "ck_evidence_source_not_blank",
        "ck_evidence_source_type_not_blank",
        "ck_evidence_claim_excerpt_not_blank",
        "ck_evidence_source_url_not_blank",
        "ck_evidence_source_published_at_not_after_capture",
    }
    assert expected <= names
    # Horizon vocabulary CHECK predates this hardening (migration 0002).
    assert any(name.endswith("horizon_vocabulary") for name in names)
