"""Source document identity entities, vocabularies, and invariants."""

from atlas.modules.source_documents.domain.errors import (
    DuplicateSourceDocumentError,
    InvalidSourceDocumentError,
    SourceDocumentNotFoundError,
)
from atlas.modules.source_documents.domain.models import SourceDocumentRecord
from atlas.modules.source_documents.domain.source_systems import (
    SOURCE_SYSTEM_SEC_EDGAR,
    SOURCE_SYSTEMS,
    InvalidSourceSystemError,
    require_source_system,
)

__all__ = [
    "SOURCE_SYSTEM_SEC_EDGAR",
    "SOURCE_SYSTEMS",
    "DuplicateSourceDocumentError",
    "InvalidSourceDocumentError",
    "InvalidSourceSystemError",
    "SourceDocumentNotFoundError",
    "SourceDocumentRecord",
    "require_source_system",
]
