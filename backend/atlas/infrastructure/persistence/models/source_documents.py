"""research.source_documents — Atlas-owned document identity and provenance.

Canonical identity is the Atlas UUID. External document ids (e.g. SEC accession
numbers) are source-scoped natural keys. Raw retention and parsed sections are
future work and are not modelled here.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from atlas.infrastructure.persistence.base import Base
from atlas.infrastructure.persistence.mixins import TimestampMixin, UUIDPrimaryKeyMixin
from atlas.modules.source_documents.domain.source_systems import SOURCE_SYSTEM_SEC_EDGAR

if TYPE_CHECKING:
    from atlas.infrastructure.persistence.models.issuers import Issuer

_SOURCE_SYSTEM_VALUES = f"('{SOURCE_SYSTEM_SEC_EDGAR}')"
_BLANK = r"E' \t\n\r'"


class SourceDocument(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Atlas-owned source document. URL/ticker/filename are never the PK."""

    __tablename__ = "source_documents"
    __table_args__ = (
        UniqueConstraint(
            "source_system",
            "external_document_id",
            name="uq_source_documents_system_external_id",
        ),
        CheckConstraint(
            f"source_system IN {_SOURCE_SYSTEM_VALUES}",
            name="source_system_vocabulary",
        ),
        CheckConstraint(
            rf"char_length(btrim(external_document_id, {_BLANK})) > 0",
            name="external_document_id_not_blank",
        ),
        CheckConstraint(
            rf"char_length(btrim(document_type, {_BLANK})) > 0",
            name="document_type_not_blank",
        ),
        CheckConstraint(
            rf"source_url IS NULL OR char_length(btrim(source_url, {_BLANK})) > 0",
            name="source_url_not_blank",
        ),
        CheckConstraint(
            rf"amendment_of_external_id IS NULL OR "
            rf"char_length(btrim(amendment_of_external_id, {_BLANK})) > 0",
            name="amendment_of_external_id_not_blank",
        ),
        CheckConstraint(
            "source_published_at IS NULL OR source_published_at <= captured_at",
            name="source_published_at_not_after_capture",
        ),
        {"schema": "research"},
    )

    issuer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("instruments.issuers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    source_system: Mapped[str] = mapped_column(Text, nullable=False)
    external_document_id: Mapped[str] = mapped_column(Text, nullable=False)
    document_type: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    amendment_of_external_id: Mapped[str | None] = mapped_column(Text, nullable=True)

    issuer: Mapped[Issuer] = relationship("Issuer")
