"""Deterministic development/test market-data provider (Tech Spec §15 deferred fallback).

IMPORTANT: This is NOT production market data. D3 (vendor + freshness) remains
open. Replace this adapter with a production vendor adapter behind
MarketDataProvider without changing portfolio, research, Evidence, instrument
identity, or calculation modules.

Source identifier is always `fixture-dev`. Quotes are never labelled live or
real-time.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from decimal import Decimal

from atlas.infrastructure.market_data.fixture_universe import (
    FIXTURE_INSTRUMENTS,
    fixture_by_symbol,
)
from atlas.modules.market_data.domain.errors import ProviderUnavailableError
from atlas.modules.market_data.domain.models import (
    DEFAULT_ADJUSTMENT_POLICY,
    FIXTURE_PROVIDER_SOURCE,
    ProviderBar,
    ProviderHealth,
    ProviderInstrumentRef,
    ProviderQuote,
    QuoteCadence,
)
from atlas.modules.market_data.ports import fanout_quotes
from atlas.shared.currency import USD
from atlas.shared.time import utc_now

# Deterministic base prices (USD). Not market-accurate; for tests/dev only.
_BASE_PRICES: dict[str, Decimal] = {
    "AAPL": Decimal("190.25"),
    "MSFT": Decimal("420.50"),
    "SPY": Decimal("520.10"),
    "VTI": Decimal("260.75"),
    "ZZNQ": Decimal("10.00"),  # quote suppressed via has_quote=False
    "ZZNH": Decimal("55.25"),
    "ZZST": Decimal("33.33"),
}


class FixtureMarketDataProvider:
    """MarketDataProvider adapter backed by in-process fixtures.

    Supports:
    - known instruments
    - deterministic quotes and history
    - missing quote / missing history
    - stale as-of timestamps
    - simulated provider failure via ``fail_closed``
    """

    def __init__(self, *, fail_closed: bool = False) -> None:
        self._fail_closed = fail_closed
        # Observability for cost tests: a metered provider must be called once
        # per batch, not once per instrument.
        self.quote_call_count = 0
        self.batch_call_count = 0

    def reset_call_counts(self) -> None:
        """Test helper: zero the provider call counters."""
        self.quote_call_count = 0
        self.batch_call_count = 0

    def set_fail_closed(self, value: bool) -> None:
        """Test helper: force provider failure without leaking internals."""
        self._fail_closed = value

    def _ensure_available(self) -> None:
        if self._fail_closed:
            raise ProviderUnavailableError("Market data provider unavailable.")

    def search_symbols(self, query: str) -> list[ProviderInstrumentRef]:
        self._ensure_available()
        needle = query.strip().upper()
        if not needle:
            return []
        results: list[ProviderInstrumentRef] = []
        for item in FIXTURE_INSTRUMENTS:
            if needle in item.symbol or needle.lower() in item.name.lower():
                results.append(
                    ProviderInstrumentRef(
                        vendor_symbol=item.symbol,
                        name=item.name,
                        instrument_type=item.instrument_type,
                        exchange=item.exchange,
                        currency=item.currency,
                    )
                )
        return results

    def get_quote(self, vendor_symbol: str) -> ProviderQuote | None:
        self._ensure_available()
        self.quote_call_count += 1
        symbol = vendor_symbol.strip().upper()
        item = fixture_by_symbol(symbol)
        if item is None or not item.has_quote:
            return None
        price = _BASE_PRICES.get(symbol)
        if price is None:
            return None
        now = utc_now()
        if item.stale_quote:
            as_of = now - timedelta(days=14)
        elif item.cadence == "EOD":
            # Prior calendar day 21:00 UTC as a labelled EOD stand-in.
            as_of = datetime(now.year, now.month, now.day, 21, 0, 0, tzinfo=now.tzinfo) - timedelta(
                days=1
            )
        else:
            # Delayed: ~15 minutes behind "now" (still not live/real-time).
            as_of = now - timedelta(minutes=15)
        cadence: QuoteCadence = "EOD" if item.cadence == "EOD" else "DELAYED"
        return ProviderQuote(
            vendor_symbol=symbol,
            price=price,
            currency=USD,
            as_of=as_of,
            cadence=cadence,
            source=FIXTURE_PROVIDER_SOURCE,
            provider_native_as_of=as_of,
            metadata={"label": "development_test_fixture", "not_production": True},
        )

    def get_quotes(
        self,
        vendor_symbols: Sequence[str],
    ) -> Mapping[str, ProviderQuote | None]:
        """Batch quotes. Fixtures are in-process, so this fans out internally.

        A metered vendor adapter would issue one multi-symbol request here; the
        contract callers see is identical either way.
        """
        self._ensure_available()
        self.batch_call_count += 1
        return fanout_quotes(self.get_quote, vendor_symbols)

    def get_price_history(
        self,
        vendor_symbol: str,
        start: date,
        end: date,
    ) -> list[ProviderBar] | None:
        self._ensure_available()
        symbol = vendor_symbol.strip().upper()
        item = fixture_by_symbol(symbol)
        if item is None or not item.has_history:
            return None
        if end < start:
            return []
        base = _BASE_PRICES.get(symbol, Decimal("100.00"))
        bars: list[ProviderBar] = []
        cursor = start
        day_index = 0
        while cursor <= end:
            # Skip weekends for a deterministic weekday series.
            if cursor.weekday() < 5:
                # Deterministic drift: +0.25 * day_index
                close = (base + Decimal("0.25") * day_index).quantize(Decimal("0.01"))
                bars.append(
                    ProviderBar(
                        vendor_symbol=symbol,
                        session_date=cursor,
                        close=close,
                        currency=USD,
                        adjustment_policy=DEFAULT_ADJUSTMENT_POLICY,
                        source=FIXTURE_PROVIDER_SOURCE,
                        open=close - Decimal("0.50"),
                        high=close + Decimal("0.75"),
                        low=close - Decimal("0.80"),
                        volume=Decimal("1000000") + Decimal(day_index) * Decimal("1000"),
                        as_of=datetime(
                            cursor.year,
                            cursor.month,
                            cursor.day,
                            21,
                            0,
                            0,
                            tzinfo=utc_now().tzinfo,
                        ),
                    )
                )
                day_index += 1
            cursor = cursor + timedelta(days=1)
        return bars

    def health(self) -> ProviderHealth:
        # is_production is always False: this adapter must always be labelled
        # non-production in the UI, and a real adapter must not inherit that
        # label by copying this class.
        if self._fail_closed:
            return ProviderHealth(
                healthy=False,
                source=FIXTURE_PROVIDER_SOURCE,
                detail="fixture provider fail-closed",
                is_production=False,
            )
        return ProviderHealth(
            healthy=True,
            source=FIXTURE_PROVIDER_SOURCE,
            detail="development/test fixture provider — not production market data",
            is_production=False,
        )
