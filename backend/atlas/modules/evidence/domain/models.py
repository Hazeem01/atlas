"""Evidence domain models — first-class sourced claims (POD-8 / Tech Spec §9)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True, slots=True)
class EvidenceRecord:
    """Independently addressable Evidence. Not a Prediction or Decision."""

    id: UUID
    source: str
    source_type: str
    source_url: str | None
    source_published_at: datetime | None
    captured_at: datetime
    instrument_id: UUID | None
    horizon: str | None
    claim_excerpt: str
    generated_artifact_id: UUID | None
    model_version: str | None
    prompt_version: str | None
    integrity_hash: str | None
    source_document_id: UUID | None
    created_at: datetime
