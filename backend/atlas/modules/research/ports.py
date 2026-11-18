"""research repository and ResearchProvider ports (Tech Spec §10 / §16).

Implementations live under atlas.infrastructure. Domain and application code
depend on these ports only — never on a vendor SDK or concrete LLM client.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from atlas.modules.research.domain.models import (
    EvidenceLinkRecord,
    ResearchArtifactRecord,
    ResearchContext,
    ResearchProviderHealth,
    ResearchProviderResult,
)


class ResearchProvider(Protocol):
    """Vendor-neutral research generation port.

    Receives structured/source material only and returns a normalised result.
    Must not invent sources. Must not receive portfolio holdings or private notes.
    """

    def generate(self, context: ResearchContext) -> ResearchProviderResult:
        """Produce sourced research from the supplied context only."""
        ...

    def health(self) -> ResearchProviderHealth:
        """Provider readiness for ops/tests."""
        ...


class ResearchRepository(Protocol):
    """Read/write access to research.research_artifacts (+ evidence links)."""

    def create_pending(
        self,
        *,
        instrument_id: UUID,
        horizon: str,
        user_id: UUID,
    ) -> ResearchArtifactRecord:
        """Insert a PENDING artifact for asynchronous generation."""
        ...

    def get_by_id(self, artifact_id: UUID) -> ResearchArtifactRecord | None:
        """Load artifact by id (no ownership filter)."""
        ...

    def get_for_user(
        self,
        artifact_id: UUID,
        user_id: UUID,
    ) -> ResearchArtifactRecord | None:
        """Load artifact only when owned by the authenticated user_id."""
        ...

    def get_latest_for_lens(
        self,
        *,
        user_id: UUID,
        instrument_id: UUID,
        horizon: str,
    ) -> ResearchArtifactRecord | None:
        """Most recent artifact for this user/instrument/horizon."""
        ...

    def list_latest_by_horizon(
        self,
        *,
        user_id: UUID,
        instrument_id: UUID,
    ) -> dict[str, ResearchArtifactRecord]:
        """Latest artifact per horizon for the instrument (user-scoped)."""
        ...

    def has_pending_generation(
        self,
        *,
        user_id: UUID,
        instrument_id: UUID,
        horizon: str,
    ) -> bool:
        """True when a PENDING artifact exists for this lens."""
        ...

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
        """Persist READY body and link Evidence ids. Requires ≥1 evidence_id."""
        ...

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
        """Persist REJECTED status with audit reasons. No READY presentation."""
        ...

    def mark_failed(
        self,
        artifact_id: UUID,
        *,
        validation_errors: dict[str, Any],
        generated_at: datetime | None = None,
    ) -> ResearchArtifactRecord:
        """Persist FAILED status (provider/source failure)."""
        ...

    def list_evidence_for_artifact(
        self,
        artifact_id: UUID,
    ) -> list[EvidenceLinkRecord]:
        """Evidence rows linked via research_artifact_evidence."""
        ...
