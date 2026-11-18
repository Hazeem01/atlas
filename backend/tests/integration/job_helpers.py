"""Hermetic job-queue helpers for integration tests (Stage 12.1, D-03/D-16).

The job queue is global: ``claim_next`` will happily pick up a row created by
another test, by a developer's browser session, or by leftover verification
data. Tests must therefore never assert on the *number* of jobs processed, and
must never assume the first claimed job is their own.

These helpers drain the queue until the artifact under test reaches a terminal
state, which is the behaviour the tests actually care about.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from atlas.api.deps import get_fixture_research_provider_for_tests
from atlas.infrastructure.persistence.models import Job, ResearchArtifact
from atlas.modules.jobs import JOB_CLASS_RESEARCH_GENERATE, JOB_STATUS_PENDING
from atlas.modules.research.domain.status import (
    ARTIFACT_STATUS_FAILED,
    ARTIFACT_STATUS_READY,
    ARTIFACT_STATUS_REJECTED,
)
from atlas.shared.time import utc_now
from atlas.worker import process_one
from sqlalchemy import select
from sqlalchemy.orm import Session

TERMINAL_ARTIFACT_STATUSES = frozenset(
    {ARTIFACT_STATUS_READY, ARTIFACT_STATUS_REJECTED, ARTIFACT_STATUS_FAILED}
)

#: Upper bound on drain iterations. Generous enough to absorb unrelated queued
#: jobs and bounded retries, small enough to fail fast rather than spin.
_MAX_DRAIN = 50


def job_for_artifact(session: Session, artifact_id: Any) -> Job:
    """Return the single queued job belonging to this artifact.

    Scoped by idempotency key, so unrelated queue rows are irrelevant.
    """
    jobs = (
        session.execute(
            select(Job).where(Job.idempotency_key == f"research.generate:{artifact_id}")
        )
        .scalars()
        .all()
    )
    assert len(jobs) == 1, f"expected exactly one job for artifact {artifact_id}"
    job = jobs[0]
    assert job.job_class == JOB_CLASS_RESEARCH_GENERATE
    return job


def has_claimable_job_for_artifact(session: Session, artifact_id: Any) -> bool:
    """Whether this artifact's own job is still awaiting processing."""
    job = job_for_artifact(session, artifact_id)
    session.refresh(job)
    return job.status == JOB_STATUS_PENDING and job.available_at <= utc_now()


def _make_artifact_job_claimable(session: Session, artifact_id: Any) -> None:
    """Advance backoff so hermetic drains do not sleep on available_at."""
    try:
        job = job_for_artifact(session, artifact_id)
    except AssertionError:
        return
    session.refresh(job)
    if job.status == JOB_STATUS_PENDING and job.available_at > utc_now():
        job.available_at = utc_now()
        session.flush()


def process_until_settled(session: Session, artifact_id: Any) -> str:
    """Drain the queue until *this* artifact is terminal; return its status.

    Unrelated jobs claimed along the way are processed and ignored. The count of
    processed jobs is deliberately not returned: asserting on it would reintroduce
    a global-row-count dependency.

    Retry backoff is forced to ``now`` for the artifact under test so drains stay
    hermetic and do not wall-clock sleep. Dedicated queue tests assert backoff
    scheduling separately.
    """
    provider = get_fixture_research_provider_for_tests()
    for _ in range(_MAX_DRAIN):
        session.expire_all()
        artifact = session.get(ResearchArtifact, UUID(str(artifact_id)))
        assert artifact is not None, f"artifact {artifact_id} disappeared"
        if artifact.status in TERMINAL_ARTIFACT_STATUSES:
            return str(artifact.status)
        _make_artifact_job_claimable(session, artifact_id)
        if not process_one(session, provider):
            break

    session.expire_all()
    artifact = session.get(ResearchArtifact, UUID(str(artifact_id)))
    assert artifact is not None
    return str(artifact.status)
