"""Queue hardening integration tests — lease reaper, retry, claim safety.

Hermetic: every assertion is scoped to jobs created in this test (by id or
idempotency key). Global queue row counts are never asserted.
"""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from atlas.application.instrument_service import InstrumentService
from atlas.application.market_data_service import MarketDataService
from atlas.application.research_pipeline import ResearchPipeline
from atlas.infrastructure.evidence import SqlAlchemyEvidenceRepository
from atlas.infrastructure.instruments import (
    SqlAlchemyInstrumentRepository,
    seed_fixture_instruments,
)
from atlas.infrastructure.jobs import PostgresJobQueue
from atlas.infrastructure.market_data import (
    FixtureMarketDataProvider,
    SqlAlchemyMarketDataStore,
)
from atlas.infrastructure.persistence.models import Job, User
from atlas.infrastructure.research import (
    FixtureResearchProvider,
    SqlAlchemyResearchRepository,
)
from atlas.modules.jobs import (
    JOB_CLASS_RESEARCH_GENERATE,
    JOB_ERROR_LEASE_EXPIRED,
    JOB_ERROR_PROVIDER_UNAVAILABLE,
    JOB_STATUS_DEAD,
    JOB_STATUS_FAILED,
    JOB_STATUS_PENDING,
    JOB_STATUS_RUNNING,
    JOB_STATUS_SUCCEEDED,
    JobQueuePolicy,
    JobRecord,
)
from atlas.modules.research.domain.errors import ResearchProviderUnavailableError
from atlas.modules.research.domain.status import (
    ARTIFACT_STATUS_FAILED,
    ARTIFACT_STATUS_PENDING,
    ARTIFACT_STATUS_READY,
)
from atlas.shared.horizons import HORIZON_SHORT
from atlas.shared.time import utc_now
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

_HARDENING_CLASS = "queue.hardening"


def _policy(
    *,
    max_attempts: int = 3,
    base: float = 2.0,
    maximum: float = 60.0,
    lease: float = 300.0,
) -> JobQueuePolicy:
    return JobQueuePolicy(
        max_attempts=max_attempts,
        backoff_base_seconds=base,
        backoff_max_seconds=maximum,
        running_lease_seconds=lease,
    )


def _enqueue(
    session: Session,
    *,
    policy: JobQueuePolicy | None = None,
    job_class: str = _HARDENING_CLASS,
    key: str | None = None,
) -> JobRecord:
    jobs = PostgresJobQueue(session, policy=policy or _policy())
    return jobs.enqueue(
        job_class,
        {"artifact_id": str(uuid4())},
        idempotency_key=key or f"queue-hardening:{uuid4()}",
    )


def _force_running(session: Session, job_id: UUID, *, attempts: int = 1) -> JobRecord:
    """Mark a specific job RUNNING without a global claim (hermetic)."""
    row = session.get(Job, job_id)
    assert row is not None
    row.status = JOB_STATUS_RUNNING
    row.attempts = attempts
    row.locked_at = utc_now()
    session.flush()
    jobs = PostgresJobQueue(session)
    record = jobs.get_by_id(job_id)
    assert record is not None
    return record


def _research_pipeline(
    session: Session,
    jobs: PostgresJobQueue,
    provider: object,
) -> ResearchPipeline:
    instruments = InstrumentService(SqlAlchemyInstrumentRepository(session))
    return ResearchPipeline(
        repository=SqlAlchemyResearchRepository(session),
        evidence=SqlAlchemyEvidenceRepository(session),
        instruments=instruments,
        market_data=MarketDataService(
            instruments,
            FixtureMarketDataProvider(),
            SqlAlchemyMarketDataStore(session),
            persist=False,
        ),
        provider=provider,  # type: ignore[arg-type]
        jobs=jobs,
    )


def test_successful_job_reaches_succeeded(db_session: Session) -> None:
    seed_fixture_instruments(db_session)
    instruments = InstrumentService(SqlAlchemyInstrumentRepository(db_session))
    instrument = instruments.get_by_symbol("AAPL")
    user = User(email=f"ok-{uuid4().hex[:8]}@example.com")
    db_session.add(user)
    db_session.flush()

    research = SqlAlchemyResearchRepository(db_session)
    artifact = research.create_pending(
        instrument_id=instrument.id,
        horizon=HORIZON_SHORT,
        user_id=user.id,
    )
    jobs = PostgresJobQueue(db_session, policy=_policy(base=0.0))
    job = jobs.enqueue(
        JOB_CLASS_RESEARCH_GENERATE,
        {
            "artifact_id": str(artifact.id),
            "instrument_id": str(instrument.id),
            "horizon": HORIZON_SHORT,
            "user_id": str(user.id),
            "symbol": "AAPL",
        },
        idempotency_key=f"research.generate:{artifact.id}",
    )
    claimed = _force_running(db_session, job.id)
    _research_pipeline(db_session, jobs, FixtureResearchProvider()).process_job(claimed)
    db_session.expire_all()

    done = jobs.get_by_id(job.id)
    assert done is not None
    assert done.status == JOB_STATUS_SUCCEEDED
    ready = research.get_by_id(artifact.id)
    assert ready is not None
    assert ready.status == ARTIFACT_STATUS_READY
    links = research.list_evidence_for_artifact(artifact.id)
    assert len(links) >= 1


