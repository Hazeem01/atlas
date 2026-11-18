"""Background worker entrypoint — Postgres job processing (Tech Spec §17).

Processes research.generate jobs. Shares code and database with the API.
No Redis. No microservices.
"""

from __future__ import annotations

import argparse
import logging
import time

from sqlalchemy.orm import Session, sessionmaker

from atlas.application.instrument_service import InstrumentService
from atlas.application.market_data_service import MarketDataService
from atlas.application.research_pipeline import ResearchPipeline
from atlas.config import get_settings
from atlas.infrastructure.db import get_engine
from atlas.infrastructure.evidence import SqlAlchemyEvidenceRepository
from atlas.infrastructure.instruments import SqlAlchemyInstrumentRepository
from atlas.infrastructure.jobs import PostgresJobQueue
from atlas.infrastructure.logging import configure_logging
from atlas.infrastructure.market_data import (
    SqlAlchemyMarketDataStore,
    create_market_data_provider,
)
from atlas.infrastructure.research import (
    FixtureResearchProvider,
    SqlAlchemyResearchRepository,
)
from atlas.modules.jobs import JOB_CLASS_RESEARCH_GENERATE, JobQueuePolicy

logger = logging.getLogger(__name__)


def build_pipeline(
    session: Session,
    provider: FixtureResearchProvider,
    *,
    policy: JobQueuePolicy | None = None,
) -> ResearchPipeline:
    """Build the research pipeline for one session.

    The market-data provider comes from the shared configuration boundary, so
    the worker can never diverge from the API's provider selection or miss a
    configuration-only rollback to fixtures.
    """
    settings = get_settings()
    queue_policy = policy or JobQueuePolicy.from_settings(settings)
    instruments = InstrumentService(SqlAlchemyInstrumentRepository(session))
    market_data = MarketDataService(
        instruments,
        create_market_data_provider(settings),
        SqlAlchemyMarketDataStore(session),
        persist=True,
        quote_cache_ttl_seconds=settings.market_data_quote_cache_ttl_seconds,
    )
    return ResearchPipeline(
        repository=SqlAlchemyResearchRepository(session),
        evidence=SqlAlchemyEvidenceRepository(session),
        instruments=instruments,
        market_data=market_data,
        provider=provider,
        jobs=PostgresJobQueue(session, policy=queue_policy),
    )


def process_one(
    session: Session,
    provider: FixtureResearchProvider | None = None,
    *,
    policy: JobQueuePolicy | None = None,
    commit_lease: bool = False,
) -> bool:
    """Claim and process a single research job. Returns True if work was done.

    When ``commit_lease`` is True (production worker), the claim is committed
    before pipeline work so a crash leaves a durable RUNNING row that the
    reaper can recover. Tests keep the default (False) so the surrounding
    transaction remains hermetic.
    """
    settings = get_settings()
    queue_policy = policy or JobQueuePolicy.from_settings(settings)
    provider = provider or FixtureResearchProvider()
    jobs = PostgresJobQueue(session, policy=queue_policy)
    jobs.reclaim_expired_leases()
    job = jobs.claim_next(job_classes=[JOB_CLASS_RESEARCH_GENERATE])
    if job is None:
        return False
    if commit_lease:
        session.commit()
    pipeline = build_pipeline(session, provider, policy=queue_policy)
    pipeline.process_job(job)
    return True


def run_worker(*, once: bool = False, poll_seconds: float = 1.0) -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    engine = get_engine()
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    provider = FixtureResearchProvider()
    policy = JobQueuePolicy.from_settings(settings)

    logger.info("Atlas worker started (job_class=%s)", JOB_CLASS_RESEARCH_GENERATE)
    while True:
        session = factory()
        try:
            worked = process_one(
                session,
                provider,
                policy=policy,
                commit_lease=True,
            )
            session.commit()
        except Exception:
            session.rollback()
            logger.exception("Worker iteration failed")
            worked = False
        finally:
            session.close()

        if once:
            return
        if not worked:
            time.sleep(poll_seconds)


def main() -> None:
    parser = argparse.ArgumentParser(description="Atlas background worker")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Process at most one job then exit",
    )
    parser.add_argument(
        "--poll",
        type=float,
        default=1.0,
        help="Idle poll interval in seconds (default: 1.0)",
    )
    args = parser.parse_args()
    run_worker(once=args.once, poll_seconds=args.poll)


if __name__ == "__main__":
    main()
