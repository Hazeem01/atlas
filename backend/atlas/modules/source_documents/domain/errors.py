"""Source document domain errors."""

from __future__ import annotations

from uuid import UUID


class SourceDocumentNotFoundError(Exception):
    """Unknown Atlas source-document id."""

    def __init__(self, document_id: UUID) -> None:
        self.document_id = document_id
        super().__init__(f"Source document not found: {document_id}")


class DuplicateSourceDocumentError(Exception):
    """External document id already registered for this source system."""

    def __init__(self, source_system: str, external_document_id: str) -> None:
        self.source_system = source_system
        self.external_document_id = external_document_id
        super().__init__(f"Duplicate source document {source_system!r}/{external_document_id!r}")


class InvalidSourceDocumentError(ValueError):
    """Source document field is blank or otherwise unusable."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(f"Invalid source document: {reason}")
