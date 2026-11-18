"""Single provider-selection boundary for market data.

Both the API (`atlas.api.deps`) and the worker (`atlas.worker`) must resolve
their provider here. If either constructed its own adapter, provider selection
and the configuration-only rollback to fixtures would silently diverge between
processes (pre-flight PF-10, §E4).

Selection remains fail-closed: an unrecognised `MARKET_DATA_PROVIDER` raises
rather than falling back to a vendor or to fixtures. No vendor adapter is wired
here — D3's vendor remains provisional.
"""

from __future__ import annotations

from typing import Final

from atlas.config import Settings
from atlas.infrastructure.market_data.fake_provider import FixtureMarketDataProvider
from atlas.modules.market_data.ports import MarketDataProvider

FIXTURE_PROVIDER_NAMES: Final = frozenset({"fake", "fixture", "fixture-dev"})

# Process-wide fixture instance so tests can toggle fail-closed, and so API and
# worker share one adapter identity within a process.
_fixture_provider = FixtureMarketDataProvider()


class UnsupportedMarketDataProviderError(Exception):
    """Configured provider name is not wired. Fail closed, never guess a vendor."""

    def __init__(self, configured: str) -> None:
        self.configured = configured
        self.safe_message = (
            f"Unsupported MARKET_DATA_PROVIDER={configured!r}. "
            "Only fake/fixture is wired while the D3 vendor remains provisional."
        )
        super().__init__(self.safe_message)


def normalise_provider_name(name: str) -> str:
    return name.strip().lower()


def create_market_data_provider(settings: Settings) -> MarketDataProvider:
    """Resolve the configured market-data provider, or fail closed."""
    name = normalise_provider_name(settings.market_data_provider)
    if name in FIXTURE_PROVIDER_NAMES:
        return _fixture_provider
    raise UnsupportedMarketDataProviderError(settings.market_data_provider)


def get_fixture_provider() -> FixtureMarketDataProvider:
    """Access the shared fixture adapter (tests, fail-closed simulation)."""
    return _fixture_provider
