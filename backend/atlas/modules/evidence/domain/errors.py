"""Evidence domain errors."""

from __future__ import annotations

from uuid import UUID


class EvidenceNotFoundError(Exception):
    """Evidence missing or not visible to the principal."""

    def __init__(self, evidence_id: UUID) -> None:
        self.evidence_id = evidence_id
        super().__init__(f"Evidence not found: {evidence_id}")


class EvidenceTemporalError(Exception):
    """Evidence rejected because its source timestamps violate NFR-13.

    ``reason`` is a stable code from
    :data:`atlas.modules.evidence.domain.temporal.EVIDENCE_TEMPORAL_REASONS`.
    No provider text is carried, so the reason is safe to persist and return.
    """

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(f"Evidence source timestamp invalid: {reason}")