def test_permanent_failure_does_not_retry(db_session: Session) -> None:
    jobs = PostgresJobQueue(db_session, policy=_policy(max_attempts=3, base=0.0))
    job = jobs.enqueue(
        "unsupported.class",
        {"artifact_id": str(uuid4())},
        idempotency_key=f"permanent:{uuid4()}",
    )
    claimed = _force_running(db_session, job.id)
    seed_fixture_instruments(db_session)
    _research_pipeline(db_session, jobs, FixtureResearchProvider()).process_job(claimed)
    result = jobs.get_by_id(job.id)
    assert result is not None
    assert result.status == JOB_STATUS_FAILED
    assert result.attempts == 1


def test_retryable_failure_returns_to_pending_with_backoff(db_session: Session) -> None:
    policy = _policy(max_attempts=3, base=2.0)
    jobs = PostgresJobQueue(db_session, policy=policy)
    job = _enqueue(db_session, policy=policy)
    claimed = jobs.claim_next(job_classes=[_HARDENING_CLASS])
    assert claimed is not None
    assert claimed.id == job.id

    before = utc_now()
    result = jobs.mark_failed(
        claimed.id,
        error=JOB_ERROR_PROVIDER_UNAVAILABLE,
        retry=True,
    )
    assert result.status == JOB_STATUS_PENDING
    assert result.locked_at is None
    assert result.last_error == JOB_ERROR_PROVIDER_UNAVAILABLE
    assert result.available_at >= before + timedelta(seconds=1.5)
    assert result.available_at <= before + timedelta(seconds=3.0)
    # Not immediately claimable — prevents retry storms.
    assert jobs.claim_next(job_classes=[_HARDENING_CLASS]) is None


def test_exponential_backoff_across_retries(db_session: Session) -> None:
    policy = _policy(max_attempts=5, base=2.0, maximum=60.0)
    jobs = PostgresJobQueue(db_session, policy=policy)
    job = _enqueue(db_session, policy=policy, key=f"backoff:{uuid4()}")
    delays: list[float] = []
    for expected in (2.0, 4.0, 8.0):
        db_session.execute(
            text("UPDATE jobs.jobs SET available_at = now() WHERE id = :id"),
            {"id": job.id},
        )
        db_session.flush()
        claimed = jobs.claim_next(job_classes=[_HARDENING_CLASS])
        assert claimed is not None
        assert claimed.id == job.id
        now = utc_now()
        result = jobs.mark_failed(
            claimed.id,
            error=JOB_ERROR_PROVIDER_UNAVAILABLE,
            retry=True,
        )
        assert result.status == JOB_STATUS_PENDING
        delays.append((result.available_at - now).total_seconds())
        assert delays[-1] == pytest.approx(expected, abs=0.5)

    assert delays == pytest.approx([2.0, 4.0, 8.0], abs=0.5)


def test_maximum_retry_count_moves_to_dead(db_session: Session) -> None:
    policy = _policy(max_attempts=3, base=0.0)
    jobs = PostgresJobQueue(db_session, policy=policy)
    job = _enqueue(db_session, policy=policy, key=f"max-retry:{uuid4()}")
    result = None
    for _ in range(3):
        claimed = jobs.claim_next(job_classes=[_HARDENING_CLASS])
        assert claimed is not None
        assert claimed.id == job.id
        result = jobs.mark_failed(
            claimed.id,
            error=JOB_ERROR_PROVIDER_UNAVAILABLE,
            retry=True,
        )
    assert result is not None
    assert result.status == JOB_STATUS_DEAD
    assert result.attempts == 3
    assert jobs.claim_next(job_classes=[_HARDENING_CLASS]) is None


