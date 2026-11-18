"""SQLAlchemy EvidenceRepository (Stage 2 evidence.evidence)."""

from __future__ import annotations

import hashlib
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from atlas.infrastructure.persistence.models import Evidence, ResearchArtifact
from atlas.modules.evidence.domain.models import EvidenceRecord
from atlas.modules.evidence.domain.temporal import validate_source_timestamps


def _record(row: Evidence) -> EvidenceRecord:
    return EvidenceRecord(
        id=row.id,
        source=row.source,
        source_type=row.source_type,
        source_url=row.source_url,
        source_published_at=row.source_published_at,
        captured_at=row.captured_at,
        instrument_id=row.instrument_id,
        horizon=row.horizon,
        claim_excerpt=row.claim_excerpt,
        generated_artifact_id=row.generated_artifact_id,
        model_version=row.model_version,
        prompt_version=row.prompt_version,
        integrity_hash=row.integrity_hash,
        source_document_id=row.source_document_id,
        created_at=row.created_at,
    )


def _integrity_hash(claim: str, locator: str | None) -> str:
    raw = f"{claim}|{locator or ''}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class SqlAlchemyEvidenceRepository:
    """First-class Evidence persistence. Does not invent sources."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def create(
        self,
        *,
        source: str,
        source_type: str,
        claim_excerpt: str,
        captured_at: datetime,
        source_url: str | None = None,
        source_published_at: datetime | None = None,
        instrument_id: UUID | None = None,
        horizon: str | None = None,
        generated_artifact_id: UUID | None = None,
        model_version: str | None = None,
        prompt_version: str | None = None,
        integrity_hash: str | None = None,
        source_document_id: UUID | None = None,
    ) -> EvidenceRecord:
        # NFR-13 choke point: no Evidence reaches storage without a validated
        # source_published_at <= captured_at ordering. A missing publication
        # timestamp stays NULL and is never replaced by captured_at.
        validate_source_timestamps(
            source_published_at=source_published_at,
            captured_at=captured_at,
        )
        row = Evidence(
            source=source,
            source_type=source_type,
            source_url=source_url,
            source_published_at=source_published_at,
            captured_at=captured_at,
            instrument_id=instrument_id,
            horizon=horizon,
            claim_excerpt=claim_excerpt,
            generated_artifact_id=generated_artifact_id,
            model_version=model_version,
            prompt_version=prompt_version,
            integrity_hash=integrity_hash or _integrity_hash(claim_excerpt, source_url),
            source_document_id=source_document_id,
        )
        self._session.add(row)
        self._session.flush()
        return _record(row)

    def get_by_id(self, evidence_id: UUID) -> EvidenceRecord | None:
        row = self._session.get(Evidence, evidence_id)
        return _record(row) if row is not None else None

    def get_for_user(
        self,
        evidence_id: UUID,
        user_id: UUID,
    ) -> EvidenceRecord | None:
        """Visible only when the linked artifact is owned by the authenticated user."""
        evidence = self._session.get(Evidence, evidence_id)
        if evidence is None:
            return None

        artifact_id = evidence.generated_artifact_id
        if artifact_id is None:
            # Orphan evidence without artifact — not exposed via user API.
            return None

        stmt = select(ResearchArtifact).where(
            ResearchArtifact.id == artifact_id,
            ResearchArtifact.user_id == user_id,
        )
        artifact = self._session.execute(stmt).scalar_one_or_none()
        if artifact is None:
            return None
        return _record(evidence)
