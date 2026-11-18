"""evidence repository port.

Implementations live under atlas.infrastructure.evidence.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol
from uuid import UUID

from atlas.modules.evidence.domain.models import EvidenceRecord


class EvidenceRepository(Protocol):
    """Persist and load first-class Evidence records."""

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
        """Insert an Evidence row. Does not invent sources.

        ``source_document_id`` is optional; when set, FK integrity is required.
        """
        ...

    def get_by_id(self, evidence_id: UUID) -> EvidenceRecord | None:
        """Load Evidence by id."""
        ...

    def get_for_user(
        self,
        evidence_id: UUID,
        user_id: UUID,
    ) -> EvidenceRecord | None:
        """Load Evidence when visible to user (owns artifact or shared)."""
        ...
