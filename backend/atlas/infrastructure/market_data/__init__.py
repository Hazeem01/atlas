"""Market-data infrastructure adapters.

D3 remains open. Production vendors must implement MarketDataProvider and be
selected via settings — domain modules must not import vendor SDKs.
"""

from atlas.infrastructure.market_data.factory import (
    FIXTURE_PROVIDER_NAMES,
    UnsupportedMarketDataProviderError,
    create_market_data_provider,
    get_fixture_provider,
)
from atlas.infrastructure.market_data.fake_provider import FixtureMarketDataProvider
from atlas.infrastructure.market_data.fixture_universe import (
    FIXTURE_INSTRUMENTS,
    FixtureInstrument,
    fixture_by_symbol,
)
from atlas.infrastructure.market_data.sqlalchemy_store import SqlAlchemyMarketDataStore

__all__ = [
    "FIXTURE_INSTRUMENTS",
    "FIXTURE_PROVIDER_NAMES",
    "FixtureInstrument",
    "FixtureMarketDataProvider",
    "SqlAlchemyMarketDataStore",
    "UnsupportedMarketDataProviderError",
    "create_market_data_provider",
    "fixture_by_symbol",
    "get_fixture_provider",
]
