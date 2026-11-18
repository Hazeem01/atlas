"""jobs.jobs — Postgres-backed queue (Tech Spec §6.2 / §17.1).

Infrastructure table, not a product entity. Column set is the minimum needed
for FOR UPDATE SKIP LOCKED claiming. Worker behaviour is a later stage.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from atlas.infrastructure.persistence.base import Base
from atlas.infrastructure.persistence.mixins import TimestampMixin, UUIDPrimaryKeyMixin
from atlas.shared.time import utc_now

_JOB_STATUS_VALUES = "('PENDING', 'RUNNING', 'SUCCEEDED', 'FAILED', 'DEAD')"


class Job(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Background job row. API/worker enqueue logic is not implemented in Stage 2."""

    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint(f"status IN {_JOB_STATUS_VALUES}", name="status_values"),
        Index("ix_jobs_status_available_at", "status", "available_at"),
        {"schema": "jobs"},
    )

    job_class: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    status: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="PENDING",
        server_default=text("'PENDING'"),
    )
    idempotency_key: Mapped[str | None] = mapped_column(Text, unique=True, nullable=True)
    attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=text("now()"),
    )
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
