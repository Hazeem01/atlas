"""jobs queue port — Postgres-backed background work (Tech Spec §17).

No Redis. Implementations use FOR UPDATE SKIP LOCKED claiming.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

JOB_CLASS_RESEARCH_GENERATE = "research.generate"

JOB_STATUS_PENDING = "PENDING"
JOB_STATUS_RUNNING = "RUNNING"
JOB_STATUS_SUCCEEDED = "SUCCEEDED"
JOB_STATUS_FAILED = "FAILED"
JOB_STATUS_DEAD = "DEAD"

# Reason codes persisted on last_error (never raw exception text).
JOB_ERROR_LEASE_EXPIRED = "lease_expired"
JOB_ERROR_PROVIDER_UNAVAILABLE = "provider_unavailable"
JOB_ERROR_PIPELINE_ERROR = "pipeline_error"


@dataclass(frozen=True, slots=True)
class JobRecord:
    id: UUID
    job_class: str
    payload: dict[str, Any]
    status: str
    idempotency_key: str | None
    attempts: int
    available_at: datetime
    locked_at: datetime | None
    last_error: str | None
    created_at: datetime
    updated_at: datetime


class JobQueue(Protocol):
    """Enqueue and claim background jobs."""

    def enqueue(
        self,
        job_class: str,
        payload: dict[str, Any],
        *,
        idempotency_key: str | None = None,
        available_at: datetime | None = None,
    ) -> JobRecord:
        """Insert a PENDING job. Idempotency key collisions return the existing row."""
        ...

    def claim_next(
        self,
        *,
        job_classes: list[str] | None = None,
    ) -> JobRecord | None:
        """Atomically claim the next available PENDING job, or None."""
        ...

    def reclaim_expired_leases(self, *, limit: int = 100) -> int:
        """Requeue or dead-letter RUNNING jobs whose lease has expired."""
        ...

    def mark_succeeded(self, job_id: UUID) -> JobRecord: ...

    def mark_failed(
        self,
        job_id: UUID,
        *,
        error: str,
        retry: bool = False,
        available_at: datetime | None = None,
        max_attempts: int | None = None,
    ) -> JobRecord:
        """Fail the job, optionally re-queue with backoff, or move to DEAD."""
        ...

    def get_by_id(self, job_id: UUID) -> JobRecord | None: ...

    def get_by_idempotency_key(self, key: str) -> JobRecord | None: ...
