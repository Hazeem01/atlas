"""Background jobs module — Postgres queue port only (no Redis)."""

from atlas.modules.jobs.policy import (
    JobQueuePolicy,
    compute_retry_available_at,
    compute_retry_delay_seconds,
)
from atlas.modules.jobs.ports import (
    JOB_CLASS_RESEARCH_GENERATE,
    JOB_ERROR_LEASE_EXPIRED,
    JOB_ERROR_PIPELINE_ERROR,
    JOB_ERROR_PROVIDER_UNAVAILABLE,
    JOB_STATUS_DEAD,
    JOB_STATUS_FAILED,
    JOB_STATUS_PENDING,
    JOB_STATUS_RUNNING,
    JOB_STATUS_SUCCEEDED,
    JobQueue,
    JobRecord,
)

__all__ = [
    "JOB_CLASS_RESEARCH_GENERATE",
    "JOB_ERROR_LEASE_EXPIRED",
    "JOB_ERROR_PIPELINE_ERROR",
    "JOB_ERROR_PROVIDER_UNAVAILABLE",
    "JOB_STATUS_DEAD",
    "JOB_STATUS_FAILED",
    "JOB_STATUS_PENDING",
    "JOB_STATUS_RUNNING",
    "JOB_STATUS_SUCCEEDED",
    "JobQueue",
    "JobQueuePolicy",
    "JobRecord",
    "compute_retry_available_at",
    "compute_retry_delay_seconds",
]
