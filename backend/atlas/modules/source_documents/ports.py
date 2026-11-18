"""source_documents repository interfaces.

Implementations live under atlas.infrastructure.source_documents.
Cross-module imports must use published ports only.

No public HTTP API is required for this boundary; the port exists so future
filing ingestion can persist document identity and provenance without treating
URL, ticker, or accession number as Atlas identity.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol
from uuid import UUID

from atlas.modules.source_documents.domain.models import SourceDocumentRecord


class SourceDocumentRepository(Protocol):
    """Persist Atlas source-document identity and provenance metadata."""

    def create(
        self,
        *,
        issuer_id: UUID,
        source_system: str,
        external_document_id: str,
        document_type: str,
        captured_at: datetime,
        source_url: str | None = None,
        source_published_at: datetime | None = None,
        amendment_of_external_id: str | None = None,
    ) -> SourceDocumentRecord:
        """Insert a source document. Fails closed on uniqueness conflicts.

        Does not invent publication timestamps. Does not store raw content.
        """
        ...

    def get_by_id(self, document_id: UUID) -> SourceDocumentRecord | None:
        """Return document by Atlas UUID, or None if absent."""
        ...

    def get_by_external_id(
        self,
        *,
        source_system: str,
        external_document_id: str,
    ) -> SourceDocumentRecord | None:
        """Resolve a source-scoped external document id."""
        ...

    def list_for_issuer(self, issuer_id: UUID) -> list[SourceDocumentRecord]:
        """List all source documents for an Atlas issuer (many documents)."""
        ...

    def delete(self, document_id: UUID) -> None:
        """Delete a document when no Evidence FK references it (RESTRICT)."""
        ...
