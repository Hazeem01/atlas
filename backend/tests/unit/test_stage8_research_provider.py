"""Unit tests for FixtureResearchProvider (D7 engineering fallback)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from atlas.infrastructure.research.fixture_corpus import fixture_sources_for
from atlas.infrastructure.research.fixture_provider import FixtureResearchProvider
from atlas.modules.research.domain.errors import ResearchProviderUnavailableError
from atlas.modules.research.domain.models import (
    ResearchContext,
    StructuredInstrumentFacts,
)
from atlas.modules.research.domain.validation import validate_research_output
from atlas.shared.horizons import HORIZON_LONG, HORIZON_MEDIUM, HORIZON_SHORT


def _ctx(symbol: str, horizon: str) -> ResearchContext:
    sources = fixture_sources_for(symbol, horizon)
    return ResearchContext(
        instrument_id=uuid4(),
        horizon=horizon,
        facts=StructuredInstrumentFacts(
            symbol=symbol,
            name=symbol,
            instrument_type="EQUITY",
            exchange="NASDAQ",
            currency="USD",
            price="100.00",
            price_as_of=datetime(2026, 8, 1, tzinfo=UTC),
            quote_source="fixture-dev",
        ),
        sources=sources,
    )


def test_fixture_provider_produces_valid_research_for_each_horizon() -> None:
    provider = FixtureResearchProvider()
    for horizon in (HORIZON_SHORT, HORIZON_MEDIUM, HORIZON_LONG):
        context = _ctx("AAPL", horizon)
        assert context.sources
        result = provider.generate(context)
        validation = validate_research_output(result, context)
        assert validation.ok, validation.reasons
        assert result.model_version
        assert result.prompt_version
        assert result.evidence


def test_fixture_provider_fail_closed() -> None:
    provider = FixtureResearchProvider()
    provider.set_fail_closed(True)
    assert provider.health().available is False
    with pytest.raises(ResearchProviderUnavailableError):
        provider.generate(_ctx("AAPL", HORIZON_SHORT))


def test_numbers_come_from_structured_facts() -> None:
    provider = FixtureResearchProvider()
    context = _ctx("MSFT", HORIZON_SHORT)
    result = provider.generate(context)
    assert "100.00" in result.body
    # No invented portfolio quantities.
    assert "quantity" not in result.body.lower()
    assert "average cost" not in result.body.lower()
