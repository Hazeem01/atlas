"""research.research_artifacts and research.research_artifact_evidence (Tech Spec §6.3)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from atlas.infrastructure.persistence.base import Base
from atlas.infrastructure.persistence.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from atlas.infrastructure.persistence.models.evidence import Evidence
    from atlas.infrastructure.persistence.models.identity import User
    from atlas.infrastructure.persistence.models.instruments import Instrument


_HORIZON_VALUES = "('SHORT', 'MEDIUM', 'LONG')"
_STATUS_VALUES = "('PENDING', 'READY', 'REJECTED', 'FAILED')"


class ResearchArtifact(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Sourced research output for one instrument lens. Not a Prediction or Decision."""

    __tablename__ = "research_artifacts"
    __table_args__ = (
        CheckConstraint(f"horizon IN {_HORIZON_VALUES}", name="horizon_vocabulary"),
        CheckConstraint(f"status IN {_STATUS_VALUES}", name="status_values"),
        {"schema": "research"},
    )

    instrument_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("instruments.instruments.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    horizon: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    model_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    input_digest: Mapped[str | None] = mapped_column(Text, nullable=True)
    validation_errors: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("identity.users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    instrument: Mapped[Instrument] = relationship("Instrument")
    user: Mapped[User | None] = relationship("User", back_populates="research_artifacts")
    evidence_links: Mapped[list[ResearchArtifactEvidence]] = relationship(
        "ResearchArtifactEvidence",
        back_populates="artifact",
        cascade="all, delete-orphan",
    )


class ResearchArtifactEvidence(Base):
    """Join table: an artifact with status=READY must have ≥1 Evidence link (application rule)."""

    __tablename__ = "research_artifact_evidence"
    __table_args__ = {"schema": "research"}

    research_artifact_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "research.research_artifacts.id",
            ondelete="CASCADE",
            name="fk_artifact_evidence_artifact_id",
        ),
        primary_key=True,
    )
    evidence_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "evidence.evidence.id",
            ondelete="CASCADE",
            name="fk_artifact_evidence_evidence_id",
        ),
        primary_key=True,
    )

    artifact: Mapped[ResearchArtifact] = relationship(
        "ResearchArtifact",
        back_populates="evidence_links",
    )
    evidence: Mapped[Evidence] = relationship("Evidence", back_populates="artifact_links")
