"""Fixture ResearchProvider — deterministic sourced summarisation (D7/D17 open).

This adapter does NOT call a production LLM. It builds cautious interpretive
text only from supplied ResearchContext sources and structured facts.
LLM_PROVIDER=fake selects this adapter. It is not a production research corpus.
"""

from __future__ import annotations

import hashlib
import json

from atlas.infrastructure.research.fixture_corpus import FIXTURE_CORPUS_SOURCE
from atlas.modules.research.domain.errors import ResearchProviderUnavailableError
from atlas.modules.research.domain.models import (
    ProposedEvidence,
    ResearchContext,
    ResearchProviderHealth,
    ResearchProviderResult,
)
from atlas.shared.horizons import HORIZON_LONG, HORIZON_MEDIUM, HORIZON_SHORT

FIXTURE_MODEL_VERSION = "fixture-research-dev-v1"
FIXTURE_PROMPT_VERSION = "research-summarise-v0.1"

_HORIZON_LABEL = {
    HORIZON_SHORT: "short-term (1–20 trading days)",
    HORIZON_MEDIUM: "medium-term (1–6 months)",
    HORIZON_LONG: "long-term (1+ years)",
}


class FixtureResearchProvider:
    """Deterministic ResearchProvider for development and CI.

    Fail-closed mode simulates provider outages for tests.
    """

    def __init__(self) -> None:
        self._fail_closed = False

    def set_fail_closed(self, value: bool) -> None:
        self._fail_closed = value

    def health(self) -> ResearchProviderHealth:
        if self._fail_closed:
            return ResearchProviderHealth(
                available=False,
                source=FIXTURE_CORPUS_SOURCE,
                detail="fail-closed test mode",
            )
        return ResearchProviderHealth(
            available=True,
            source=FIXTURE_CORPUS_SOURCE,
            detail="development fixture provider — not production LLM",
        )

    def generate(self, context: ResearchContext) -> ResearchProviderResult:
        if self._fail_closed:
            raise ResearchProviderUnavailableError(
                "Fixture research provider is fail-closed (simulated outage)."
            )
        if not context.sources:
            raise ResearchProviderUnavailableError(
                "No supplied source material for research generation."
            )

        digest = self._digest(context)
        evidence = tuple(self._evidence_from_source(source) for source in context.sources)
        body = self._build_body(context)
        return ResearchProviderResult(
            body=body,
            evidence=evidence,
            model_version=FIXTURE_MODEL_VERSION,
            prompt_version=FIXTURE_PROMPT_VERSION,
            input_digest=digest,
        )

    def _evidence_from_source(self, source: object) -> ProposedEvidence:
        # Local import typing avoided — source is ResearchSourceMaterial
        from atlas.modules.research.domain.models import ResearchSourceMaterial

        assert isinstance(source, ResearchSourceMaterial)
        # Use a contiguous excerpt substring so validation can verify support.
        excerpt = source.excerpt.strip()
        claim = excerpt if len(excerpt) <= 280 else excerpt[:277].rstrip() + "..."
        # Prefer a mid-length claim that is still a substring.
        if len(excerpt) > 80:
            claim = excerpt[:80].rstrip()
            # Ensure claim remains a substring (it is a prefix).
        return ProposedEvidence(
            source=source.source,
            source_type=source.source_type,
            claim_excerpt=claim,
            source_url=source.source_url,
            source_published_at=source.source_published_at,
        )

    def _build_body(self, context: ResearchContext) -> str:
        facts = context.facts
        label = _HORIZON_LABEL.get(context.horizon, context.horizon)
        parts: list[str] = [
            (
                f"Fixture research summary for {facts.symbol} ({facts.name}) "
                f"under the {label} lens. This is development/test sourced "
                f"summarisation only — not a production research corpus, and "
                f"not investment advice."
            ),
        ]
        if facts.price is not None and facts.price_as_of is not None:
            parts.append(
                f"Structured market context from the supplied fixture quote shows "
                f"a reference price of {facts.price} {facts.currency} as of the "
                f"supplied quote timestamp "
                f"(source: {facts.quote_source or 'fixture'}). "
                f"This is delayed/EOD fixture data, not a live price."
            )
        for source in context.sources:
            parts.append(
                f"From supplied source {source.source} ({source.source_type}): {source.excerpt}"
            )
        parts.append(
            "Interpretation is limited to the supplied material. Information not "
            "present in those sources is unavailable and is not inferred. "
            "Uncertainty remains; past or structured descriptions do not imply "
            "future outcomes."
        )
        return "\n\n".join(parts)

    def _digest(self, context: ResearchContext) -> str:
        payload = {
            "instrument_id": str(context.instrument_id),
            "horizon": context.horizon,
            "symbol": context.facts.symbol,
            "sources": [
                {
                    "source": s.source,
                    "type": s.source_type,
                    "excerpt": s.excerpt,
                    "url": s.source_url,
                    "published": (
                        s.source_published_at.isoformat() if s.source_published_at else None
                    ),
                }
                for s in context.sources
            ],
            "price": context.facts.price,
        }
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()
