"""Portfolio read models. Prices are never owned by the portfolio module.

Quotes and valuations are joined at read time via MarketDataService +
the calculation kernel (Tech Spec §8 / §18).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from atlas.modules.market_data.domain.models import Quote

PricingStatus = Literal["PRICED", "MISSING_PRICE"]


@dataclass(frozen=True, slots=True)
class PortfolioRecord:
    """Persisted portfolio row (exactly one per user in v0.1)."""

    id: UUID
    user_id: UUID
    base_currency: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class HoldingRecord:
    """Persisted holding row (no prices or weights)."""

    id: UUID
    portfolio_id: UUID
    instrument_id: UUID
    quantity: Decimal
    average_cost: Decimal | None
    acquired_on: date | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class HoldingView:
    """Enriched holding for API/UI display (server-computed maths)."""

    id: UUID
    portfolio_id: UUID
    instrument_id: UUID
    symbol: str
    name: str
    instrument_type: str
    quantity: Decimal
    average_cost: Decimal | None
    acquired_on: date | None
    created_at: datetime
    updated_at: datetime
    quote: Quote | None
    market_value: Decimal | None
    weight: Decimal | None
    unrealised_pnl: Decimal | None
    pricing_status: PricingStatus
    pricing_reason: str | None


@dataclass(frozen=True, slots=True)
class ConcentrationView:
    """Thin concentration — not a risk model, VaR, or factor exposure."""

    largest_weight: Decimal | None
    holding_count: int
    priced_holding_count: int


@dataclass(frozen=True, slots=True)
class PortfolioView:
    """Complete book + snapshot for the authenticated user."""

    portfolio: PortfolioRecord
    holdings: list[HoldingView]
    total_priced_market_value: Decimal
    concentration: ConcentrationView
    as_of: datetime | None
    valuation_note: str
