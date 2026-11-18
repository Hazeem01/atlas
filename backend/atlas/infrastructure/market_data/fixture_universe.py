"""Development/test fixture universe (D4 deferred).

Not a production instrument universe. D4 (universe cutoff) remains open.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from atlas.modules.instruments.domain import INSTRUMENT_TYPE_EQUITY, INSTRUMENT_TYPE_ETF
from atlas.shared.currency import USD


@dataclass(frozen=True, slots=True)
class FixtureInstrument:
    symbol: str
    name: str
    instrument_type: str
    exchange: str
    currency: str = USD
    # Market-data fixture behaviour flags
    has_quote: bool = True
    has_history: bool = True
    stale_quote: bool = False
    cadence: str = "DELAYED"  # DELAYED | EOD


# Deterministic development universe. Replaced when D4 closes.
FIXTURE_INSTRUMENTS: Final[tuple[FixtureInstrument, ...]] = (
    FixtureInstrument(
        symbol="AAPL",
        name="Apple Inc.",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
        exchange="NASDAQ",
        cadence="DELAYED",
    ),
    FixtureInstrument(
        symbol="MSFT",
        name="Microsoft Corporation",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
        exchange="NASDAQ",
        cadence="EOD",
    ),
    FixtureInstrument(
        symbol="SPY",
        name="SPDR S&P 500 ETF Trust",
        instrument_type=INSTRUMENT_TYPE_ETF,
        exchange="NYSEARCA",
        cadence="DELAYED",
    ),
    FixtureInstrument(
        symbol="VTI",
        name="Vanguard Total Stock Market ETF",
        instrument_type=INSTRUMENT_TYPE_ETF,
        exchange="NYSEARCA",
        cadence="EOD",
    ),
    FixtureInstrument(
        symbol="ZZNQ",
        name="Fixture Equity Without Quote",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
        exchange="NASDAQ",
        has_quote=False,
        has_history=True,
    ),
    FixtureInstrument(
        symbol="ZZNH",
        name="Fixture Equity Without History",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
        exchange="NASDAQ",
        has_quote=True,
        has_history=False,
    ),
    FixtureInstrument(
        symbol="ZZST",
        name="Fixture Equity With Stale Quote",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
        exchange="NASDAQ",
        stale_quote=True,
        cadence="DELAYED",
    ),
)


def fixture_by_symbol(symbol: str) -> FixtureInstrument | None:
    key = symbol.strip().upper()
    for item in FIXTURE_INSTRUMENTS:
        if item.symbol == key:
            return item
    return None
