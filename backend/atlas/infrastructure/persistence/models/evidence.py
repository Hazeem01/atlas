"""evidence.evidence (Tech Spec §6.3 / §9).

Evidence is a first-class persisted entity with a stable UUID.
Provenance is stored here, not only inside an LLM transcript or research blob.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from atlas.infrastructure.persistence.base import Base
from atlas.infrastructure.persistence.mixins import UUIDPrimaryKeyMixin
from atlas.shared.time import utc_now

if TYPE_CHECKING:
    from atlas.infrastructure.persistence.models.instruments import Instrument
    from atlas.infrastructure.persistence.models.research import (
        ResearchArtifact,
        ResearchArtifactEvidence,
    )
    from atlas.infrastructure.persistence.models.source_documents import SourceDocument


class Evidence(UUIDPrimaryKeyMixin, Base):
    """Sourced, time-stamped claim or excerpt. Independently addressable."""

    __tablename__ = "evidence"
    __table_args__ = (
        CheckConstraint(
            "horizon IS NULL OR horizon IN ('SHORT', 'MEDIUM', 'LONG')",
            name="horizon_vocabulary",
        ),
        # Persistence-level integrity only (see docs/engineering/EVIDENCE-DATABASE-INVARIANTS.md).
        # Temporal timezone/type semantics remain application-authoritative (NFR-13).
        # btrim charset matches migration 0003 (space/tab/newline/carriage-return).
        CheckConstraint(
            r"char_length(btrim(source, E' \t\n\r')) > 0",
            name="source_not_blank",
        ),
        CheckConstraint(
            r"char_length(btrim(source_type, E' \t\n\r')) > 0",
            name="source_type_not_blank",
        ),
        CheckConstraint(
            r"char_length(btrim(claim_excerpt, E' \t\n\r')) > 0",
            name="claim_excerpt_not_blank",
        ),
        CheckConstraint(
            r"source_url IS NULL OR char_length(btrim(source_url, E' \t\n\r')) > 0",
            name="source_url_not_blank",
        ),
        CheckConstraint(
            "source_published_at IS NULL OR source_published_at <= captured_at",
            name="source_published_at_not_after_capture",
        ),
        {"schema": "evidence"},
    )

    source: Mapped[str] = mapped_column(Text, nullable=False)
    source_type: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    instrument_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("instruments.instruments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    horizon: Mapped[str | None] = mapped_column(Text, nullable=True)
    claim_excerpt: Mapped[str] = mapped_column(Text, nullable=False)
    generated_artifact_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("research.research_artifacts.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    model_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    integrity_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("research.source_documents.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=text("now()"),
    )

    instrument: Mapped[Instrument | None] = relationship("Instrument")
    generated_artifact: Mapped[ResearchArtifact | None] = relationship(
        "ResearchArtifact",
        foreign_keys=[generated_artifact_id],
    )
    source_document: Mapped[SourceDocument | None] = relationship("SourceDocument")
    artifact_links: Mapped[list[ResearchArtifactEvidence]] = relationship(
        "ResearchArtifactEvidence",
        back_populates="evidence",
    )
