"""Research generation pipeline executed by the worker (Tech Spec §10.2).

acquire → normalise → evidence extraction → generate → validate → persist

Does not send portfolio holdings, average cost, or private notes to the provider
(D17 remains open). Uses fixture corpus while D7 remains open.
"""

from __future__ import annotations

from uuid import UUID

from atlas.application.instrument_service import InstrumentService
from atlas.application.market_data_service import MarketDataService
from atlas.infrastructure.research.fixture_corpus import fixture_sources_for
from atlas.modules.evidence.domain.errors import EvidenceTemporalError
from atlas.modules.evidence.domain.temporal import validate_source_timestamps
from atlas.modules.evidence.ports import EvidenceRepository
from atlas.modules.jobs import (
    JOB_CLASS_RESEARCH_GENERATE,
    JOB_ERROR_PIPELINE_ERROR,
    JOB_ERROR_PROVIDER_UNAVAILABLE,
    JOB_STATUS_DEAD,
    JOB_STATUS_FAILED,
    JobQueue,
    JobRecord,
)
from atlas.modules.market_data.domain.errors import (
    ProviderUnavailableError,
    QuoteUnavailableError,
)
from atlas.modules.research.domain.egress import assert_safe_research_egress
from atlas.modules.research.domain.errors import (
    ResearchProviderUnavailableError,
)
from atlas.modules.research.domain.models import (
    ResearchArtifactRecord,
    ResearchContext,
    StructuredInstrumentFacts,
)
from atlas.modules.research.domain.status import (
    ARTIFACT_STATUS_FAILED,
    ARTIFACT_STATUS_READY,
    ARTIFACT_STATUS_REJECTED,
)
from atlas.modules.research.domain.validation import validate_research_output
from atlas.modules.research.ports import ResearchProvider, ResearchRepository
from atlas.shared.time import utc_now


