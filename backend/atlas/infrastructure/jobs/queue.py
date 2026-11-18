"""Postgres job queue with FOR UPDATE SKIP LOCKED claiming (Tech Spec §17)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from atlas.infrastructure.persistence.models import Job
from atlas.modules.jobs.policy import (
    JobQueuePolicy,
    compute_retry_available_at,
)
from atlas.modules.jobs.ports import (
    JOB_ERROR_LEASE_EXPIRED,
    JOB_STATUS_DEAD,
    JOB_STATUS_FAILED,
    JOB_STATUS_PENDING,
    JOB_STATUS_RUNNING,
    JOB_STATUS_SUCCEEDED,
    JobRecord,
)
from atlas.shared.time import utc_now


def _job_record(row: Job) -> JobRecord:
    return JobRecord(
        id=row.id,
        job_class=row.job_class,
        payload=dict(row.payload or {}),
        status=row.status,
        idempotency_key=row.idempotency_key,
        attempts=row.attempts,
        available_at=row.available_at,
        locked_at=row.locked_at,
        last_error=row.last_error,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class PostgresJobQueue:
    """Thin Postgres-backed queue. No Redis."""

    def __init__(
        self,
        session: Session,
        policy: JobQueuePolicy | None = None,
    ) -> None:
        self._session = session
        self._policy = policy or JobQueuePolicy()

    @property
    def policy(self) -> JobQueuePolicy:
        return self._policy

    def enqueue(
        self,
        job_class: str,
        payload: dict[str, Any],
        *,
        idempotency_key: str | None = None,
        available_at: datetime | None = None,
    ) -> JobRecord:
        if idempotency_key is not None:
            existing = self.get_by_idempotency_key(idempotency_key)
            if existing is not None:
                return existing

        row = Job(
            job_class=job_class,
            payload=payload,
            status=JOB_STATUS_PENDING,
            idempotency_key=idempotency_key,
            available_at=available_at or utc_now(),
        )
        try:
            with self._session.begin_nested():
                self._session.add(row)
                self._session.flush()
        except IntegrityError:
            if idempotency_key is not None:
                existing = self.get_by_idempotency_key(idempotency_key)
                if existing is not None:
                    return existing
            raise
        return _job_record(row)

    def claim_next(
        self,
        *,
        job_classes: list[str] | None = None,
    ) -> JobRecord | None:
        """Claim one PENDING job using FOR UPDATE SKIP LOCKED."""
        now = utc_now()
        class_filter = ""
        params: dict[str, Any] = {"now": now}
        if job_classes:
            class_filter = "AND job_class = ANY(:classes)"
            params["classes"] = job_classes

        select_sql = text(
            f"""
            SELECT id
            FROM jobs.jobs
            WHERE status = 'PENDING'
              AND available_at <= :now
              {class_filter}
            ORDER BY available_at ASC, created_at ASC
            FOR UPDATE SKIP LOCKED
            LIMIT 1
            """
        )
        job_id = self._session.execute(select_sql, params).scalar_one_or_none()
        if job_id is None:
            return None

        stmt = (
            update(Job)
            .where(Job.id == job_id)
            .values(
                status=JOB_STATUS_RUNNING,
                locked_at=now,
                attempts=Job.attempts + 1,
            )
            .returning(Job)
        )
        row = self._session.execute(stmt).scalar_one()
        self._session.flush()
        return _job_record(row)

    def reclaim_expired_leases(self, *, limit: int = 100) -> int:
        """Recover RUNNING jobs whose lease (locked_at) has expired.

        Recovered jobs follow the same retry policy as ``mark_failed(retry=True)``:
        PENDING with backoff while under the attempt cap, otherwise DEAD.
        Never deletes a job row.
        """
        if limit < 1:
            return 0
        now = utc_now()
        cutoff = now - timedelta(seconds=self._policy.running_lease_seconds)
        select_sql = text(
            """
            SELECT id
            FROM jobs.jobs
            WHERE status = 'RUNNING'
              AND (
                locked_at IS NULL
                OR locked_at <= :cutoff
              )
            ORDER BY locked_at ASC NULLS FIRST
            FOR UPDATE SKIP LOCKED
            LIMIT :limit
            """
        )
        job_ids = list(
            self._session.execute(select_sql, {"cutoff": cutoff, "limit": limit}).scalars().all()
        )
        for job_id in job_ids:
            self.mark_failed(
                job_id,
                error=JOB_ERROR_LEASE_EXPIRED,
                retry=True,
            )
        return len(job_ids)

    def mark_succeeded(self, job_id: UUID) -> JobRecord:
        row = self._session.get(Job, job_id)
        if row is None:
            msg = f"job {job_id} not found"
            raise ValueError(msg)
        row.status = JOB_STATUS_SUCCEEDED
        row.last_error = None
        row.locked_at = None
        self._session.flush()
        return _job_record(row)

    def mark_failed(
        self,
        job_id: UUID,
        *,
        error: str,
        retry: bool = False,
        available_at: datetime | None = None,
        max_attempts: int | None = None,
    ) -> JobRecord:
        row = self._session.get(Job, job_id)
        if row is None:
            msg = f"job {job_id} not found"
            raise ValueError(msg)

        cap = self._policy.max_attempts if max_attempts is None else max_attempts
        row.last_error = error[:2000]
        if retry and row.attempts < cap:
            if available_at is None:
                available_at = compute_retry_available_at(
                    row.attempts,
                    now=utc_now(),
                    base_seconds=self._policy.backoff_base_seconds,
                    max_seconds=self._policy.backoff_max_seconds,
                )
            row.status = JOB_STATUS_PENDING
            row.available_at = available_at
            row.locked_at = None
        elif row.attempts >= cap:
            row.status = JOB_STATUS_DEAD
            row.locked_at = None
        else:
            row.status = JOB_STATUS_FAILED
            row.locked_at = None
        self._session.flush()
        return _job_record(row)

    def get_by_id(self, job_id: UUID) -> JobRecord | None:
        row = self._session.get(Job, job_id)
        return _job_record(row) if row is not None else None

    def get_by_idempotency_key(self, key: str) -> JobRecord | None:
        stmt = select(Job).where(Job.idempotency_key == key)
        row = self._session.execute(stmt).scalar_one_or_none()
        return _job_record(row) if row is not None else None
