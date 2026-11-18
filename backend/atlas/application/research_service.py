"""Research application service — request, retrieve, provenance.

Pipeline execution lives in research_pipeline (worker). HTTP handlers call
this service only. Identity always comes from the authenticated principal.
Portfolio holdings and private notes are never sent to ResearchProvider (D17).
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from atlas.application.instrument_service import InstrumentService
from atlas.modules.evidence.domain.errors import EvidenceNotFoundError
from atlas.modules.evidence.domain.models import EvidenceRecord
from atlas.modules.evidence.ports import EvidenceRepository
from atlas.modules.instruments.domain.models import InstrumentRecord
from atlas.modules.jobs import JOB_CLASS_RESEARCH_GENERATE, JobQueue
from atlas.modules.research.domain.errors import (
    ArtifactNotFoundError,
    GenerationInProgressError,
    ResearchProviderUnavailableError,
)
from atlas.modules.research.domain.models import (
    EvidenceLinkRecord,
    ResearchArtifactRecord,
    ResearchArtifactView,
    ResearchLensView,
)
from atlas.modules.research.domain.status import (
    ARTIFACT_STATUS_FAILED,
    ARTIFACT_STATUS_PENDING,
    ARTIFACT_STATUS_READY,
    ARTIFACT_STATUS_REJECTED,
)
from atlas.modules.research.ports import ResearchProvider, ResearchRepository
from atlas.shared.horizons import HORIZONS, require_horizon

LENS_STATUS_EMPTY = "EMPTY"


def _user_message_for_status(status: str, errors: dict[str, Any] | None) -> str | None:
    if status == ARTIFACT_STATUS_PENDING:
        return "Research generation is in progress."
    if status == ARTIFACT_STATUS_REJECTED:
        return "Generated research did not pass validation and is not shown as sourced research."
    if status == ARTIFACT_STATUS_FAILED:
        reason = None
        if errors and isinstance(errors.get("reason"), str):
            reason = errors["reason"]
        return reason or "Research generation failed."
    return None


def _lens_from_artifact(
    artifact: ResearchArtifactRecord,
    evidence_ids: list[UUID],
) -> ResearchLensView:
    if artifact.status == ARTIFACT_STATUS_READY:
        return ResearchLensView(
            horizon=artifact.horizon,
            status=ARTIFACT_STATUS_READY,
            artifact_id=artifact.id,
            body=artifact.body,
            generated_at=artifact.generated_at,
            model_version=artifact.model_version,
            prompt_version=artifact.prompt_version,
            evidence_ids=tuple(evidence_ids),
        )
    pending = artifact.status == ARTIFACT_STATUS_PENDING
    return ResearchLensView(
        horizon=artifact.horizon,
        status=artifact.status,
        artifact_id=artifact.id,
        body=None,
        generated_at=artifact.generated_at,
        model_version=None if pending else artifact.model_version,
        prompt_version=None if pending else artifact.prompt_version,
        evidence_ids=(),
        message=_user_message_for_status(artifact.status, artifact.validation_errors),
    )


class ResearchService:
    """Authenticated research request/retrieve with Evidence provenance."""

    def __init__(
        self,
        repository: ResearchRepository,
        evidence: EvidenceRepository,
        instruments: InstrumentService,
        jobs: JobQueue,
        provider: ResearchProvider,
    ) -> None:
        self._repository = repository
        self._evidence = evidence
        self._instruments = instruments
        self._jobs = jobs
        self._provider = provider

    def request_generation(
        self,
        user_id: UUID,
        id_or_symbol: str,
        horizon: str,
    ) -> ResearchArtifactRecord:
        """Create PENDING artifact and enqueue research.generate job."""
        horizon = require_horizon(horizon)
        health = self._provider.health()
        if not health.available:
            raise ResearchProviderUnavailableError(
                health.detail or "Research provider unavailable."
            )

        instrument = self._instruments.get_by_id_or_symbol(id_or_symbol)

        if self._repository.has_pending_generation(
            user_id=user_id,
            instrument_id=instrument.id,
            horizon=horizon,
        ):
            raise GenerationInProgressError(instrument.id, horizon)

        artifact = self._repository.create_pending(
            instrument_id=instrument.id,
            horizon=horizon,
            user_id=user_id,
        )
        # Idempotency: one job per artifact id (retries reuse the same key).
        self._jobs.enqueue(
            JOB_CLASS_RESEARCH_GENERATE,
            {
                "artifact_id": str(artifact.id),
                "instrument_id": str(instrument.id),
                "horizon": horizon,
                "user_id": str(user_id),
                "symbol": instrument.symbol,
            },
            idempotency_key=f"research.generate:{artifact.id}",
        )
        return artifact

    def get_lens(
        self,
        user_id: UUID,
        id_or_symbol: str,
        horizon: str,
    ) -> ResearchLensView:
        horizon = require_horizon(horizon)
        instrument = self._instruments.get_by_id_or_symbol(id_or_symbol)
        artifact = self._repository.get_latest_for_lens(
            user_id=user_id,
            instrument_id=instrument.id,
            horizon=horizon,
        )
        if artifact is None:
            return ResearchLensView(
                horizon=horizon,
                status=LENS_STATUS_EMPTY,
                message="No research yet for this horizon.",
            )
        evidence_ids: list[UUID] = []
        if artifact.status == ARTIFACT_STATUS_READY:
            evidence_ids = [e.id for e in self._repository.list_evidence_for_artifact(artifact.id)]
        return _lens_from_artifact(artifact, evidence_ids)

    def get_all_lenses(
        self,
        user_id: UUID,
        id_or_symbol: str,
    ) -> tuple[InstrumentRecord, list[ResearchLensView]]:
        instrument = self._instruments.get_by_id_or_symbol(id_or_symbol)
        latest = self._repository.list_latest_by_horizon(
            user_id=user_id,
            instrument_id=instrument.id,
        )
        lenses: list[ResearchLensView] = []
        for horizon in (h for h in ("SHORT", "MEDIUM", "LONG") if h in HORIZONS):
            artifact = latest.get(horizon)
            if artifact is None:
                lenses.append(
                    ResearchLensView(
                        horizon=horizon,
                        status=LENS_STATUS_EMPTY,
                        message="No research yet for this horizon.",
                    )
                )
                continue
            evidence_ids: list[UUID] = []
            if artifact.status == ARTIFACT_STATUS_READY:
                evidence_ids = [
                    e.id for e in self._repository.list_evidence_for_artifact(artifact.id)
                ]
            lenses.append(_lens_from_artifact(artifact, evidence_ids))
        return instrument, lenses

    def get_artifact(
        self,
        user_id: UUID,
        artifact_id: UUID,
        *,
        include_evidence: bool = False,
    ) -> ResearchArtifactView:
        artifact = self._repository.get_for_user(artifact_id, user_id)
        if artifact is None:
            raise ArtifactNotFoundError(artifact_id)
        evidence_rows = self._repository.list_evidence_for_artifact(artifact_id)
        evidence: tuple[EvidenceLinkRecord, ...] = ()
        if include_evidence and artifact.status == ARTIFACT_STATUS_READY:
            evidence = tuple(evidence_rows)
        if artifact.status == ARTIFACT_STATUS_READY:
            evidence_ids = tuple(e.id for e in evidence_rows)
        else:
            evidence_ids = ()
        return ResearchArtifactView(
            artifact=artifact,
            evidence_ids=evidence_ids,
            evidence=evidence,
        )

    def list_artifact_evidence(
        self,
        user_id: UUID,
        artifact_id: UUID,
    ) -> list[EvidenceLinkRecord]:
        artifact = self._repository.get_for_user(artifact_id, user_id)
        if artifact is None:
            raise ArtifactNotFoundError(artifact_id)
        if artifact.status != ARTIFACT_STATUS_READY:
            return []
        return self._repository.list_evidence_for_artifact(artifact_id)

    def get_evidence(self, user_id: UUID, evidence_id: UUID) -> EvidenceRecord:
        record = self._evidence.get_for_user(evidence_id, user_id)
        if record is None:
            raise EvidenceNotFoundError(evidence_id)
        return record