def test_stuck_running_job_recovery(db_session: Session) -> None:
    policy = _policy(lease=60.0, base=0.0)
    jobs = PostgresJobQueue(db_session, policy=policy)
    _enqueue(db_session, policy=policy, key=f"reaper:{uuid4()}")
    claimed = jobs.claim_next(job_classes=[_HARDENING_CLASS])
    assert claimed is not None
    row = db_session.get(Job, claimed.id)
    assert row is not None
    row.locked_at = utc_now() - timedelta(seconds=120)
    db_session.flush()

    reclaimed = jobs.reclaim_expired_leases()
    assert reclaimed >= 1
    recovered = jobs.get_by_id(claimed.id)
    assert recovered is not None
    assert recovered.status == JOB_STATUS_PENDING
    assert recovered.last_error == JOB_ERROR_LEASE_EXPIRED
    assert recovered.locked_at is None


def test_worker_crash_lease_expiry_to_dead_at_cap(db_session: Session) -> None:
    policy = _policy(max_attempts=1, lease=30.0, base=0.0)
    jobs = PostgresJobQueue(db_session, policy=policy)
    _enqueue(db_session, policy=policy, key=f"lease-dead:{uuid4()}")
    claimed = jobs.claim_next(job_classes=[_HARDENING_CLASS])
    assert claimed is not None
    assert claimed.attempts == 1
    stuck = db_session.get(Job, claimed.id)
    assert stuck is not None
    stuck.locked_at = utc_now() - timedelta(seconds=120)
    db_session.flush()

    assert jobs.reclaim_expired_leases() >= 1
    dead = jobs.get_by_id(claimed.id)
    assert dead is not None
    assert dead.status == JOB_STATUS_DEAD


def test_fresh_running_lease_not_reaped(db_session: Session) -> None:
    policy = _policy(lease=300.0)
    jobs = PostgresJobQueue(db_session, policy=policy)
    job = _enqueue(db_session, policy=policy, key=f"fresh-lease:{uuid4()}")
    claimed = jobs.claim_next(job_classes=[_HARDENING_CLASS])
    assert claimed is not None
    assert claimed.id == job.id
    # Reaper may reclaim other expired rows; this job must stay RUNNING.
    jobs.reclaim_expired_leases()
    still = jobs.get_by_id(claimed.id)
    assert still is not None
    assert still.status == JOB_STATUS_RUNNING


def test_concurrent_claim_protection(migrated_database_url: str) -> None:
    """Two connections cannot both own the same PENDING job."""
    engine = create_engine(migrated_database_url, future=True)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    key = f"concurrent-claim:{uuid4()}"
    job_class = f"queue.hardening.concurrent.{uuid4().hex[:8]}"
    job_id = None
    try:
        setup = factory()
        try:
            jobs = PostgresJobQueue(setup, policy=_policy())
            record = jobs.enqueue(
                job_class,
                {"artifact_id": str(uuid4())},
                idempotency_key=key,
            )
            job_id = record.id
            setup.commit()
        finally:
            setup.close()

        s1 = factory()
        s2 = factory()
        try:
            q1 = PostgresJobQueue(s1, policy=_policy())
            q2 = PostgresJobQueue(s2, policy=_policy())
            first = q1.claim_next(job_classes=[job_class])
            second = q2.claim_next(job_classes=[job_class])
            assert first is not None
            assert first.id == job_id
            assert second is None
            s1.rollback()
            s2.rollback()
        finally:
            s1.close()
            s2.close()
    finally:
        cleanup = factory()
        try:
            if job_id is not None:
                cleanup.execute(text("DELETE FROM jobs.jobs WHERE id = :id"), {"id": job_id})
                cleanup.commit()
        finally:
            cleanup.close()
        engine.dispose()


def test_no_retry_storm_while_backoff_active(db_session: Session) -> None:
    policy = _policy(max_attempts=5, base=10.0)
    jobs = PostgresJobQueue(db_session, policy=policy)
    job = _enqueue(db_session, policy=policy, key=f"storm:{uuid4()}")
    claimed = jobs.claim_next(job_classes=[_HARDENING_CLASS])
    assert claimed is not None
    assert claimed.id == job.id
    jobs.mark_failed(claimed.id, error=JOB_ERROR_PROVIDER_UNAVAILABLE, retry=True)

    for _ in range(20):
        nxt = jobs.claim_next(job_classes=[_HARDENING_CLASS])
        assert nxt is None

    pending = jobs.get_by_id(job.id)
    assert pending is not None
    assert pending.status == JOB_STATUS_PENDING
    assert pending.attempts == 1


