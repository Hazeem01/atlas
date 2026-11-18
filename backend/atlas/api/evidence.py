"""Evidence HTTP routes (Tech Spec §14.2 /evidence).

Authenticated provenance inspection for first-class Evidence records.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from atlas.api.deps import get_current_principal, get_research_service
from atlas.api.errors import ApiError
from atlas.application.research_service import ResearchService
from atlas.modules.evidence.domain.errors import EvidenceNotFoundError
from atlas.modules.identity.domain import AuthenticatedPrincipal

router = APIRouter(prefix="/api/v1/evidence", tags=["evidence"])


class EvidenceResponse(BaseModel):
    id: UUID
    source: str
    source_type: str
    source_url: str | None = None
    source_published_at: str | None = None
    captured_at: str
    instrument_id: UUID | None = None
    horizon: str | None = None
    claim_excerpt: str
    generated_artifact_id: UUID | None = None
    model_version: str | None = None
    prompt_version: str | None = None
    integrity_hash: str | None = None
    created_at: str


@router.get("/{evidence_id}", response_model=EvidenceResponse)
def get_evidence(
    evidence_id: UUID,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    svc: Annotated[ResearchService, Depends(get_research_service)],
) -> EvidenceResponse:
    try:
        record = svc.get_evidence(principal.user_id, evidence_id)
    except EvidenceNotFoundError as exc:
        raise ApiError(404, "EVIDENCE_NOT_FOUND", "Evidence not found.") from exc

    return EvidenceResponse(
        id=record.id,
        source=record.source,
        source_type=record.source_type,
        source_url=record.source_url,
        source_published_at=(
            record.source_published_at.isoformat() if record.source_published_at else None
        ),
        captured_at=record.captured_at.isoformat(),
        instrument_id=record.instrument_id,
        horizon=record.horizon,
        claim_excerpt=record.claim_excerpt,
        generated_artifact_id=record.generated_artifact_id,
        model_version=record.model_version,
        prompt_version=record.prompt_version,
        integrity_hash=record.integrity_hash,
        created_at=record.created_at.isoformat(),
    )
