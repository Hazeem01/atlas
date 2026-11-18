"""Research domain models — artifacts, provider I/O, lens views.

Research is sourced summarisation only. These types are not Predictions
or Decisions and must not carry recommendation semantics.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID


@dataclass(frozen=True, slots=True)
class ResearchSourceMaterial:
    """Explicit supplied source the provider may cite. Never invented."""

    source: str
    source_type: str
    excerpt: str
    source_url: str | None = None
    source_published_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class StructuredInstrumentFacts:
    """Deterministic facts from Atlas structured data (not LLM-invented)."""

    symbol: str
    name: str
    instrument_type: str
    exchange: str | None
    currency: str
    # Optional quote context — numbers must originate here or in source excerpts.
    price: str | None = None
    price_as_of: datetime | None = None
    quote_source: str | None = None
    extra: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ResearchContext:
    """Inputs to ResearchProvider. Must not include portfolio or private notes."""

    instrument_id: UUID
    horizon: str
    facts: StructuredInstrumentFacts
    sources: tuple[ResearchSourceMaterial, ...]


@dataclass(frozen=True, slots=True)
class ProposedEvidence:
    """Provider-proposed Evidence. Must reference an actual supplied source."""

    source: str
    source_type: str
    claim_excerpt: str
    source_url: str | None = None
    source_published_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class ResearchProviderResult:
    """Normalised research output from a ResearchProvider adapter."""

    body: str
    evidence: tuple[ProposedEvidence, ...]
    model_version: str
    prompt_version: str
    input_digest: str


@dataclass(frozen=True, slots=True)
class ResearchProviderHealth:
    """Ops/test readiness for the research provider."""

    available: bool
    source: str
    detail: str | None = None


@dataclass(frozen=True, slots=True)
class ResearchArtifactRecord:
    """Persisted research artifact row (domain view of Stage 2 schema)."""

    id: UUID
    instrument_id: UUID
    horizon: str
    status: str
    body: str | None
    model_version: str | None
    prompt_version: str | None
    input_digest: str | None
    validation_errors: dict[str, Any] | None
    generated_at: datetime | None
    user_id: UUID | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class EvidenceLinkRecord:
    """Evidence row linked to an artifact (provenance)."""

    id: UUID
    source: str
    source_type: str
    source_url: str | None
    source_published_at: datetime | None
    captured_at: datetime
    instrument_id: UUID | None
    horizon: str | None
    claim_excerpt: str
    model_version: str | None
    prompt_version: str | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class ResearchLensView:
    """User-facing status for one horizon lens (may be empty)."""

    horizon: str
    status: str  # EMPTY | PENDING | READY | REJECTED | FAILED
    artifact_id: UUID | None = None
    body: str | None = None
    generated_at: datetime | None = None
    model_version: str | None = None
    prompt_version: str | None = None
    evidence_ids: tuple[UUID, ...] = ()
    message: str | None = None


@dataclass(frozen=True, slots=True)
class ResearchArtifactView:
    """Artifact plus linked Evidence ids for provenance."""

    artifact: ResearchArtifactRecord
    evidence_ids: tuple[UUID, ...]
    evidence: tuple[EvidenceLinkRecord, ...] = ()
