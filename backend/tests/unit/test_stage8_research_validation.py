"""Unit tests for Stage 8 research validation and horizon/provenance rules."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from atlas.modules.research.domain.models import (
    ProposedEvidence,
    ResearchContext,
    ResearchProviderResult,
    ResearchSourceMaterial,
    StructuredInstrumentFacts,
)
from atlas.modules.research.domain.validation import (
    find_prohibited_language,
    validate_research_output,
)
from atlas.shared.horizons import HORIZON_SHORT, InvalidHorizonError, require_horizon


def _context(
    *,
    sources: tuple[ResearchSourceMaterial, ...] | None = None,
    price: str | None = "190.25",
) -> ResearchContext:
    if sources is None:
        material: tuple[ResearchSourceMaterial, ...] = (
            ResearchSourceMaterial(
                source="Fixture Instrument Profile",
                source_type="STRUCTURED_FIELD",
                excerpt="Apple Inc. designs smartphones and computers.",
                source_url="fixture://aapl",
                source_published_at=datetime(2026, 8, 1, tzinfo=UTC),
            ),
        )
    else:
        material = sources
    return ResearchContext(
        instrument_id=uuid4(),
        horizon=HORIZON_SHORT,
        facts=StructuredInstrumentFacts(
            symbol="AAPL",
            name="Apple Inc.",
            instrument_type="EQUITY",
            exchange="NASDAQ",
            currency="USD",
            price=price,
            price_as_of=datetime(2026, 8, 1, tzinfo=UTC),
            quote_source="fixture-dev",
        ),
        sources=material,
    )


def _result(
    body: str,
    evidence: tuple[ProposedEvidence, ...] | None = None,
) -> ResearchProviderResult:
    ctx_sources = _context().sources
    default_evidence = (
        ProposedEvidence(
            source=ctx_sources[0].source,
            source_type=ctx_sources[0].source_type,
            claim_excerpt="Apple Inc. designs smartphones",
            source_url=ctx_sources[0].source_url,
            source_published_at=ctx_sources[0].source_published_at,
        ),
    )
    return ResearchProviderResult(
        body=body,
        evidence=evidence if evidence is not None else default_evidence,
        model_version="fixture-research-dev-v1",
        prompt_version="research-summarise-v0.1",
        input_digest="abc",
    )


def test_horizon_validation() -> None:
    assert require_horizon("SHORT") == "SHORT"
    with pytest.raises(InvalidHorizonError):
        require_horizon("WEEKLY")


def test_prohibited_directive_detection() -> None:
    assert find_prohibited_language("you should buy this stock")
    assert find_prohibited_language("Sell now before the open")
    assert find_prohibited_language("Investors may Hold the name")
    assert find_prohibited_language("enter at 100")
    assert find_prohibited_language("exit at 120")
    assert find_prohibited_language("target price is 200")


def test_prohibited_prediction_detection() -> None:
    assert find_prohibited_language("the shares will rise")
    assert find_prohibited_language("price will fall")
    assert find_prohibited_language("returns are guaranteed")
    assert find_prohibited_language("certain to outperform")
    assert find_prohibited_language("our forecast shows strength")


def test_allowlisted_holdings_language_not_rejected() -> None:
    text = "The company's holdings and shareholders are described in the filing."
    assert find_prohibited_language(text) == []


def test_missing_source_rejection() -> None:
    context = _context(sources=())
    result = ResearchProviderResult(
        body="Some text without sources.",
        evidence=(),
        model_version="m",
        prompt_version="p",
        input_digest="d",
    )
    validation = validate_research_output(result, context)
    assert validation.ok is False
    assert any("no supplied sources" in r for r in validation.reasons)
    assert any("empty Evidence" in r for r in validation.reasons)


def test_evidence_must_match_supplied_source() -> None:
    context = _context()
    result = _result(
        "Descriptive summary without directives.",
        evidence=(
            ProposedEvidence(
                source="Invented News Wire",
                source_type="NEWS",
                claim_excerpt="Something the model made up.",
            ),
        ),
    )
    validation = validate_research_output(result, context)
    assert validation.ok is False
    assert any("not supported by supplied source" in r for r in validation.reasons)


def test_invented_numeric_fields_rejected() -> None:
    context = _context(price="190.25")
    result = _result("The reference price is 999.99 according to nowhere.")
    validation = validate_research_output(result, context)
    assert validation.ok is False
    assert any("numeric claims" in r for r in validation.reasons)


def test_valid_sourced_research_acceptance() -> None:
    context = _context()
    body = (
        "Fixture research summary for AAPL under the short-term lens. "
        "Structured market context shows a reference price of 190.25 USD. "
        "From supplied source Fixture Instrument Profile: "
        "Apple Inc. designs smartphones and computers. "
        "Uncertainty remains; past descriptions do not imply future outcomes."
    )
    validation = validate_research_output(_result(body), context)
    assert validation.ok is True
    assert validation.reasons == ()


def test_directive_in_body_rejects_artifact() -> None:
    context = _context()
    body = "Based on the profile, you should buy AAPL for the short term."
    validation = validate_research_output(_result(body), context)
    assert validation.ok is False


def test_provenance_metadata_required() -> None:
    context = _context()
    result = ResearchProviderResult(
        body="Apple Inc. designs smartphones and computers with price 190.25.",
        evidence=(
            ProposedEvidence(
                source="Fixture Instrument Profile",
                source_type="STRUCTURED_FIELD",
                claim_excerpt="Apple Inc. designs smartphones",
            ),
        ),
        model_version="",
        prompt_version="",
        input_digest="d",
    )
    validation = validate_research_output(result, context)
    assert validation.ok is False
    assert any("model_version" in r for r in validation.reasons)
    assert any("prompt_version" in r for r in validation.reasons)
