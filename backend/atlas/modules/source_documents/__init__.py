"""source_documents domain module — Atlas-owned document identity boundary."""

from atlas.modules.source_documents.domain import (
    SOURCE_SYSTEM_SEC_EDGAR,
    SOURCE_SYSTEMS,
    DuplicateSourceDocumentError,
    InvalidSourceDocumentError,
    InvalidSourceSystemError,
    SourceDocumentNotFoundError,
    SourceDocumentRecord,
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
