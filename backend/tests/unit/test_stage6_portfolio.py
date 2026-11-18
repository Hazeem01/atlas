"""Unit tests for Stage 6 portfolio domain / application behaviour."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from atlas.application.instrument_service import InstrumentService
from atlas.application.market_data_service import MarketDataService
from atlas.application.portfolio_service import PortfolioService
from atlas.infrastructure.market_data import FixtureMarketDataProvider
from atlas.modules.instruments.domain import (
    INSTRUMENT_TYPE_EQUITY,
    INSTRUMENT_TYPE_ETF,
    InstrumentNotFoundError,
    InstrumentRecord,
    UnsupportedInstrumentError,
)
from atlas.modules.market_data.domain.models import PriceHistory, Quote
from atlas.modules.portfolio.domain.errors import (
    DuplicateHoldingError,
    HoldingNotFoundError,
    InvalidAverageCostError,
)
from atlas.modules.portfolio.domain.holdings import (
    InvalidHoldingQuantityError,
    require_positive_average_cost,
)
from atlas.modules.portfolio.domain.models import HoldingRecord, PortfolioRecord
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


class InMemoryPortfolioRepo:
    def __init__(self) -> None:
        self._portfolios: dict[UUID, PortfolioRecord] = {}
        self._holdings: dict[UUID, HoldingRecord] = {}

    def get_for_user(self, user_id: UUID) -> PortfolioRecord | None:
        return next((p for p in self._portfolios.values() if p.user_id == user_id), None)

    def get_or_create_for_user(self, user_id: UUID) -> PortfolioRecord:
        existing = self.get_for_user(user_id)
        if existing is not None:
            return existing
        now = utc_now()
        record = PortfolioRecord(
            id=uuid4(),
            user_id=user_id,
            base_currency=USD,
            created_at=now,
            updated_at=now,
        )
        self._portfolios[record.id] = record
        return record

    def list_holdings(self, portfolio_id: UUID) -> list[HoldingRecord]:
        rows = [h for h in self._holdings.values() if h.portfolio_id == portfolio_id]
        return sorted(rows, key=lambda h: (h.created_at, h.id))

    def get_holding_for_user(
        self,
        user_id: UUID,
        holding_id: UUID,
    ) -> HoldingRecord | None:
        holding = self._holdings.get(holding_id)
        if holding is None:
            return None
        portfolio = self._portfolios.get(holding.portfolio_id)
        if portfolio is None or portfolio.user_id != user_id:
            return None
        return holding

    def add_holding(
        self,
        portfolio_id: UUID,
        instrument_id: UUID,
        quantity: Decimal,
        average_cost: Decimal | None,
        acquired_on: date | None,
    ) -> HoldingRecord:
        for h in self._holdings.values():
            if h.portfolio_id == portfolio_id and h.instrument_id == instrument_id:
                raise DuplicateHoldingError(instrument_id)
        now = utc_now()
        record = HoldingRecord(
            id=uuid4(),
            portfolio_id=portfolio_id,
            instrument_id=instrument_id,
            quantity=quantity,
            average_cost=average_cost,
            acquired_on=acquired_on,
            created_at=now,
            updated_at=now,
        )
        self._holdings[record.id] = record
        return record

    def update_holding(
        self,
        user_id: UUID,
        holding_id: UUID,
        *,
        quantity: Decimal,
        average_cost: Decimal | None,
        acquired_on: date | None,
    ) -> HoldingRecord:
        holding = self.get_holding_for_user(user_id, holding_id)
        if holding is None:
            raise HoldingNotFoundError(holding_id)
        updated = HoldingRecord(
            id=holding.id,
            portfolio_id=holding.portfolio_id,
            instrument_id=holding.instrument_id,
            quantity=quantity,
            average_cost=average_cost,
            acquired_on=acquired_on,
            created_at=holding.created_at,
            updated_at=utc_now(),
        )
        self._holdings[holding_id] = updated
        return updated

    def delete_holding(self, user_id: UUID, holding_id: UUID) -> bool:
        holding = self.get_holding_for_user(user_id, holding_id)
        if holding is None:
            return False
        del self._holdings[holding_id]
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
    *,
    provider: FixtureMarketDataProvider | None = None,
) -> tuple[PortfolioService, InMemoryPortfolioRepo, UUID, FixtureMarketDataProvider]:
    user_id = uuid4()
    instruments = InstrumentService(InMemoryInstrumentRepo(records))
    fixture = provider or FixtureMarketDataProvider()
    market = MarketDataService(
        instruments,
        fixture,
        InMemoryMarketStore(),
        persist=False,
    )
    repo = InMemoryPortfolioRepo()
    return PortfolioService(repo, instruments, market), repo, user_id, fixture


def test_valid_average_cost() -> None:
    assert require_positive_average_cost(Decimal("12.50")) == Decimal("12.50")


@pytest.mark.parametrize("cost", [Decimal("0"), Decimal("-1")])
def test_invalid_average_cost(cost: Decimal) -> None:
    with pytest.raises(InvalidAverageCostError):
        require_positive_average_cost(cost)


def test_get_or_create_empty_portfolio() -> None:
    service, repo, user_id, _ = _service([_record("AAPL")])
    view = service.get_portfolio(user_id)
    assert view.holdings == []
    assert view.portfolio.base_currency == USD
    assert view.total_priced_market_value == Decimal("0")
    assert view.concentration.holding_count == 0
    assert repo.get_for_user(user_id) is not None


def test_one_portfolio_per_user() -> None:
    service, repo, user_id, _ = _service([_record("AAPL")])
    first = service.get_portfolio(user_id)
    second = service.get_portfolio(user_id)
    assert first.portfolio.id == second.portfolio.id
    assert len(repo._portfolios) == 1


def test_add_equity_and_etf_with_maths() -> None:
    aapl = _record("AAPL")
    spy = _record("SPY", instrument_type=INSTRUMENT_TYPE_ETF, name="SPDR S&P 500")
    service, _, user_id, _ = _service([aapl, spy])

    service.add_holding(
        user_id,
        "AAPL",
        Decimal("10"),
        average_cost=Decimal("180"),
        acquired_on=date(2026, 1, 1),
    )
    view = service.add_holding(user_id, "SPY", Decimal("5"), average_cost=Decimal("400"))

    assert len(view.holdings) == 2
    by_symbol = {h.symbol: h for h in view.holdings}
    assert by_symbol["AAPL"].pricing_status == "PRICED"
    assert by_symbol["SPY"].pricing_status == "PRICED"
    assert by_symbol["AAPL"].market_value == Decimal("10") * by_symbol["AAPL"].quote.price  # type: ignore[union-attr]
    assert view.total_priced_market_value > 0
    weights = [h.weight for h in view.holdings if h.weight is not None]
    assert sum(weights) == Decimal("1")
    assert view.concentration.largest_weight == max(weights)
    assert by_symbol["AAPL"].unrealised_pnl is not None


def test_duplicate_holding_rejected() -> None:
    service, _, user_id, _ = _service([_record("AAPL")])
    service.add_holding(user_id, "AAPL", Decimal("1"))
    with pytest.raises(DuplicateHoldingError):
        service.add_holding(user_id, "AAPL", Decimal("2"))


def test_zero_and_negative_quantity_rejected() -> None:
    service, _, user_id, _ = _service([_record("AAPL")])
    with pytest.raises(InvalidHoldingQuantityError):
        service.add_holding(user_id, "AAPL", Decimal("0"))
    with pytest.raises(InvalidHoldingQuantityError):
        service.add_holding(user_id, "AAPL", Decimal("-3"))


def test_invalid_average_cost_on_add() -> None:
    service, _, user_id, _ = _service([_record("AAPL")])
    with pytest.raises(InvalidAverageCostError):
        service.add_holding(user_id, "AAPL", Decimal("1"), average_cost=Decimal("0"))


def test_unsupported_instrument_rejected() -> None:
    option = _record("OPTX", instrument_type="OPTION")
    service, _, user_id, _ = _service([option])
    with pytest.raises(UnsupportedInstrumentError):
        service.add_holding(user_id, "OPTX", Decimal("1"))


def test_unknown_instrument_rejected() -> None:
    service, _, user_id, _ = _service([_record("AAPL")])
    with pytest.raises(InstrumentNotFoundError):
        service.add_holding(user_id, "NOSUCH", Decimal("1"))


def test_edit_and_delete_holding() -> None:
    service, _, user_id, _ = _service([_record("MSFT")])
    view = service.add_holding(user_id, "MSFT", Decimal("2"), average_cost=Decimal("300"))
    holding_id = view.holdings[0].id

    updated = service.update_holding(
        user_id,
        holding_id,
        quantity=Decimal("4"),
        average_cost=Decimal("310"),
        acquired_on=date(2026, 2, 1),
    )
    assert updated.holdings[0].quantity == Decimal("4")
    assert updated.holdings[0].average_cost == Decimal("310")
    assert updated.holdings[0].acquired_on == date(2026, 2, 1)

    emptied = service.delete_holding(user_id, holding_id)
    assert emptied.holdings == []


def test_cross_user_holding_access_rejected() -> None:
    aapl = _record("AAPL")
    service, _, user_a, _ = _service([aapl])
    view = service.add_holding(user_a, "AAPL", Decimal("1"))
    holding_id = view.holdings[0].id
    user_b = uuid4()
    # Ensure user B has a portfolio too.
    service.get_portfolio(user_b)
    with pytest.raises(HoldingNotFoundError):
        service.update_holding(
            user_b,
            holding_id,
            quantity=Decimal("9"),
            average_cost=None,
            acquired_on=None,
        )
    with pytest.raises(HoldingNotFoundError):
        service.delete_holding(user_b, holding_id)


def test_missing_quote_excluded_from_weights() -> None:
    aapl = _record("AAPL")
    zznq = _record("ZZNQ")
    service, _, user_id, _ = _service([aapl, zznq])
    service.add_holding(user_id, "AAPL", Decimal("1"))
    view = service.add_holding(user_id, "ZZNQ", Decimal("10"))
    by_symbol = {h.symbol: h for h in view.holdings}
    assert by_symbol["ZZNQ"].pricing_status == "MISSING_PRICE"
    assert by_symbol["ZZNQ"].market_value is None
    assert by_symbol["ZZNQ"].weight is None
    assert by_symbol["AAPL"].weight == Decimal("1")


def test_provider_failure_does_not_corrupt_holdings() -> None:
    aapl = _record("AAPL")
    service, repo, user_id, provider = _service([aapl])
    service.add_holding(user_id, "AAPL", Decimal("3"), average_cost=Decimal("100"))
    provider.set_fail_closed(True)
    try:
        view = service.get_portfolio(user_id)
    finally:
        provider.set_fail_closed(False)

    assert len(view.holdings) == 1
    assert view.holdings[0].quantity == Decimal("3")
    assert view.holdings[0].pricing_status == "MISSING_PRICE"
    assert view.holdings[0].pricing_reason == "PROVIDER_UNAVAILABLE"
    assert view.holdings[0].market_value is None
    assert len(repo.list_holdings(view.portfolio.id)) == 1
