"""Research HTTP routes (Tech Spec §14.2 /research).

All endpoints require authentication. Ownership comes from the session
principal. Research is sourced summarisation only — no Predictions/Decisions.
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from atlas.api.deps import get_current_principal, get_research_service
from atlas.api.errors import ApiError
from atlas.api.rate_limits import enforce_user_rate_limit
from atlas.application.research_service import ResearchService
from atlas.config import Settings, get_settings
from atlas.modules.identity.domain import AuthenticatedPrincipal
from atlas.modules.instruments.domain.errors import (
    InstrumentNotFoundError,
    UnsupportedInstrumentError,
)
from atlas.modules.research.domain.errors import (
    ArtifactNotFoundError,
    GenerationInProgressError,
    ResearchProviderUnavailableError,
)
from atlas.modules.research.domain.models import ResearchLensView
from atlas.shared.horizons import InvalidHorizonError

router = APIRouter(prefix="/api/v1/research", tags=["research"])


class GenerateResearchRequest(BaseModel):
    model_config = {"extra": "forbid"}

    horizon: str = Field(..., min_length=1, max_length=16)


class GenerateResearchResponse(BaseModel):
    artifact_id: UUID
    status: str


class ResearchLensResponse(BaseModel):
    horizon: str
    status: str
    artifact_id: UUID | None = None
    body: str | None = None
    generated_at: str | None = None
    model_version: str | None = None
    prompt_version: str | None = None
    evidence_ids: list[UUID] = Field(default_factory=list)
    message: str | None = None


class ResearchLensesResponse(BaseModel):
    instrument_id: UUID
    symbol: str
    lenses: list[ResearchLensResponse]


class EvidenceSummaryResponse(BaseModel):
    id: UUID
    source: str
    source_type: str
    source_url: str | None = None
    source_published_at: str | None = None
    captured_at: str
    instrument_id: UUID | None = None
    horizon: str | None = None
    claim_excerpt: str
    model_version: str | None = None
    prompt_version: str | None = None
    created_at: str


class ArtifactEvidenceResponse(BaseModel):
    artifact_id: UUID
    horizon: str
    status: str
    generated_at: str | None = None
    model_version: str | None = None
    prompt_version: str | None = None
    evidence: list[EvidenceSummaryResponse]


def _lens_response(view: ResearchLensView) -> ResearchLensResponse:
    return ResearchLensResponse(
        horizon=view.horizon,
        status=view.status,
        artifact_id=view.artifact_id,
        body=view.body,
        generated_at=view.generated_at.isoformat() if view.generated_at else None,
        model_version=view.model_version,
        prompt_version=view.prompt_version,
        evidence_ids=list(view.evidence_ids),
        message=view.message,
    )


def _map_research_error(exc: Exception) -> None:
    if isinstance(exc, InvalidHorizonError):
        raise ApiError(422, "INVALID_HORIZON", str(exc)) from exc
    if isinstance(exc, InstrumentNotFoundError):
        raise ApiError(
            404,
            "NOT_IN_UNIVERSE",
            "Instrument is not in the supported universe.",
            details={"key": exc.key},
        ) from exc
    if isinstance(exc, UnsupportedInstrumentError):
        raise ApiError(
            404,
            "UNSUPPORTED_INSTRUMENT",
            "Instrument type is not supported in v0.1.",
            details={"key": exc.key, "instrument_type": exc.instrument_type},
        ) from exc
    if isinstance(exc, GenerationInProgressError):
        raise ApiError(
            409,
            "GENERATION_IN_PROGRESS",
            "Research generation is already in progress for this horizon.",
            details={
                "instrument_id": str(exc.instrument_id),
                "horizon": exc.horizon,
            },
        ) from exc
    if isinstance(exc, ResearchProviderUnavailableError):
        raise ApiError(503, "LLM_UNAVAILABLE", exc.message) from exc
    if isinstance(exc, ArtifactNotFoundError):
        raise ApiError(404, "ARTIFACT_NOT_FOUND", "Research artifact not found.") from exc
    raise exc


@router.get("/artifacts/{artifact_id}/evidence", response_model=ArtifactEvidenceResponse)
def get_artifact_evidence(
    artifact_id: UUID,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    svc: Annotated[ResearchService, Depends(get_research_service)],
) -> ArtifactEvidenceResponse:
    """Evidence provenance list for a research artifact (Tech Spec §14.2)."""
    try:
        view = svc.get_artifact(principal.user_id, artifact_id, include_evidence=True)
        rows = svc.list_artifact_evidence(principal.user_id, artifact_id)
    except Exception as exc:
        _map_research_error(exc)
        raise

    artifact = view.artifact
    return ArtifactEvidenceResponse(
        artifact_id=artifact.id,
        horizon=artifact.horizon,
        status=artifact.status,
        generated_at=artifact.generated_at.isoformat() if artifact.generated_at else None,
        model_version=artifact.model_version,
        prompt_version=artifact.prompt_version,
        evidence=[
            EvidenceSummaryResponse(
                id=row.id,
                source=row.source,
                source_type=row.source_type,
                source_url=row.source_url,
                source_published_at=(
                    row.source_published_at.isoformat() if row.source_published_at else None
                ),
                captured_at=row.captured_at.isoformat(),
                instrument_id=row.instrument_id,
                horizon=row.horizon,
                claim_excerpt=row.claim_excerpt,
                model_version=row.model_version,
                prompt_version=row.prompt_version,
                created_at=row.created_at.isoformat(),
            )
            for row in rows
        ],
    )


@router.get("/{id_or_symbol}", response_model=ResearchLensResponse | ResearchLensesResponse)
def get_research(
    id_or_symbol: str,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    svc: Annotated[ResearchService, Depends(get_research_service)],
    horizon: Annotated[str | None, Query()] = None,
) -> Any:
    """Get research for one horizon, or all lenses when horizon is omitted."""
    try:
        if horizon is not None:
            view = svc.get_lens(principal.user_id, id_or_symbol, horizon)
            return _lens_response(view)

        instrument, lenses = svc.get_all_lenses(principal.user_id, id_or_symbol)
        return ResearchLensesResponse(
            instrument_id=instrument.id,
            symbol=instrument.symbol,
            lenses=[_lens_response(item) for item in lenses],
        )
    except Exception as exc:
        _map_research_error(exc)
        raise


@router.post(
    "/{id_or_symbol}/generate",
    response_model=GenerateResearchResponse,
    status_code=202,
)
def generate_research(
    id_or_symbol: str,
    body: GenerateResearchRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    svc: Annotated[ResearchService, Depends(get_research_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> GenerateResearchResponse:
    """Enqueue asynchronous research generation (Tech Spec §14.2)."""
    enforce_user_rate_limit(
        settings=settings,
        action="research_generate",
        user_id=principal.user_id,
        limit=settings.research_generate_rate_limit_attempts,
        window_seconds=settings.research_generate_rate_limit_window_seconds,
    )
    try:
        artifact = svc.request_generation(
            principal.user_id,
            id_or_symbol,
            body.horizon,
        )
    except Exception as exc:
        _map_research_error(exc)
        raise
    return GenerateResearchResponse(artifact_id=artifact.id, status=artifact.status)
