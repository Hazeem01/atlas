"""Unit tests for Stage 4 instrument + market-data domain behaviour."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from atlas.application.instrument_service import InstrumentService
from atlas.application.market_data_service import MarketDataService
from atlas.infrastructure.market_data import FixtureMarketDataProvider
from atlas.modules.instruments.domain import (
    INSTRUMENT_TYPE_EQUITY,
    INSTRUMENT_TYPE_ETF,
    InstrumentNotFoundError,
    InstrumentRecord,
    UnsupportedInstrumentError,
    is_enabled_instrument_type,
)
from atlas.modules.market_data.domain import (
    FIXTURE_PROVIDER_SOURCE,
    HistoryUnavailableError,
    ProviderUnavailableError,
    QuoteUnavailableError,
)
from atlas.modules.market_data.domain.freshness import availability_for_as_of
from atlas.modules.market_data.domain.models import PriceHistory, Quote
from atlas.shared.currency import USD
from atlas.shared.time import utc_now


class InMemoryInstrumentRepo:
    def __init__(self, records: list[InstrumentRecord] | None = None) -> None:
        self._by_id = {r.id: r for r in records or []}
        self._by_symbol = {r.symbol: r for r in records or []}

    def get_by_id(self, instrument_id):  # type: ignore[no-untyped-def]
        return self._by_id.get(instrument_id)

    def get_by_symbol(self, symbol: str):
        return self._by_symbol.get(symbol.strip().upper())

    def search(self, query: str, *, limit: int = 25):
        needle = query.strip().upper()
        out = [
            r
            for r in self._by_symbol.values()
            if r.is_active and (r.symbol.startswith(needle) or needle.lower() in r.name.lower())
        ]
        return out[:limit]

    def upsert(self, record: InstrumentRecord):
        self._by_id[record.id] = record
        self._by_symbol[record.symbol] = record
        return record


class InMemoryMarketStore:
    def __init__(self) -> None:
        self.quotes: list[Quote] = []
        self.histories: list[PriceHistory] = []

    def append_quote(self, quote: Quote) -> Quote:
        self.quotes.append(quote)
        return quote

    def latest_quote(self, instrument_id):  # type: ignore[no-untyped-def]
        matches = [q for q in self.quotes if q.instrument_id == instrument_id]
        return matches[-1] if matches else None

    def upsert_history(self, history: PriceHistory) -> PriceHistory:
        self.histories = [
            h
            for h in self.histories
            if not (
                h.instrument_id == history.instrument_id
                and h.adjustment_policy == history.adjustment_policy
                and h.source == history.source
            )
        ]
        self.histories.append(history)
        return history

    def get_history(self, instrument_id, start, end, *, adjustment_policy, source):  # type: ignore[no-untyped-def]
        for h in self.histories:
            if (
                h.instrument_id == instrument_id
                and h.adjustment_policy == adjustment_policy
                and h.source == source
            ):
                return h
        return None


def _equity(symbol: str = "AAPL", name: str = "Apple Inc.") -> InstrumentRecord:
    return InstrumentRecord(
        id=uuid4(),
        symbol=symbol,
        name=name,
        instrument_type=INSTRUMENT_TYPE_EQUITY,
        exchange="NASDAQ",
        currency=USD,
        is_active=True,
    )


def _etf(symbol: str = "SPY", name: str = "SPDR S&P 500 ETF Trust") -> InstrumentRecord:
    return InstrumentRecord(
        id=uuid4(),
        symbol=symbol,
        name=name,
        instrument_type=INSTRUMENT_TYPE_ETF,
        exchange="NYSEARCA",
        currency=USD,
        is_active=True,
    )


def test_retrieve_known_equity() -> None:
    equity = _equity()
    service = InstrumentService(InMemoryInstrumentRepo([equity]))
    found = service.get_by_symbol("aapl")
    assert found.symbol == "AAPL"
    assert found.instrument_type == INSTRUMENT_TYPE_EQUITY


def test_retrieve_known_etf() -> None:
    etf = _etf()
    service = InstrumentService(InMemoryInstrumentRepo([etf]))
    found = service.get_by_id(etf.id)
    assert found.instrument_type == INSTRUMENT_TYPE_ETF


def test_search_by_ticker_and_name() -> None:
    repo = InMemoryInstrumentRepo([_equity(), _etf(), _equity("MSFT", "Microsoft Corporation")])
    service = InstrumentService(repo)
    by_ticker = service.search("AA")
    assert [i.symbol for i in by_ticker] == ["AAPL"]
    by_name = service.search("Microsoft")
    assert [i.symbol for i in by_name] == ["MSFT"]


def test_unknown_ticker() -> None:
    service = InstrumentService(InMemoryInstrumentRepo([]))
    with pytest.raises(InstrumentNotFoundError):
        service.get_by_symbol("ZZZZ")


def test_unsupported_instrument_class() -> None:
    option = InstrumentRecord(
        id=uuid4(),
        symbol="AAPL240119C00190000",
        name="AAPL Option",
        instrument_type="OPTION",
        exchange="OPRA",
        currency=USD,
        is_active=True,
    )
    service = InstrumentService(InMemoryInstrumentRepo([option]))
    with pytest.raises(UnsupportedInstrumentError):
        service.get_by_symbol("AAPL240119C00190000")
    assert service.search("AAPL") == []


def test_equity_and_etf_distinct() -> None:
    repo = InMemoryInstrumentRepo([_equity(), _etf()])
    service = InstrumentService(repo)
    types = {i.instrument_type for i in service.search("S")}
    # SPY matches; AAPL does not start with S — search "A" and "S"
    assert (
        service.get_by_symbol("AAPL").instrument_type
        != service.get_by_symbol("SPY").instrument_type
    )
    assert types.issubset({INSTRUMENT_TYPE_EQUITY, INSTRUMENT_TYPE_ETF})


def test_future_classes_structurally_representable() -> None:
    assert not is_enabled_instrument_type("OPTION")
    assert not is_enabled_instrument_type("CRYPTO")
    crypto = InstrumentRecord(
        id=uuid4(),
        symbol="BTC",
        name="Bitcoin",
        instrument_type="CRYPTO",
        exchange=None,
        currency=USD,
        is_active=True,
    )
    # Record can exist in memory/DB shape; application rejects it.
    assert crypto.instrument_type == "CRYPTO"
    with pytest.raises(UnsupportedInstrumentError):
        InstrumentService(InMemoryInstrumentRepo([crypto])).get_by_symbol("BTC")


def test_quote_retrieval_currency_as_of_delayed() -> None:
    equity = _equity()
    provider = FixtureMarketDataProvider()
    store = InMemoryMarketStore()
    service = MarketDataService(
        InstrumentService(InMemoryInstrumentRepo([equity])),
        provider,
        store,
    )
    quote = service.get_quote("AAPL")
    assert quote.currency == USD
    assert quote.as_of is not None
    assert quote.cadence in {"DELAYED", "EOD"}
    assert quote.is_delayed == (quote.cadence == "DELAYED")
    assert quote.source == FIXTURE_PROVIDER_SOURCE
    assert "live" not in quote.source.lower()
    assert "real-time" not in quote.source.lower()
    assert len(store.quotes) == 1


def test_historical_price_deterministic() -> None:
    equity = _equity()
    provider = FixtureMarketDataProvider()
    store = InMemoryMarketStore()
    service = MarketDataService(
        InstrumentService(InMemoryInstrumentRepo([equity])),
        provider,
        store,
    )
    start = date(2026, 1, 5)
    end = date(2026, 1, 9)
    first = service.get_history("AAPL", start, end)
    second = service.get_history("AAPL", start, end)
    assert [p.close for p in first.points] == [p.close for p in second.points]
    assert first.adjustment_policy == "SPLIT_ADJUSTED"
    assert first.source == FIXTURE_PROVIDER_SOURCE


def test_missing_quote_and_history() -> None:
    no_quote = InstrumentRecord(
        id=uuid4(),
        symbol="ZZNQ",
        name="No Quote",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
        exchange="NASDAQ",
        currency=USD,
        is_active=True,
    )
    no_hist = InstrumentRecord(
        id=uuid4(),
        symbol="ZZNH",
        name="No Hist",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
        exchange="NASDAQ",
        currency=USD,
        is_active=True,
    )
    repo = InMemoryInstrumentRepo([no_quote, no_hist])
    service = MarketDataService(
        InstrumentService(repo),
        FixtureMarketDataProvider(),
        InMemoryMarketStore(),
    )
    with pytest.raises(QuoteUnavailableError):
        service.get_quote("ZZNQ")
    with pytest.raises(HistoryUnavailableError):
        service.get_history("ZZNH", date(2026, 1, 1), date(2026, 1, 10))


def test_stale_data_state() -> None:
    stale = InstrumentRecord(
        id=uuid4(),
        symbol="ZZST",
        name="Stale",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
        exchange="NASDAQ",
        currency=USD,
        is_active=True,
    )
    service = MarketDataService(
        InstrumentService(InMemoryInstrumentRepo([stale])),
        FixtureMarketDataProvider(),
        InMemoryMarketStore(),
    )
    quote = service.get_quote("ZZST")
    assert quote.availability == "STALE"
    assert availability_for_as_of(utc_now() - timedelta(days=14)) == "STALE"


def test_provider_failure() -> None:
    equity = _equity()
    provider = FixtureMarketDataProvider(fail_closed=True)
    service = MarketDataService(
        InstrumentService(InMemoryInstrumentRepo([equity])),
        provider,
        InMemoryMarketStore(),
    )
    with pytest.raises(ProviderUnavailableError):
        service.get_quote("AAPL")


def test_provider_payload_does_not_leak() -> None:
    """Provider returns normalised types only — no vendor SDK objects."""
    provider = FixtureMarketDataProvider()
    quote = provider.get_quote("AAPL")
    assert quote is not None
    assert set(quote.__dataclass_fields__) >= {
        "vendor_symbol",
        "price",
        "currency",
        "as_of",
        "cadence",
        "source",
    }
    # Metadata may exist but must not look like credentials.
    if quote.metadata:
        blob = str(quote.metadata).lower()
        assert "api_key" not in blob
        assert "secret" not in blob
        assert "password" not in blob
    assert isinstance(quote.price, Decimal)
