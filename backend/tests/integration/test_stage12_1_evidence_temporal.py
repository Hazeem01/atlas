"""Stage 12.1 / D-05: the NFR-13 look-ahead invariant, proven end to end.

Every assertion here is scoped to rows created by the test, so the file is
reliable against both an empty and a populated database.
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from atlas.infrastructure.evidence import SqlAlchemyEvidenceRepository
from atlas.infrastructure.persistence.models import Evidence, ResearchArtifact
from atlas.modules.evidence.domain.errors import EvidenceTemporalError
from atlas.modules.evidence.domain.temporal import (
    REASON_PUBLISHED_AFTER_CAPTURE,
    REASON_PUBLISHED_NAIVE,
)
from atlas.modules.instruments.domain.instrument_type import INSTRUMENT_TYPE_EQUITY
from atlas.modules.research.domain.models import ResearchSourceMaterial
from atlas.modules.research.domain.status import (
    ARTIFACT_STATUS_READY,
    ARTIFACT_STATUS_REJECTED,
)
from atlas.shared.time import utc_now
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.integration.factories import create_instrument
from tests.integration.job_helpers import process_until_settled
from tests.integration.security_helpers import make_api_client, register_user


@pytest.fixture
def api_client(db_session: Session) -> Generator[TestClient]:
    yield from make_api_client(db_session)


def _evidence_for_artifact(session: Session, artifact_id: Any) -> list[Evidence]:
    return list(
        session.execute(select(Evidence).where(Evidence.generated_artifact_id == artifact_id))
        .scalars()
        .all()
    )


# --- Repository choke point ---------------------------------------------------


def test_repository_rejects_source_published_after_capture(db_session: Session) -> None:
    repo = SqlAlchemyEvidenceRepository(db_session)
    instrument = create_instrument(
        db_session,
        symbol=f"LA{uuid4().hex[:4].upper()}",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
    )
    captured_at = utc_now()

    with pytest.raises(EvidenceTemporalError) as exc_info:
        repo.create(
            source="Stage 12.1 probe",
            source_type="VENDOR_FUNDAMENTAL",
            claim_excerpt="Future-dated source must never become Evidence.",
            captured_at=captured_at,
            source_published_at=captured_at + timedelta(hours=1),
            instrument_id=instrument.id,
        )
    assert exc_info.value.reason == REASON_PUBLISHED_AFTER_CAPTURE

    # The reject happened before any INSERT: nothing exists for this instrument.
    rows = (
        db_session.execute(select(Evidence).where(Evidence.instrument_id == instrument.id))
        .scalars()
        .all()
    )
    assert list(rows) == []


def test_repository_rejects_naive_source_published_at(db_session: Session) -> None:
    repo = SqlAlchemyEvidenceRepository(db_session)
    with pytest.raises(EvidenceTemporalError) as exc_info:
        repo.create(
            source="Stage 12.1 probe",
            source_type="VENDOR_FUNDAMENTAL",
            claim_excerpt="Naive timestamps are not silently assumed to be UTC.",
            captured_at=utc_now(),
            source_published_at=datetime(2026, 8, 1, 16, 0),
        )
    assert exc_info.value.reason == REASON_PUBLISHED_NAIVE


def test_repository_persists_missing_publication_timestamp_as_null(
    db_session: Session,
) -> None:
    """A missing timestamp is permitted and is never backfilled from capture."""
    repo = SqlAlchemyEvidenceRepository(db_session)
    captured_at = utc_now()
    record = repo.create(
        source="Stage 12.1 probe",
        source_type="VENDOR_FUNDAMENTAL",
        claim_excerpt="Unknown publication date stays unknown.",
        captured_at=captured_at,
        source_published_at=None,
    )
    assert record.source_published_at is None

    row = db_session.get(Evidence, record.id)
    assert row is not None
    assert row.source_published_at is None
    assert row.captured_at is not None


def test_repository_accepts_equal_timestamps(db_session: Session) -> None:
    repo = SqlAlchemyEvidenceRepository(db_session)
    captured_at = utc_now()
    record = repo.create(
        source="Stage 12.1 probe",
        source_type="VENDOR_FUNDAMENTAL",
        claim_excerpt="Publication at the capture instant is not look-ahead.",
        captured_at=captured_at,
        source_published_at=captured_at,
    )
    assert record.source_published_at == captured_at


# --- Pipeline gate ------------------------------------------------------------


def _future_corpus(symbol: str, horizon: str) -> tuple[ResearchSourceMaterial, ...]:
    return (
        ResearchSourceMaterial(
            # No decimal in the name: the content validator flags numerals that
            # are absent from the supplied context, which would mask the
            # temporal rejection under test.
            source="Future-dated corpus probe",
            source_type="VENDOR_FUNDAMENTAL",
            excerpt=(
                "Fixture material stamped ahead of capture time to prove the "
                "look-ahead gate rejects the artifact."
            ),
            source_url="fixture://stage12-1/future",
            source_published_at=datetime.now(UTC) + timedelta(days=30),
        ),
    )


def test_pipeline_rejects_artifact_with_future_dated_source(
    api_client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    register_user(api_client)
    monkeypatch.setattr(
        "atlas.application.research_pipeline.fixture_sources_for",
        _future_corpus,
    )

    generate = api_client.post("/api/v1/research/AAPL/generate", json={"horizon": "SHORT"})
    assert generate.status_code == 202
    artifact_id = generate.json()["artifact_id"]

    assert process_until_settled(db_session, artifact_id) == ARTIFACT_STATUS_REJECTED

    artifact = db_session.get(ResearchArtifact, artifact_id)
    assert artifact is not None
    reasons = (artifact.validation_errors or {}).get("reasons", [])
    assert any(str(reason).startswith(REASON_PUBLISHED_AFTER_CAPTURE) for reason in reasons), (
        reasons
    )

    # The rejected artifact minted no Evidence at all — no partial write.
    assert _evidence_for_artifact(db_session, artifact_id) == []

    # The user sees a non-READY lens with no body and no Evidence.
    lens = api_client.get("/api/v1/research/AAPL?horizon=SHORT")
    assert lens.status_code == 200
    payload = lens.json()
    assert payload["status"] == ARTIFACT_STATUS_REJECTED
    assert payload["evidence_ids"] == []


def test_pipeline_ready_evidence_satisfies_the_invariant(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """The healthy fixture path still produces ordered, provable Evidence."""
    register_user(api_client)
    generate = api_client.post("/api/v1/research/MSFT/generate", json={"horizon": "SHORT"})
    assert generate.status_code == 202
    artifact_id = generate.json()["artifact_id"]

    assert process_until_settled(db_session, artifact_id) == ARTIFACT_STATUS_READY

    artifact = db_session.get(ResearchArtifact, artifact_id)
    assert artifact is not None
    assert artifact.generated_at is not None

    rows = _evidence_for_artifact(db_session, artifact_id)
    assert rows, "a READY artifact must link at least one Evidence row"
    for row in rows:
        assert row.captured_at <= artifact.generated_at
        if row.source_published_at is not None:
            assert row.source_published_at <= row.captured_at
