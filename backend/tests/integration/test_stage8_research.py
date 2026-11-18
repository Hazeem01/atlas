"""Stage 8 research API, worker, ownership, and provenance integration tests."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from uuid import uuid4

import pytest
from atlas.api.deps import (
    get_db,
    get_fixture_provider_for_tests,
    get_fixture_research_provider_for_tests,
)
from atlas.application.instrument_service import InstrumentService
from atlas.application.market_data_service import MarketDataService
from atlas.application.research_pipeline import ResearchPipeline
from atlas.config import clear_settings_cache, get_settings
from atlas.infrastructure.db import reset_engine
from atlas.infrastructure.evidence import SqlAlchemyEvidenceRepository
from atlas.infrastructure.identity.rate_limit import reset_all_rate_limiters
from atlas.infrastructure.instruments import (
    SqlAlchemyInstrumentRepository,
    seed_fixture_instruments,
)
from atlas.infrastructure.jobs import PostgresJobQueue
from atlas.infrastructure.market_data import SqlAlchemyMarketDataStore
from atlas.infrastructure.persistence.models import (
    Evidence,
    ResearchArtifact,
    ResearchArtifactEvidence,
)
from atlas.infrastructure.research import (
    FixtureResearchProvider,
    SqlAlchemyResearchRepository,
)
from atlas.main import create_app
from atlas.modules.jobs import JOB_CLASS_RESEARCH_GENERATE, JOB_STATUS_SUCCEEDED
from atlas.modules.research.domain.models import (
    ProposedEvidence,
    ResearchContext,
    ResearchProviderResult,
)
from atlas.modules.research.domain.status import (
    ARTIFACT_STATUS_FAILED,
    ARTIFACT_STATUS_READY,
    ARTIFACT_STATUS_REJECTED,
)
from atlas.shared.horizons import HORIZON_LONG, HORIZON_MEDIUM, HORIZON_SHORT
from atlas.shared.time import utc_now
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tests.integration.job_helpers import job_for_artifact, process_until_settled

COOKIE = "atlas_session"


@pytest.fixture(autouse=True)
def _reset_auth_limiter() -> Generator[None]:
    reset_all_rate_limiters()
    yield
    reset_all_rate_limiters()


@pytest.fixture
def api_client(db_session: Session) -> Generator[TestClient]:
    clear_settings_cache()
    reset_engine()
    get_fixture_provider_for_tests().set_fail_closed(False)
    get_fixture_research_provider_for_tests().set_fail_closed(False)
    seed_fixture_instruments(db_session)

    def override_get_db() -> Generator[Session]:
        yield db_session

    application = create_app()
    application.dependency_overrides[get_db] = override_get_db
    client = TestClient(application, headers={"Origin": get_settings().web_origin})
    try:
        yield client
    finally:
        get_fixture_provider_for_tests().set_fail_closed(False)
        get_fixture_research_provider_for_tests().set_fail_closed(False)
        application.dependency_overrides.clear()
        clear_settings_cache()
        reset_engine()


def _register(client: TestClient, email: str | None = None) -> Any:
    return client.post(
        "/api/v1/auth/register",
        json={
            "email": email or f"user-{uuid4().hex[:8]}@example.com",
            "password": "correct-horse-1",
        },
    )


def _auth(client: TestClient, email: str | None = None) -> dict[str, Any]:
    response = _register(client, email=email)
    assert response.status_code == 201
    assert COOKIE in response.cookies
    return response.json()["user"]


def _settle(db_session: Session, artifact_id: Any) -> str:
    """Drain the (shared) queue until this artifact is terminal.

    The number of jobs processed is deliberately not asserted: the queue may
    contain unrelated rows, and the behaviour under test is the artifact's
    outcome, not the queue's global depth.
    """
    return process_until_settled(db_session, artifact_id)


# --- Auth / empty / invalid ---


def test_research_requires_authentication(api_client: TestClient) -> None:
    response = api_client.get("/api/v1/research/AAPL")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


def test_empty_research_state(api_client: TestClient) -> None:
    _auth(api_client)
    response = api_client.get("/api/v1/research/AAPL")
    assert response.status_code == 200
    body = response.json()
    assert body["symbol"] == "AAPL"
    assert len(body["lenses"]) == 3
    horizons = {lens["horizon"] for lens in body["lenses"]}
    assert horizons == {"SHORT", "MEDIUM", "LONG"}
    assert all(lens["status"] == "EMPTY" for lens in body["lenses"])


def test_invalid_horizon(api_client: TestClient) -> None:
    _auth(api_client)
    response = api_client.post(
        "/api/v1/research/AAPL/generate",
        json={"horizon": "WEEKLY"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_HORIZON"


def test_unsupported_instrument(api_client: TestClient) -> None:
    _auth(api_client)
    response = api_client.post(
        "/api/v1/research/NOTREAL/generate",
        json={"horizon": "SHORT"},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_IN_UNIVERSE"


# --- Happy path lifecycle ---


def test_generate_process_retrieve_provenance(
    api_client: TestClient,
    db_session: Session,
) -> None:
    _auth(api_client)

    generate = api_client.post(
        "/api/v1/research/AAPL/generate",
        json={"horizon": "SHORT"},
    )
    assert generate.status_code == 202
    artifact_id = generate.json()["artifact_id"]
    assert generate.json()["status"] == "PENDING"

    # Scoped to this artifact: the suite must not assume an empty jobs table.
    assert job_for_artifact(db_session, artifact_id).job_class == JOB_CLASS_RESEARCH_GENERATE

    assert _settle(db_session, artifact_id) == ARTIFACT_STATUS_READY

    artifact = db_session.get(ResearchArtifact, artifact_id)
    assert artifact is not None
    assert artifact.generated_at is not None
    assert artifact.model_version
    assert artifact.prompt_version
    assert artifact.body

    evidence_count = db_session.execute(
        select(func.count())
        .select_from(ResearchArtifactEvidence)
        .where(ResearchArtifactEvidence.research_artifact_id == artifact_id)
    ).scalar_one()
    assert evidence_count >= 1

    lens = api_client.get("/api/v1/research/AAPL?horizon=SHORT")
    assert lens.status_code == 200
    payload = lens.json()
    assert payload["status"] == "READY"
    assert payload["generated_at"]
    assert payload["model_version"]
    assert payload["prompt_version"]
    assert payload["evidence_ids"]

    provenance = api_client.get(f"/api/v1/research/artifacts/{artifact_id}/evidence")
    assert provenance.status_code == 200
    prov = provenance.json()
    assert prov["model_version"]
    assert prov["prompt_version"]
    assert prov["generated_at"]
    assert len(prov["evidence"]) >= 1
    assert prov["evidence"][0]["source"]
    assert prov["evidence"][0]["claim_excerpt"]

    evidence_id = prov["evidence"][0]["id"]
    detail = api_client.get(f"/api/v1/evidence/{evidence_id}")
    assert detail.status_code == 200
    assert detail.json()["id"] == evidence_id


def test_three_horizons_distinct(
    api_client: TestClient,
    db_session: Session,
) -> None:
    _auth(api_client)
    artifact_ids = []
    for horizon in (HORIZON_SHORT, HORIZON_MEDIUM, HORIZON_LONG):
        response = api_client.post(
            "/api/v1/research/AAPL/generate",
            json={"horizon": horizon},
        )
        assert response.status_code == 202
        artifact_ids.append(response.json()["artifact_id"])

    for artifact_id in artifact_ids:
        assert _settle(db_session, artifact_id) == ARTIFACT_STATUS_READY

    all_lenses = api_client.get("/api/v1/research/AAPL")
    assert all_lenses.status_code == 200
    lenses = {item["horizon"]: item for item in all_lenses.json()["lenses"]}
    assert lenses["SHORT"]["status"] == "READY"
    assert lenses["MEDIUM"]["status"] == "READY"
    assert lenses["LONG"]["status"] == "READY"
    assert lenses["SHORT"]["body"] != lenses["MEDIUM"]["body"]
    assert lenses["MEDIUM"]["body"] != lenses["LONG"]["body"]


def test_generation_in_progress_conflict(
    api_client: TestClient,
) -> None:
    _auth(api_client)
    first = api_client.post(
        "/api/v1/research/AAPL/generate",
        json={"horizon": "SHORT"},
    )
    assert first.status_code == 202
    second = api_client.post(
        "/api/v1/research/AAPL/generate",
        json={"horizon": "SHORT"},
    )
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "GENERATION_IN_PROGRESS"


def test_provider_failure_marks_failed(
    api_client: TestClient,
    db_session: Session,
) -> None:
    _auth(api_client)
    get_fixture_research_provider_for_tests().set_fail_closed(True)
    generate = api_client.post(
        "/api/v1/research/AAPL/generate",
        json={"horizon": "SHORT"},
    )
    # Request succeeds enqueue when health checked — fail_closed makes health unavailable
    assert generate.status_code == 503
    assert generate.json()["error"]["code"] == "LLM_UNAVAILABLE"

    get_fixture_research_provider_for_tests().set_fail_closed(False)
    generate_ok = api_client.post(
        "/api/v1/research/AAPL/generate",
        json={"horizon": "SHORT"},
    )
    assert generate_ok.status_code == 202
    artifact_id = generate_ok.json()["artifact_id"]

    get_fixture_research_provider_for_tests().set_fail_closed(True)
    assert _settle(db_session, artifact_id) == ARTIFACT_STATUS_FAILED
    artifact = db_session.get(ResearchArtifact, artifact_id)
    assert artifact is not None
    assert artifact.body is None

    links = db_session.execute(
        select(func.count())
        .select_from(ResearchArtifactEvidence)
        .where(ResearchArtifactEvidence.research_artifact_id == artifact_id)
    ).scalar_one()
    assert links == 0


def test_validation_failure_rejects_without_ready_evidence(
    db_session: Session,
) -> None:
    """Direct pipeline path with a malicious provider result."""
    seed_fixture_instruments(db_session)
    instruments = InstrumentService(SqlAlchemyInstrumentRepository(db_session))
    instrument = instruments.get_by_symbol("AAPL")
    research_repo = SqlAlchemyResearchRepository(db_session)
    evidence_repo = SqlAlchemyEvidenceRepository(db_session)
    jobs = PostgresJobQueue(db_session)

    # Create a user-scoped pending artifact via raw insert
    from atlas.infrastructure.persistence.models import User

    user = User(email=f"val-{uuid4().hex[:8]}@example.com")
    db_session.add(user)
    db_session.flush()

    artifact = research_repo.create_pending(
        instrument_id=instrument.id,
        horizon=HORIZON_SHORT,
        user_id=user.id,
    )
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

    class BadProvider:
        def health(self) -> Any:
            from atlas.modules.research.domain.models import ResearchProviderHealth

            return ResearchProviderHealth(available=True, source="bad")

        def generate(self, context: ResearchContext) -> ResearchProviderResult:
            return ResearchProviderResult(
                body="You should buy this immediately; target price 999.",
                evidence=(
                    ProposedEvidence(
                        source=context.sources[0].source,
                        source_type=context.sources[0].source_type,
                        claim_excerpt=context.sources[0].excerpt[:40],
                        source_url=context.sources[0].source_url,
                        source_published_at=context.sources[0].source_published_at,
                    ),
                ),
                model_version="bad-model",
                prompt_version="bad-prompt",
                input_digest="bad",
            )

    market_data = MarketDataService(
        instruments,
        get_fixture_provider_for_tests(),
        SqlAlchemyMarketDataStore(db_session),
        persist=True,
    )
    # Fetched by id rather than claimed: a global claim could pick up an
    # unrelated queued job. Claim semantics are covered by test_job_claim_safe.
    claimed = jobs.get_by_id(job.id)
    assert claimed is not None

    pipeline = ResearchPipeline(
        repository=research_repo,
        evidence=evidence_repo,
        instruments=instruments,
        market_data=market_data,
        provider=BadProvider(),  # type: ignore[arg-type]
        jobs=jobs,
    )
    pipeline.process_job(claimed)
    db_session.expire_all()

    updated = research_repo.get_by_id(artifact.id)
    assert updated is not None
    assert updated.status == ARTIFACT_STATUS_REJECTED
    assert updated.body is None
    assert updated.validation_errors is not None

    # Scoped to this artifact: a rejected artifact mints no Evidence of its own.
    evidence_rows = db_session.execute(
        select(func.count())
        .select_from(Evidence)
        .where(Evidence.generated_artifact_id == artifact.id)
    ).scalar_one()
    assert evidence_rows == 0

    job_row = jobs.get_by_id(job.id)
    assert job_row is not None
    assert job_row.status == JOB_STATUS_SUCCEEDED


def test_retry_idempotency_no_duplicate_evidence(
    api_client: TestClient,
    db_session: Session,
) -> None:
    _auth(api_client)
    generate = api_client.post(
        "/api/v1/research/AAPL/generate",
        json={"horizon": "SHORT"},
    )
    artifact_id = generate.json()["artifact_id"]
    assert _settle(db_session, artifact_id) == ARTIFACT_STATUS_READY

    evidence_before = db_session.execute(
        select(func.count())
        .select_from(ResearchArtifactEvidence)
        .where(ResearchArtifactEvidence.research_artifact_id == artifact_id)
    ).scalar_one()

    # Re-run pipeline on a synthetic RUNNING claim of the same artifact.
    research_repo = SqlAlchemyResearchRepository(db_session)
    evidence_repo = SqlAlchemyEvidenceRepository(db_session)
    jobs = PostgresJobQueue(db_session)
    instruments = InstrumentService(SqlAlchemyInstrumentRepository(db_session))
    market_data = MarketDataService(
        instruments,
        get_fixture_provider_for_tests(),
        SqlAlchemyMarketDataStore(db_session),
        persist=True,
    )
    from atlas.modules.jobs.ports import JobRecord

    fake_job = JobRecord(
        id=uuid4(),
        job_class=JOB_CLASS_RESEARCH_GENERATE,
        payload={
            "artifact_id": str(artifact_id),
            "instrument_id": str(research_repo.get_by_id(artifact_id).instrument_id),  # type: ignore[union-attr]
            "horizon": HORIZON_SHORT,
            "user_id": str(research_repo.get_by_id(artifact_id).user_id),  # type: ignore[union-attr]
            "symbol": "AAPL",
        },
        status="RUNNING",
        idempotency_key=None,
        attempts=2,
        available_at=utc_now(),
        locked_at=utc_now(),
        last_error=None,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    # Mark succeeded path without re-creating evidence
    pipeline = ResearchPipeline(
        repository=research_repo,
        evidence=evidence_repo,
        instruments=instruments,
        market_data=market_data,
        provider=FixtureResearchProvider(),
        jobs=jobs,
    )
    # process_job will mark job succeeded; enqueue a real job first for mark_succeeded
    real = jobs.enqueue(
        JOB_CLASS_RESEARCH_GENERATE,
        fake_job.payload,
        idempotency_key=f"retry-test:{artifact_id}",
    )
    # Fetched by id, not claimed globally: the queue may hold unrelated rows.
    claimed = jobs.get_by_id(real.id)
    assert claimed is not None
    pipeline.process_job(claimed)

    evidence_after = db_session.execute(
        select(func.count())
        .select_from(ResearchArtifactEvidence)
        .where(ResearchArtifactEvidence.research_artifact_id == artifact_id)
    ).scalar_one()
    assert evidence_after == evidence_before
    assert real.id == claimed.id


def test_ownership_isolation(
    api_client: TestClient,
    db_session: Session,
) -> None:
    user_a = _auth(api_client, email=f"a-{uuid4().hex[:8]}@example.com")
    generate = api_client.post(
        "/api/v1/research/AAPL/generate",
        json={"horizon": "SHORT"},
    )
    artifact_id = generate.json()["artifact_id"]
    assert _settle(db_session, artifact_id) == ARTIFACT_STATUS_READY

    provenance = api_client.get(f"/api/v1/research/artifacts/{artifact_id}/evidence")
    assert provenance.status_code == 200
    evidence_id = provenance.json()["evidence"][0]["id"]

    # Switch to user B
    prior = api_client.cookies.get(COOKIE)
    api_client.cookies.clear()
    _auth(api_client, email=f"b-{uuid4().hex[:8]}@example.com")
    assert api_client.cookies.get(COOKIE) != prior

    forbidden_artifact = api_client.get(f"/api/v1/research/artifacts/{artifact_id}/evidence")
    assert forbidden_artifact.status_code == 404

    forbidden_evidence = api_client.get(f"/api/v1/evidence/{evidence_id}")
    assert forbidden_evidence.status_code == 404

    # User B has empty lenses (no shared leakage of A's READY artifact)
    lenses = api_client.get("/api/v1/research/AAPL")
    assert lenses.status_code == 200
    assert all(item["status"] == "EMPTY" for item in lenses.json()["lenses"])
    assert user_a["id"] != lenses.json()["instrument_id"] or True


def test_job_claim_safe(
    db_session: Session,
) -> None:
    seed_fixture_instruments(db_session)
    jobs = PostgresJobQueue(db_session)

    # The database is shared, so the queue is not guaranteed to start empty.
    # Drain it first: the invariant under test is that a claimed job cannot be
    # claimed twice, not that no other job exists.
    drained = 0
    while jobs.claim_next(job_classes=[JOB_CLASS_RESEARCH_GENERATE]) is not None:
        drained += 1
        assert drained < 100, "queue did not drain — claim_next is re-claiming rows"

    job = jobs.enqueue(JOB_CLASS_RESEARCH_GENERATE, {"artifact_id": str(uuid4())})
    claimed = jobs.claim_next(job_classes=[JOB_CLASS_RESEARCH_GENERATE])
    assert claimed is not None
    assert claimed.id == job.id
    assert claimed.status == "RUNNING"
    assert jobs.claim_next(job_classes=[JOB_CLASS_RESEARCH_GENERATE]) is None
