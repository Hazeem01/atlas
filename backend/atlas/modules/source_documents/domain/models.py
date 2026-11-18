"""Source document read models.

Canonical document identity is the Atlas UUID. External document ids, URLs,
filenames, tickers, and instrument UUIDs are never primary keys.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True, slots=True)
class SourceDocumentRecord:
    """Atlas-owned source document with provenance metadata."""

    id: UUID
    issuer_id: UUID
    source_system: str
    external_document_id: str
    document_type: str
    source_url: str | None
    source_published_at: datetime | None
    captured_at: datetime
    amendment_of_external_id: str | None
    created_at: datetime
    updated_at: datetime
