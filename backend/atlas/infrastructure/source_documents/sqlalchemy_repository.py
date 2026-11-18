"""SQLAlchemy SourceDocumentRepository — Atlas document identity store."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from atlas.infrastructure.persistence.models.issuers import Issuer
from atlas.infrastructure.persistence.models.source_documents import SourceDocument
from atlas.modules.evidence.domain.temporal import validate_source_timestamps
from atlas.modules.issuers.domain.errors import IssuerNotFoundError
from atlas.modules.source_documents.domain.errors import (
    DuplicateSourceDocumentError,
    InvalidSourceDocumentError,
    SourceDocumentNotFoundError,
)
from atlas.modules.source_documents.domain.models import SourceDocumentRecord
from atlas.modules.source_documents.domain.source_systems import require_source_system


def _record(row: SourceDocument) -> SourceDocumentRecord:
    return SourceDocumentRecord(
        id=row.id,
        issuer_id=row.issuer_id,
        source_system=row.source_system,
        external_document_id=row.external_document_id,
        document_type=row.document_type,
        source_url=row.source_url,
        source_published_at=row.source_published_at,
        captured_at=row.captured_at,
        amendment_of_external_id=row.amendment_of_external_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _normalize_required_text(value: str, *, field: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise InvalidSourceDocumentError(f"{field} must not be blank")
    return cleaned


def _normalize_optional_text(value: str | None, *, field: str) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        raise InvalidSourceDocumentError(f"{field} must not be blank when provided")
    return cleaned


class SqlAlchemySourceDocumentRepository:
    """Canonical source-document store. Accession/URL never become the PK."""

    def __init__(self, session: Session) -> None:
        self._session = session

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
        # NFR-13: same temporal choke point as Evidence. Missing publication
        # stays NULL; captured_at is never substituted.
        validate_source_timestamps(
            source_published_at=source_published_at,
            captured_at=captured_at,
        )
        system = require_source_system(source_system)
        external_id = _normalize_required_text(
            external_document_id,
            field="external_document_id",
        )
        doc_type = _normalize_required_text(document_type, field="document_type")
        url = _normalize_optional_text(source_url, field="source_url")
        amends = _normalize_optional_text(
            amendment_of_external_id,
            field="amendment_of_external_id",
        )

        if self._session.get(Issuer, issuer_id) is None:
            raise IssuerNotFoundError(issuer_id)

        row = SourceDocument(
            issuer_id=issuer_id,
            source_system=system,
            external_document_id=external_id,
            document_type=doc_type,
            source_url=url,
            source_published_at=source_published_at,
            captured_at=captured_at,
            amendment_of_external_id=amends,
        )
        try:
            with self._session.begin_nested():
                self._session.add(row)
                self._session.flush()
        except IntegrityError as exc:
            detail = str(exc.orig) if exc.orig is not None else str(exc)
            if "uq_source_documents_system_external_id" in detail:
                raise DuplicateSourceDocumentError(system, external_id) from exc
            raise
        return _record(row)

    def get_by_id(self, document_id: UUID) -> SourceDocumentRecord | None:
        row = self._session.get(SourceDocument, document_id)
        return _record(row) if row is not None else None

    def get_by_external_id(
        self,
        *,
        source_system: str,
        external_document_id: str,
    ) -> SourceDocumentRecord | None:
        system = require_source_system(source_system)
        external_id = _normalize_required_text(
            external_document_id,
            field="external_document_id",
        )
        row = self._session.execute(
            select(SourceDocument).where(
                SourceDocument.source_system == system,
                SourceDocument.external_document_id == external_id,
            )
        ).scalar_one_or_none()
        return _record(row) if row is not None else None

    def list_for_issuer(self, issuer_id: UUID) -> list[SourceDocumentRecord]:
        rows = (
            self._session.execute(
                select(SourceDocument)
                .where(SourceDocument.issuer_id == issuer_id)
                .order_by(SourceDocument.external_document_id, SourceDocument.id)
            )
            .scalars()
            .all()
        )
        return [_record(row) for row in rows]

    def delete(self, document_id: UUID) -> None:
        row = self._session.get(SourceDocument, document_id)
        if row is None:
            raise SourceDocumentNotFoundError(document_id)
        self._session.delete(row)
        self._session.flush()