class ResearchPipeline:
    """Process research.generate jobs idempotently."""

    def __init__(
        self,
        repository: ResearchRepository,
        evidence: EvidenceRepository,
        instruments: InstrumentService,
        market_data: MarketDataService,
        provider: ResearchProvider,
        jobs: JobQueue,
    ) -> None:
        self._repository = repository
        self._evidence = evidence
        self._instruments = instruments
        self._market_data = market_data
        self._provider = provider
        self._jobs = jobs

    def process_job(self, job: JobRecord) -> None:
        if job.job_class != JOB_CLASS_RESEARCH_GENERATE:
            self._jobs.mark_failed(
                job.id,
                error=f"unsupported job_class {job.job_class}",
                retry=False,
            )
            return

        artifact_id = UUID(str(job.payload["artifact_id"]))
        artifact = self._repository.get_by_id(artifact_id)
        if artifact is None:
            self._jobs.mark_failed(job.id, error="artifact missing", retry=False)
            return

        # Idempotent retry: terminal artifact states complete the job without
        # creating duplicate Evidence.
        if artifact.status == ARTIFACT_STATUS_READY:
            self._jobs.mark_succeeded(job.id)
            return
        if artifact.status in {ARTIFACT_STATUS_REJECTED, ARTIFACT_STATUS_FAILED}:
            self._jobs.mark_succeeded(job.id)
            return

        try:
            self._run_pipeline(artifact_id=artifact_id, artifact=artifact)
            self._jobs.mark_succeeded(job.id)
        except ResearchProviderUnavailableError:
            # Retryable infrastructure/provider failure. Keep the artifact
            # PENDING while the job is re-queued; only terminal job outcomes
            # mark the artifact FAILED (avoids the idempotent short-circuit).
            job_result = self._jobs.mark_failed(
                job.id,
                error=JOB_ERROR_PROVIDER_UNAVAILABLE,
                retry=True,
            )
            if job_result.status in {JOB_STATUS_DEAD, JOB_STATUS_FAILED}:
                self._repository.mark_failed(
                    artifact_id,
                    validation_errors={"reason": "provider_unavailable"},
                    generated_at=utc_now(),
                )
        except Exception:  # noqa: BLE001 — worker must not crash the loop
            # Persist only safe reason codes — never raw exception text (paths/secrets).
            # Unknown pipeline errors are permanent for this attempt budget.
            self._repository.mark_failed(
                artifact_id,
                validation_errors={"reason": "pipeline_error"},
                generated_at=utc_now(),
            )
            self._jobs.mark_failed(
                job.id,
                error=JOB_ERROR_PIPELINE_ERROR,
                retry=False,
            )

    def _run_pipeline(self, *, artifact_id: UUID, artifact: ResearchArtifactRecord) -> None:
        # Derive identity from the persisted artifact — never trust job payload fields.
        instrument_id = artifact.instrument_id
        horizon = artifact.horizon
        instrument = self._instruments.get_by_id(instrument_id)

        sources = fixture_sources_for(instrument.symbol, horizon)
        if not sources:
            self._repository.mark_failed(
                artifact_id,
                validation_errors={
                    "reason": "sources_unavailable",
                    "detail": (
                        f"No fixture research corpus for {instrument.symbol}/{horizon}. "
                        "D7 corpus remains open; this is not a fabricated source."
                    ),
                },
                generated_at=utc_now(),
            )
            return

        price: str | None = None
        price_as_of = None
        quote_source: str | None = None
        try:
            quote = self._market_data.get_quote(instrument.symbol)
            price = format(quote.price, "f")
            price_as_of = quote.as_of
            quote_source = quote.source
        except (QuoteUnavailableError, ProviderUnavailableError):
            # Quote enrichment is optional; research may still use text sources.
            price = None

        facts = StructuredInstrumentFacts(
            symbol=instrument.symbol,
            name=instrument.name,
            instrument_type=instrument.instrument_type,
            exchange=instrument.exchange,
            currency=instrument.currency,
            price=price,
            price_as_of=price_as_of,
            quote_source=quote_source,
        )
        context = ResearchContext(
            instrument_id=instrument.id,
            horizon=horizon,
            facts=facts,
            sources=sources,
        )
        assert_safe_research_egress(context)

        result = self._provider.generate(context)
        validation = validate_research_output(result, context)
        generated_at = utc_now()

        if not validation.ok:
            self._repository.mark_rejected(
                artifact_id,
                validation_errors={"reasons": list(validation.reasons)},
                model_version=result.model_version,
                prompt_version=result.prompt_version,
                input_digest=result.input_digest,
                generated_at=generated_at,
            )
            return

        # NFR-13 look-ahead gate, applied to the whole Evidence set before any
        # row is written so a single bad source cannot leave a half-populated
        # READY artifact. The repository re-checks as defence in depth.
        temporal_reasons: list[str] = []
        for item in result.evidence:
            try:
                validate_source_timestamps(
                    source_published_at=item.source_published_at,
                    captured_at=generated_at,
                )
            except EvidenceTemporalError as exc:
                temporal_reasons.append(f"{exc.reason}:{item.source}")

        if temporal_reasons:
            self._repository.mark_rejected(
                artifact_id,
                validation_errors={"reasons": temporal_reasons},
                model_version=result.model_version,
                prompt_version=result.prompt_version,
                input_digest=result.input_digest,
                generated_at=generated_at,
            )
            return

        evidence_ids: list[UUID] = []
        for item in result.evidence:
            record = self._evidence.create(
                source=item.source,
                source_type=item.source_type,
                claim_excerpt=item.claim_excerpt,
                captured_at=generated_at,
                source_url=item.source_url,
                source_published_at=item.source_published_at,
                instrument_id=instrument.id,
                horizon=horizon,
                generated_artifact_id=artifact_id,
                model_version=result.model_version,
                prompt_version=result.prompt_version,
            )
            evidence_ids.append(record.id)

        self._repository.mark_ready(
            artifact_id,
            body=result.body,
            model_version=result.model_version,
            prompt_version=result.prompt_version,
            input_digest=result.input_digest,
            generated_at=generated_at,
            evidence_ids=evidence_ids,
        )
