"""LLM / research-provider egress guard (Stage 11 / D17 fallback).

Research context must never include portfolio holdings, average cost, or
private notes. This is defence in depth — the pipeline already builds context
from instrument facts + fixture sources only.
"""

from __future__ import annotations

from atlas.modules.research.domain.models import ResearchContext

# Markers that must never appear in provider-bound context text.
_FORBIDDEN_SUBSTRINGS = (
    "average_cost",
    "average cost",
    "cost_basis",
    "cost basis",
    "holding_quantity",
    "portfolio_holding",
    "private_note",
    "note_body",
)


class ResearchEgressViolation(RuntimeError):
    """Raised when research context appears to contain forbidden user private data."""


def assert_safe_research_egress(context: ResearchContext) -> None:
    """Fail closed if context serialisation contains denylisted private-data markers."""
    facts = context.facts
    parts = [
        context.horizon,
        facts.symbol,
        facts.name,
        facts.instrument_type,
        facts.exchange or "",
        facts.currency,
        facts.price or "",
        facts.quote_source or "",
    ]
    for source in context.sources:
        parts.extend(
            [
                source.source,
                source.source_type,
                source.source_url or "",
                source.excerpt,
            ]
        )
    blob = " ".join(parts).lower()
    for marker in _FORBIDDEN_SUBSTRINGS:
        if marker in blob:
            msg = f"research egress denylist hit: {marker}"
            raise ResearchEgressViolation(msg)
