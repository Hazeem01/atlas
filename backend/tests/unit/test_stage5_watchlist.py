"""Unit tests for Stage 5 watchlist domain / application behaviour."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

import pytest
from atlas.application.instrument_service import InstrumentService
from atlas.application.market_data_service import MarketDataService
from atlas.application.watchlist_service import WatchlistService
from atlas.infrastructure.market_data import FixtureMarketDataProvider
from atlas.modules.instruments.domain import (
    INSTRUMENT_TYPE_EQUITY,
    INSTRUMENT_TYPE_ETF,
    InstrumentNotFoundError,
    InstrumentRecord,
    UnsupportedInstrumentError,
)
from atlas.modules.market_data.domain.models import PriceHistory, Quote
from atlas.modules.watchlist.domain.errors import (
    AlreadyOnWatchlistError,
    WatchlistItemNotFoundError,
)
from atlas.modules.watchlist.domain.models import WatchlistItemRecord
from atlas.shared.currency import USD
from atlas.shared.time import utc_now


class InMemoryInstrumentRepo:
    def __init__(self, records: list[InstrumentRecord] | None = None) -> None:
        self._by_id = {r.id: r for r in records or []}
        self._by_symbol = {r.symbol: r for r in records or []}

    def get_by_id(self, instrument_id: UUID) -> InstrumentRecord | None:
        return self._by_id.get(instrument_id)

    def get_by_symbol(self, symbol: str) -> InstrumentRecord | None:
        return self._by_symbol.get(symbol.strip().upper())

    def search(self, query: str, *, limit: int = 25) -> list[InstrumentRecord]:
        needle = query.strip().upper()
        out = [
            r
            for r in self._by_symbol.values()
            if r.is_active and (r.symbol.startswith(needle) or needle.lower() in r.name.lower())
        ]
        return out[:limit]

    def upsert(self, record: InstrumentRecord) -> InstrumentRecord:
        self._by_id[record.id] = record
        self._by_symbol[record.symbol] = record
        return record


class InMemoryMarketStore:
    def append_quote(self, quote: Quote) -> Quote:
        return quote

    def latest_quote(self, instrument_id: UUID) -> Quote | None:
        return None

    def upsert_history(self, history: PriceHistory) -> PriceHistory:
        return history

    def get_history(
        self,
        instrument_id: UUID,
        start: object,
        end: object,
        *,
        adjustment_policy: str,
        source: str,
    ) -> PriceHistory | None:
        return None


class InMemoryWatchlistRepo:
    def __init__(self) -> None:
        self._items: dict[tuple[UUID, UUID], WatchlistItemRecord] = {}

    def list_for_user(self, user_id: UUID) -> list[WatchlistItemRecord]:
        rows = [r for (uid, _), r in self._items.items() if uid == user_id]
        return sorted(rows, key=lambda r: r.created_at, reverse=True)

    def get_for_user(
        self,
        user_id: UUID,
        instrument_id: UUID,
    ) -> WatchlistItemRecord | None:
        return self._items.get((user_id, instrument_id))

    def add(self, user_id: UUID, instrument_id: UUID) -> WatchlistItemRecord:
        key = (user_id, instrument_id)
        if key in self._items:
            raise AlreadyOnWatchlistError(instrument_id)
        record = WatchlistItemRecord(
            id=uuid4(),
            user_id=user_id,
            instrument_id=instrument_id,
            created_at=utc_now(),
        )
        self._items[key] = record
        return record

    def remove(self, user_id: UUID, instrument_id: UUID) -> bool:
        key = (user_id, instrument_id)
        if key not in self._items:
            return False
        del self._items[key]
        return True


def _record(
    symbol: str,
    *,
    instrument_type: str = INSTRUMENT_TYPE_EQUITY,
    name: str | None = None,
) -> InstrumentRecord:
    return InstrumentRecord(
        id=uuid4(),
        symbol=symbol,
        name=name or symbol,
        instrument_type=instrument_type,
        exchange="NASDAQ",
        currency=USD,
        is_active=True,
    )


def _service(
    records: list[InstrumentRecord],
) -> tuple[WatchlistService, InMemoryWatchlistRepo, UUID]:
    user_id = uuid4()
    instruments = InstrumentService(InMemoryInstrumentRepo(records))
    market = MarketDataService(
        instruments,
        FixtureMarketDataProvider(),
        InMemoryMarketStore(),
        persist=False,
    )
    repo = InMemoryWatchlistRepo()
    return WatchlistService(repo, instruments, market), repo, user_id


def test_add_supported_equity() -> None:
    aapl = _record("AAPL")
    service, _, user_id = _service([aapl])
    entry = service.add(user_id, "AAPL")
    assert entry.user_id == user_id
    assert entry.instrument_id == aapl.id
    assert entry.symbol == "AAPL"
    assert entry.instrument_type == INSTRUMENT_TYPE_EQUITY


def test_add_supported_etf() -> None:
    spy = _record("SPY", instrument_type=INSTRUMENT_TYPE_ETF, name="SPDR")
    service, _, user_id = _service([spy])
    entry = service.add(user_id, str(spy.id))
    assert entry.symbol == "SPY"
    assert entry.instrument_type == INSTRUMENT_TYPE_ETF


def test_reject_unsupported_instrument() -> None:
    option = _record("OPT1", instrument_type="OPTION")
    service, _, user_id = _service([option])
    with pytest.raises(UnsupportedInstrumentError):
        service.add(user_id, "OPT1")


def test_reject_unknown_instrument() -> None:
    service, _, user_id = _service([])
    with pytest.raises(InstrumentNotFoundError):
        service.add(user_id, "NOSUCH")


def test_duplicate_add_is_deterministic() -> None:
    aapl = _record("AAPL")
    service, _, user_id = _service([aapl])
    service.add(user_id, "AAPL")
    with pytest.raises(AlreadyOnWatchlistError):
        service.add(user_id, "AAPL")


def test_remove_existing_item() -> None:
    aapl = _record("AAPL")
    service, repo, user_id = _service([aapl])
    service.add(user_id, "AAPL")
    service.remove(user_id, "AAPL")
    assert repo.list_for_user(user_id) == []


def test_remove_nonexistent_item() -> None:
    aapl = _record("AAPL")
    service, _, user_id = _service([aapl])
    with pytest.raises(WatchlistItemNotFoundError):
        service.remove(user_id, "AAPL")


def test_list_user_items() -> None:
    aapl = _record("AAPL")
    spy = _record("SPY", instrument_type=INSTRUMENT_TYPE_ETF)
    service, _, user_id = _service([aapl, spy])
    service.add(user_id, "AAPL")
    service.add(user_id, "SPY")
    items = service.list_items(user_id)
    symbols = {i.symbol for i in items}
    assert symbols == {"AAPL", "SPY"}


def test_user_identity_comes_from_authenticated_principal() -> None:
    """Service never invents a user_id — callers must pass the principal's id."""
    aapl = _record("AAPL")
    service, repo, user_a = _service([aapl])
    user_b = uuid4()
    service.add(user_a, "AAPL")
    assert len(repo.list_for_user(user_a)) == 1
    assert repo.list_for_user(user_b) == []
    assert service.list_items(user_b) == []


def test_cross_user_isolation_in_memory() -> None:
    aapl = _record("AAPL")
    service, _, user_a = _service([aapl])
    user_b = uuid4()
    service.add(user_a, "AAPL")
    with pytest.raises(WatchlistItemNotFoundError):
        service.remove(user_b, "AAPL")
    assert len(service.list_items(user_a)) == 1


def test_missing_quote_keeps_watchlist_item() -> None:
    zznq = _record("ZZNQ", name="No Quote")
    service, _, user_id = _service([zznq])
    entry = service.add(user_id, "ZZNQ")
    assert entry.quote is None
    listed = service.list_items(user_id)
    assert len(listed) == 1
    assert listed[0].quote is None


def test_quote_surfaced_when_available() -> None:
    aapl = _record("AAPL")
    service, _, user_id = _service([aapl])
    entry = service.add(user_id, "AAPL")
    assert entry.quote is not None
    assert entry.quote.price is not None
    assert isinstance(entry.quote.as_of, datetime)
    assert entry.quote.cadence in {"DELAYED", "EOD"}
