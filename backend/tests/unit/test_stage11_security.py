"""Unit tests for Stage 11 security helpers."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from atlas.config import Settings, clear_settings_cache
from atlas.infrastructure.logging import RedactingFilter
from atlas.modules.research.domain.egress import (
    ResearchEgressViolation,
    assert_safe_research_egress,
)
from atlas.modules.research.domain.models import (
    ResearchContext,
    ResearchSourceMaterial,
    StructuredInstrumentFacts,
)


def test_redacting_filter_scrubs_secrets() -> None:
    filt = RedactingFilter()
    record = __import__("logging").LogRecord(
        name="test",
        level=20,
        pathname=__file__,
        lineno=1,
        msg="login password=super-secret atlas_session=tok123",
        args=(),
        exc_info=None,
    )
    assert filt.filter(record) is True
    assert "super-secret" not in record.getMessage()
    assert "tok123" not in record.getMessage()
    assert "[REDACTED]" in record.getMessage()


def test_research_egress_allows_clean_context() -> None:
    context = ResearchContext(
        instrument_id=uuid4(),
        horizon="SHORT",
        facts=StructuredInstrumentFacts(
            symbol="AAPL",
            name="Apple Inc",
            instrument_type="EQUITY",
            exchange="NASDAQ",
            currency="USD",
            price="100",
            price_as_of=datetime.now(UTC),
            quote_source="fixture-dev",
        ),
        sources=(
            ResearchSourceMaterial(
                source="Fixture note",
                source_type="fixture",
                excerpt="Revenue grew.",
                source_url="https://example.com",
            ),
        ),
    )
    assert_safe_research_egress(context)


def test_research_egress_rejects_cost_basis_marker() -> None:
    context = ResearchContext(
        instrument_id=uuid4(),
        horizon="SHORT",
        facts=StructuredInstrumentFacts(
            symbol="AAPL",
            name="Apple Inc",
            instrument_type="EQUITY",
            exchange="NASDAQ",
            currency="USD",
        ),
        sources=(
            ResearchSourceMaterial(
                source="Leak",
                source_type="fixture",
                excerpt="User average_cost should never appear",
            ),
        ),
    )
    with pytest.raises(ResearchEgressViolation):
        assert_safe_research_egress(context)


def test_production_requires_session_secret() -> None:
    clear_settings_cache()
    with pytest.raises(RuntimeError, match="SESSION_SECRET"):
        _ = Settings(APP_ENV="production").resolved_session_secret
    clear_settings_cache()
