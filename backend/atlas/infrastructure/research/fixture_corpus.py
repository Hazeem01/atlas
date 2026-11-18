"""Development/test research corpus fallback (D7 open).

This is an explicit engineering fixture — NOT the production AI corpus.
D7 (AI corpus / licensing) remains unresolved. Do not treat these snippets
as SEC filings, licensed news, or a production research feed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final

from atlas.modules.research.domain.models import ResearchSourceMaterial
from atlas.shared.horizons import HORIZON_LONG, HORIZON_MEDIUM, HORIZON_SHORT

FIXTURE_CORPUS_SOURCE: Final = "fixture-research-dev"


@dataclass(frozen=True, slots=True)
class _FixtureSnippet:
    source: str
    source_type: str
    excerpt: str
    source_url: str | None
    published_at: datetime
    horizons: frozenset[str]


# Deterministic as-of timestamps for provenance tests (not "current").
_AS_OF = datetime(2026, 8, 1, 16, 0, tzinfo=UTC)

_ALL = frozenset({HORIZON_SHORT, HORIZON_MEDIUM, HORIZON_LONG})
_SHORT = frozenset({HORIZON_SHORT})
_MEDIUM = frozenset({HORIZON_MEDIUM, HORIZON_LONG})
_LONG = frozenset({HORIZON_LONG})

_SNIPPETS: Final[dict[str, tuple[_FixtureSnippet, ...]]] = {
    "AAPL": (
        _FixtureSnippet(
            source="Fixture Instrument Profile",
            source_type="STRUCTURED_FIELD",
            excerpt=(
                "Apple Inc. designs, manufactures, and markets smartphones, "
                "personal computers, tablets, wearables, and accessories."
            ),
            source_url="fixture://instruments/AAPL/profile",
            published_at=_AS_OF,
            horizons=_ALL,
        ),
        _FixtureSnippet(
            source="Fixture Price Context",
            source_type="VENDOR_QUOTE",
            excerpt=(
                "Delayed fixture quote context for AAPL shows recent session "
                "price activity suitable for short-horizon observation only."
            ),
            source_url="fixture://market-data/AAPL/quote",
            published_at=_AS_OF,
            horizons=_SHORT,
        ),
        _FixtureSnippet(
            source="Fixture Business Description",
            source_type="VENDOR_FUNDAMENTAL",
            excerpt=(
                "Over multi-month windows, Apple reports product cycles and "
                "services mix as recurring themes in structured fundamentals."
            ),
            source_url="fixture://fundamentals/AAPL/description",
            published_at=_AS_OF,
            horizons=_MEDIUM,
        ),
        _FixtureSnippet(
            source="Fixture Long-Horizon Profile",
            source_type="VENDOR_FUNDAMENTAL",
            excerpt=(
                "Long-horizon fixture notes describe Apple as a large-capitalisation "
                "equity with a multi-year product and services franchise."
            ),
            source_url="fixture://fundamentals/AAPL/long",
            published_at=_AS_OF,
            horizons=_LONG,
        ),
    ),
    "MSFT": (
        _FixtureSnippet(
            source="Fixture Instrument Profile",
            source_type="STRUCTURED_FIELD",
            excerpt=(
                "Microsoft Corporation develops and supports software, services, "
                "devices, and solutions worldwide."
            ),
            source_url="fixture://instruments/MSFT/profile",
            published_at=_AS_OF,
            horizons=_ALL,
        ),
        _FixtureSnippet(
            source="Fixture Price Context",
            source_type="VENDOR_QUOTE",
            excerpt=(
                "EOD fixture quote context for MSFT provides delayed session "
                "reference prices for short-horizon review."
            ),
            source_url="fixture://market-data/MSFT/quote",
            published_at=_AS_OF,
            horizons=_SHORT,
        ),
        _FixtureSnippet(
            source="Fixture Business Description",
            source_type="VENDOR_FUNDAMENTAL",
            excerpt=(
                "Medium-horizon fixture material highlights cloud and productivity "
                "software as described themes in structured fundamentals."
            ),
            source_url="fixture://fundamentals/MSFT/description",
            published_at=_AS_OF,
            horizons=_MEDIUM,
        ),
        _FixtureSnippet(
            source="Fixture Long-Horizon Profile",
            source_type="VENDOR_FUNDAMENTAL",
            excerpt=(
                "Long-horizon fixture notes describe Microsoft as a diversified "
                "software and cloud platform company over multi-year periods."
            ),
            source_url="fixture://fundamentals/MSFT/long",
            published_at=_AS_OF,
            horizons=_LONG,
        ),
    ),
    "SPY": (
        _FixtureSnippet(
            source="Fixture ETF Profile",
            source_type="STRUCTURED_FIELD",
            excerpt=(
                "SPDR S&P 500 ETF Trust seeks to provide investment results that "
                "correspond to the price and yield performance of the S&P 500 Index."
            ),
            source_url="fixture://instruments/SPY/profile",
            published_at=_AS_OF,
            horizons=_ALL,
        ),
        _FixtureSnippet(
            source="Fixture Price Context",
            source_type="VENDOR_QUOTE",
            excerpt=(
                "Delayed fixture quote context for SPY reflects broad US large-cap "
                "index ETF session prices for short-horizon observation."
            ),
            source_url="fixture://market-data/SPY/quote",
            published_at=_AS_OF,
            horizons=_SHORT,
        ),
        _FixtureSnippet(
            source="Fixture ETF Objective",
            source_type="VENDOR_FUNDAMENTAL",
            excerpt=(
                "Medium- and long-horizon fixture notes state the fund's objective "
                "is index correspondence, not active stock selection."
            ),
            source_url="fixture://fundamentals/SPY/objective",
            published_at=_AS_OF,
            horizons=frozenset({HORIZON_MEDIUM, HORIZON_LONG}),
        ),
    ),
    "VTI": (
        _FixtureSnippet(
            source="Fixture ETF Profile",
            source_type="STRUCTURED_FIELD",
            excerpt=(
                "Vanguard Total Stock Market ETF seeks to track the performance "
                "of the CRSP US Total Market Index."
            ),
            source_url="fixture://instruments/VTI/profile",
            published_at=_AS_OF,
            horizons=_ALL,
        ),
        _FixtureSnippet(
            source="Fixture Price Context",
            source_type="VENDOR_QUOTE",
            excerpt=(
                "EOD fixture quote context for VTI provides delayed total-market "
                "ETF session prices for short-horizon review."
            ),
            source_url="fixture://market-data/VTI/quote",
            published_at=_AS_OF,
            horizons=_SHORT,
        ),
        _FixtureSnippet(
            source="Fixture ETF Objective",
            source_type="VENDOR_FUNDAMENTAL",
            excerpt=(
                "Long-horizon fixture material describes VTI as a broad US equity "
                "market exposure vehicle tracking a total-market index."
            ),
            source_url="fixture://fundamentals/VTI/objective",
            published_at=_AS_OF,
            horizons=_MEDIUM,
        ),
    ),
}


def fixture_sources_for(symbol: str, horizon: str) -> tuple[ResearchSourceMaterial, ...]:
    """Return corpus snippets for symbol+horizon, or empty if unsupported."""
    key = symbol.strip().upper()
    snippets = _SNIPPETS.get(key, ())
    materials: list[ResearchSourceMaterial] = []
    for item in snippets:
        if horizon not in item.horizons:
            continue
        materials.append(
            ResearchSourceMaterial(
                source=item.source,
                source_type=item.source_type,
                excerpt=item.excerpt,
                source_url=item.source_url,
                source_published_at=item.published_at,
            )
        )
    return tuple(materials)


def has_fixture_corpus(symbol: str) -> bool:
    return symbol.strip().upper() in _SNIPPETS