def test_research_provider_retry_preserves_pending_artifact(db_session: Session) -> None:
    seed_fixture_instruments(db_session)
    instruments = InstrumentService(SqlAlchemyInstrumentRepository(db_session))
    instrument = instruments.get_by_symbol("AAPL")
    user = User(email=f"retry-{uuid4().hex[:8]}@example.com")
    db_session.add(user)
    db_session.flush()

    research = SqlAlchemyResearchRepository(db_session)
    artifact = research.create_pending(
        instrument_id=instrument.id,
        horizon=HORIZON_SHORT,
        user_id=user.id,
    )
    jobs = PostgresJobQueue(db_session, policy=_policy(max_attempts=3, base=0.0))
    job = jobs.enqueue(
        JOB_CLASS_RESEARCH_GENERATE,
        {
            "artifact_id": str(artifact.id),
            "instrument_id": str(instrument.id),
            "horizon": HORIZON_SHORT,
            "user_id": str(user.id),
            "symbol": "AAPL",
        },
        idempotency_key=f"research.generate:{artifact.id}",
    )

    class FlakyProvider:
        def __init__(self) -> None:
            self.calls = 0

        def health(self) -> object:
            from atlas.modules.research.domain.models import ResearchProviderHealth

            return ResearchProviderHealth(available=True, source="flaky")

        def generate(self, context: object) -> object:
            self.calls += 1
            if self.calls < 2:
                raise ResearchProviderUnavailableError("transient")
            return FixtureResearchProvider().generate(context)  # type: ignore[arg-type]

    provider = FlakyProvider()
    pipeline = _research_pipeline(db_session, jobs, provider)

    claimed = _force_running(db_session, job.id, attempts=1)
    pipeline.process_job(claimed)
    db_session.expire_all()

    mid_job = jobs.get_by_id(job.id)
    mid_art = research.get_by_id(artifact.id)
    assert mid_job is not None
    assert mid_art is not None
    assert mid_job.status == JOB_STATUS_PENDING
    assert mid_art.status == ARTIFACT_STATUS_PENDING
    assert mid_job.last_error == JOB_ERROR_PROVIDER_UNAVAILABLE

    claimed2 = _force_running(db_session, job.id, attempts=2)
    pipeline.process_job(claimed2)
    db_session.expire_all()

    final_job = jobs.get_by_id(job.id)
    final_art = research.get_by_id(artifact.id)
    assert final_job is not None
    assert final_art is not None
    assert final_job.status == JOB_STATUS_SUCCEEDED
    assert final_art.status == ARTIFACT_STATUS_READY
    assert provider.calls == 2
    assert len(research.list_evidence_for_artifact(artifact.id)) >= 1


def test_research_provider_exhaustion_marks_artifact_failed(db_session: Session) -> None:
    seed_fixture_instruments(db_session)
    instruments = InstrumentService(SqlAlchemyInstrumentRepository(db_session))
    instrument = instruments.get_by_symbol("AAPL")
    user = User(email=f"dead-{uuid4().hex[:8]}@example.com")
    db_session.add(user)
    db_session.flush()

    research = SqlAlchemyResearchRepository(db_session)
    artifact = research.create_pending(
        instrument_id=instrument.id,
        horizon=HORIZON_SHORT,
        user_id=user.id,
    )
    jobs = PostgresJobQueue(db_session, policy=_policy(max_attempts=2, base=0.0))
    job = jobs.enqueue(
        JOB_CLASS_RESEARCH_GENERATE,
        {
            "artifact_id": str(artifact.id),
            "instrument_id": str(instrument.id),
            "horizon": HORIZON_SHORT,
            "user_id": str(user.id),
            "symbol": "AAPL",
        },
        idempotency_key=f"research.generate:{artifact.id}",
    )

    class AlwaysDown:
        def health(self) -> object:
            from atlas.modules.research.domain.models import ResearchProviderHealth

            return ResearchProviderHealth(available=True, source="down")

        def generate(self, context: object) -> object:
            raise ResearchProviderUnavailableError("down")

    pipeline = _research_pipeline(db_session, jobs, AlwaysDown())
    for attempt in (1, 2):
        claimed = _force_running(db_session, job.id, attempts=attempt)
        pipeline.process_job(claimed)

    db_session.expire_all()
    final_job = jobs.get_by_id(job.id)
    final_art = research.get_by_id(artifact.id)
    assert final_job is not None
    assert final_art is not None
    assert final_job.status == JOB_STATUS_DEAD
    assert final_art.status == ARTIFACT_STATUS_FAILED
    assert final_art.body is None
    assert research.list_evidence_for_artifact(artifact.id) == []
