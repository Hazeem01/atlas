"""SQLAlchemy ResearchRepository (Stage 2 research schema)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from atlas.infrastructure.persistence.models import (
    Evidence,
    ResearchArtifact,
    ResearchArtifactEvidence,
)
from atlas.modules.research.domain.models import EvidenceLinkRecord, ResearchArtifactRecord
from atlas.modules.research.domain.status import (
    ARTIFACT_STATUS_FAILED,
    ARTIFACT_STATUS_PENDING,
    ARTIFACT_STATUS_READY,
    ARTIFACT_STATUS_REJECTED,
)
from atlas.shared.horizons import HORIZONS


def _artifact_record(row: ResearchArtifact) -> ResearchArtifactRecord:
    return ResearchArtifactRecord(
        id=row.id,
        instrument_id=row.instrument_id,
        horizon=row.horizon,
        status=row.status,
        body=row.body,
        model_version=row.model_version,
        prompt_version=row.prompt_version,
        input_digest=row.input_digest,
        validation_errors=row.validation_errors,
        generated_at=row.generated_at,
        user_id=row.user_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _evidence_link(row: Evidence) -> EvidenceLinkRecord:
    return EvidenceLinkRecord(
        id=row.id,
        source=row.source,
        source_type=row.source_type,
        source_url=row.source_url,
        source_published_at=row.source_published_at,
        captured_at=row.captured_at,
        instrument_id=row.instrument_id,
        horizon=row.horizon,
        claim_excerpt=row.claim_excerpt,
        model_version=row.model_version,
        prompt_version=row.prompt_version,
        created_at=row.created_at,
    )


class SqlAlchemyResearchRepository:
    """User-scoped research artifacts with Evidence link management."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def create_pending(
        self,
        *,
        instrument_id: UUID,
        horizon: str,
        user_id: UUID,
    ) -> ResearchArtifactRecord:
        row = ResearchArtifact(
            instrument_id=instrument_id,
            horizon=horizon,
            status=ARTIFACT_STATUS_PENDING,
            user_id=user_id,
        )
        self._session.add(row)
        self._session.flush()
        return _artifact_record(row)

    def get_by_id(self, artifact_id: UUID) -> ResearchArtifactRecord | None:
        row = self._session.get(ResearchArtifact, artifact_id)
        return _artifact_record(row) if row is not None else None

    def get_for_user(
        self,
        artifact_id: UUID,
        user_id: UUID,
    ) -> ResearchArtifactRecord | None:
        stmt = select(ResearchArtifact).where(
            ResearchArtifact.id == artifact_id,
            ResearchArtifact.user_id == user_id,
        )
        row = self._session.execute(stmt).scalar_one_or_none()
        return _artifact_record(row) if row is not None else None

    def get_latest_for_lens(
        self,
        *,
        user_id: UUID,
        instrument_id: UUID,
        horizon: str,
    ) -> ResearchArtifactRecord | None:
        stmt = (
            select(ResearchArtifact)
            .where(
                ResearchArtifact.instrument_id == instrument_id,
                ResearchArtifact.horizon == horizon,
                ResearchArtifact.user_id == user_id,
            )
            .order_by(ResearchArtifact.created_at.desc(), ResearchArtifact.id.desc())
            .limit(1)
        )
        row = self._session.execute(stmt).scalar_one_or_none()
        return _artifact_record(row) if row is not None else None

    def list_latest_by_horizon(
        self,
        *,
        user_id: UUID,
        instrument_id: UUID,
    ) -> dict[str, ResearchArtifactRecord]:
        result: dict[str, ResearchArtifactRecord] = {}
        for horizon in sorted(HORIZONS):
            latest = self.get_latest_for_lens(
                user_id=user_id,
                instrument_id=instrument_id,
                horizon=horizon,
            )
            if latest is not None:
                result[horizon] = latest
        return result

    def has_pending_generation(
        self,
        *,
        user_id: UUID,
        instrument_id: UUID,
        horizon: str,
    ) -> bool:
        stmt = (
            select(ResearchArtifact.id)
            .where(
                ResearchArtifact.instrument_id == instrument_id,
                ResearchArtifact.horizon == horizon,
                ResearchArtifact.user_id == user_id,
                ResearchArtifact.status == ARTIFACT_STATUS_PENDING,
            )
            .limit(1)
        )
        return self._session.execute(stmt).scalar_one_or_none() is not None

    def mark_ready(
        self,
        artifact_id: UUID,
        *,
        body: str,
        model_version: str,
        prompt_version: str,
        input_digest: str,
        generated_at: datetime,
        evidence_ids: list[UUID],
    ) -> ResearchArtifactRecord:
        if not evidence_ids:
            msg = "READY artifacts require ≥1 Evidence link"
            raise ValueError(msg)

        row = self._session.get(ResearchArtifact, artifact_id)
        if row is None:
            msg = f"artifact {artifact_id} not found"
            raise ValueError(msg)

        # Idempotent retry: already READY with links — return as-is.
        if row.status == ARTIFACT_STATUS_READY:
            return _artifact_record(row)

        row.status = ARTIFACT_STATUS_READY
        row.body = body
        row.model_version = model_version
        row.prompt_version = prompt_version
        row.input_digest = input_digest
        row.generated_at = generated_at
        row.validation_errors = None

        existing = {
            link.evidence_id
            for link in self._session.execute(
                select(ResearchArtifactEvidence).where(
                    ResearchArtifactEvidence.research_artifact_id == artifact_id
                )
            ).scalars()
        }
        for evidence_id in evidence_ids:
            if evidence_id in existing:
                continue
            self._session.add(
                ResearchArtifactEvidence(
                    research_artifact_id=artifact_id,
                    evidence_id=evidence_id,
                )
            )
            evidence_row = self._session.get(Evidence, evidence_id)
            if evidence_row is not None and evidence_row.generated_artifact_id is None:
                evidence_row.generated_artifact_id = artifact_id

        self._session.flush()
        return _artifact_record(row)

    def mark_rejected(
        self,
        artifact_id: UUID,
        *,
        validation_errors: dict[str, Any],
        model_version: str | None,
        prompt_version: str | None,
        input_digest: str | None,
        generated_at: datetime,
    ) -> ResearchArtifactRecord:
        row = self._session.get(ResearchArtifact, artifact_id)
        if row is None:
            msg = f"artifact {artifact_id} not found"
            raise ValueError(msg)
        if row.status in {ARTIFACT_STATUS_READY, ARTIFACT_STATUS_REJECTED}:
            return _artifact_record(row)

        row.status = ARTIFACT_STATUS_REJECTED
        row.body = None
        row.model_version = model_version
        row.prompt_version = prompt_version
        row.input_digest = input_digest
        row.generated_at = generated_at
        row.validation_errors = validation_errors
        self._session.flush()
        return _artifact_record(row)

    def mark_failed(
        self,
        artifact_id: UUID,
        *,
        validation_errors: dict[str, Any],
        generated_at: datetime | None = None,
    ) -> ResearchArtifactRecord:
        row = self._session.get(ResearchArtifact, artifact_id)
        if row is None:
            msg = f"artifact {artifact_id} not found"
            raise ValueError(msg)
        if row.status in {ARTIFACT_STATUS_READY, ARTIFACT_STATUS_FAILED}:
            return _artifact_record(row)

        row.status = ARTIFACT_STATUS_FAILED
        row.body = None
        row.validation_errors = validation_errors
        if generated_at is not None:
            row.generated_at = generated_at
        self._session.flush()
        return _artifact_record(row)

    def list_evidence_for_artifact(
        self,
        artifact_id: UUID,
    ) -> list[EvidenceLinkRecord]:
        stmt = (
            select(Evidence)
            .join(
                ResearchArtifactEvidence,
                ResearchArtifactEvidence.evidence_id == Evidence.id,
            )
            .where(ResearchArtifactEvidence.research_artifact_id == artifact_id)
            .order_by(Evidence.created_at.asc(), Evidence.id.asc())
        )
        rows = self._session.execute(stmt).scalars().all()
        return [_evidence_link(row) for row in rows]
