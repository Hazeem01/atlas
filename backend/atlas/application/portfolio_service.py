"""Portfolio application service — ownership, CRUD, quote enrichment, maths.

Identity always comes from the authenticated principal's user_id.
Instrument eligibility is delegated to InstrumentService (EQUITY/ETF only).
Quotes are joined at read time via MarketDataService — never fabricated.
Weights / market value / P&L come from atlas.calculation only.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from atlas.application.instrument_service import InstrumentService
from atlas.application.market_data_service import MarketDataService
from atlas.calculation import HoldingPriceInput, compute_snapshot
from atlas.modules.instruments.domain.models import InstrumentRecord
from atlas.modules.market_data.domain.models import Quote
from atlas.modules.portfolio.domain.errors import HoldingNotFoundError
from atlas.modules.portfolio.domain.holdings import (
    require_positive_average_cost,
    require_positive_quantity,
)
from atlas.modules.portfolio.domain.models import (
    ConcentrationView,
    HoldingRecord,
    HoldingView,
    PortfolioView,
    PricingStatus,
)
from atlas.modules.portfolio.ports import PortfolioRepository

_VALUATION_NOTE = (
    "Values use the latest available quote. Holdings without a usable price "
    "are excluded from weight calculations. Unrealised P&L is versus "
    "user-entered average cost only — not audited performance, total return, "
    "or benchmark return."
)


class PortfolioService:
    """One long-only USD portfolio per user with deterministic snapshot maths."""

    def __init__(
        self,
        repository: PortfolioRepository,
        instruments: InstrumentService,
        market_data: MarketDataService,
    ) -> None:
        self._repository = repository
        self._instruments = instruments
        self._market_data = market_data

    def get_portfolio(self, user_id: UUID) -> PortfolioView:
        """Get-or-create the user's single portfolio and return a snapshot."""
        portfolio = self._repository.get_or_create_for_user(user_id)
        holdings = self._repository.list_holdings(portfolio.id)
        return self._build_view(portfolio, holdings)

    def add_holding(
        self,
        user_id: UUID,
        id_or_symbol: str,
        quantity: Decimal,
        average_cost: Decimal | None = None,
        acquired_on: date | None = None,
    ) -> PortfolioView:
        """Add a supported instrument holding; return full refreshed snapshot."""
        quantity = require_positive_quantity(quantity)
        if average_cost is not None:
            average_cost = require_positive_average_cost(average_cost)

        instrument = self._instruments.get_by_id_or_symbol(id_or_symbol)
        portfolio = self._repository.get_or_create_for_user(user_id)
        self._repository.add_holding(
            portfolio.id,
            instrument.id,
            quantity,
            average_cost,
            acquired_on,
        )
        holdings = self._repository.list_holdings(portfolio.id)
        return self._build_view(portfolio, holdings)

    def update_holding(
        self,
        user_id: UUID,
        holding_id: UUID,
        *,
        quantity: Decimal,
        average_cost: Decimal | None,
        acquired_on: date | None,
    ) -> PortfolioView:
        """Edit quantity / average cost / acquired-on. Instrument is immutable."""
        quantity = require_positive_quantity(quantity)
        if average_cost is not None:
            average_cost = require_positive_average_cost(average_cost)

        self._repository.update_holding(
            user_id,
            holding_id,
            quantity=quantity,
            average_cost=average_cost,
            acquired_on=acquired_on,
        )
        return self.get_portfolio(user_id)

    def delete_holding(self, user_id: UUID, holding_id: UUID) -> PortfolioView:
        """Delete an owned holding. Does not delete the underlying instrument."""
        removed = self._repository.delete_holding(user_id, holding_id)
        if not removed:
            raise HoldingNotFoundError(holding_id)
        return self.get_portfolio(user_id)

    def _build_view(
        self,
        portfolio: object,
        holdings: list[HoldingRecord],
    ) -> PortfolioView:
        from atlas.modules.portfolio.domain.models import PortfolioRecord

        assert isinstance(portfolio, PortfolioRecord)

        instruments: dict[UUID, InstrumentRecord] = {}
        for holding in holdings:
            if holding.instrument_id not in instruments:
                instruments[holding.instrument_id] = self._instruments.get_by_id(
                    holding.instrument_id
                )

        # One provider operation for the whole portfolio: a metered provider must
        # not be billed once per holding.
        lookups = self._market_data.get_quotes_for_instruments(list(instruments.values()))

        quotes: dict[UUID, Quote | None] = {}
        quote_provider_failed: dict[UUID, bool] = {}
        any_provider_failed = False
        for holding in holdings:
            lookup = lookups.get(holding.instrument_id)
            failed = lookup is not None and lookup.outcome == "PROVIDER_UNAVAILABLE"
            quotes[holding.id] = lookup.quote if lookup is not None else None
            quote_provider_failed[holding.id] = failed
            any_provider_failed = any_provider_failed or failed

        price_inputs = [
            HoldingPriceInput(
                holding_id=h.id,
                quantity=h.quantity,
                average_cost=h.average_cost,
                price=(q.price if (q := quotes[h.id]) is not None else None),
            )
            for h in holdings
        ]
        snapshot = compute_snapshot(price_inputs)
        by_id = {v.holding_id: v for v in snapshot.holdings}

        views: list[HoldingView] = []
        as_of_candidates: list[datetime] = []
        for holding in holdings:
            instrument = instruments[holding.instrument_id]
            quote = quotes[holding.id]
            valuation = by_id[holding.id]
            status, reason = self._pricing_status(
                quote,
                provider_failed=quote_provider_failed[holding.id],
            )
            if quote is not None:
                as_of_candidates.append(quote.as_of)
            views.append(
                HoldingView(
                    id=holding.id,
                    portfolio_id=holding.portfolio_id,
                    instrument_id=instrument.id,
                    symbol=instrument.symbol,
                    name=instrument.name,
                    instrument_type=instrument.instrument_type,
                    quantity=holding.quantity,
                    average_cost=holding.average_cost,
                    acquired_on=holding.acquired_on,
                    created_at=holding.created_at,
                    updated_at=holding.updated_at,
                    quote=quote,
                    market_value=valuation.market_value,
                    weight=valuation.weight,
                    unrealised_pnl=valuation.unrealised_pnl,
                    pricing_status=status,
                    pricing_reason=reason,
                )
            )

        as_of = max(as_of_candidates) if as_of_candidates else None
        note = _VALUATION_NOTE
        if any_provider_failed:
            note = (
                f"{_VALUATION_NOTE} Market-data provider was unavailable for "
                "one or more holdings; those prices are marked missing."
            )

        return PortfolioView(
            portfolio=portfolio,
            holdings=views,
            total_priced_market_value=snapshot.totals.total_priced_market_value,
            concentration=ConcentrationView(
                largest_weight=snapshot.totals.largest_weight,
                holding_count=snapshot.totals.holding_count,
                priced_holding_count=snapshot.totals.priced_holding_count,
            ),
            as_of=as_of,
            valuation_note=note,
        )

    @staticmethod
    def _pricing_status(
        quote: Quote | None,
        *,
        provider_failed: bool,
    ) -> tuple[PricingStatus, str | None]:
        if quote is not None and quote.price is not None:
            return "PRICED", None
        if provider_failed:
            return "MISSING_PRICE", "PROVIDER_UNAVAILABLE"
        return "MISSING_PRICE", "MISSING_PRICE"
