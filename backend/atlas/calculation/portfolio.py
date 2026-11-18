"""Pure portfolio maths (Tech Spec §18).

No FastAPI, SQLAlchemy, HTTP, LLM, vendor SDKs, or system clock.
Callers pass prices and as-of values; this module only computes.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

ZERO = Decimal("0")


@dataclass(frozen=True, slots=True)
class HoldingPriceInput:
    """One holding plus an optional usable price for valuation."""

    holding_id: UUID
    quantity: Decimal
    average_cost: Decimal | None
    price: Decimal | None


@dataclass(frozen=True, slots=True)
class HoldingValuation:
    """Deterministic valuation fields for one holding."""

    holding_id: UUID
    market_value: Decimal | None
    weight: Decimal | None
    unrealised_pnl: Decimal | None
    priced: bool


@dataclass(frozen=True, slots=True)
class PortfolioSnapshotTotals:
    """Book-level totals derived only from priced holdings where applicable."""

    total_priced_market_value: Decimal
    largest_weight: Decimal | None
    holding_count: int
    priced_holding_count: int


@dataclass(frozen=True, slots=True)
class PortfolioSnapshot:
    """Full snapshot: per-holding valuations + totals."""

    holdings: tuple[HoldingValuation, ...]
    totals: PortfolioSnapshotTotals


def market_value(quantity: Decimal, price: Decimal) -> Decimal:
    """market_value = quantity × price."""
    return quantity * price


def unrealised_pnl(
    quantity: Decimal,
    price: Decimal,
    average_cost: Decimal,
) -> Decimal:
    """unrealised_pnl = (price - average_cost) × quantity.

    Simple P&L versus user-entered average cost — not audited performance,
    TWR, benchmark return, or tax-adjusted return.
    """
    return (price - average_cost) * quantity


def compute_snapshot(holdings: Sequence[HoldingPriceInput]) -> PortfolioSnapshot:
    """Compute market values, weights, P&L, and thin concentration.

    Holdings without a usable price remain visible with null market_value /
    weight and are excluded from the weight denominator. When
    total_priced_market_value is zero, weights stay null (no divide-by-zero).
    """
    priced_values: list[tuple[HoldingPriceInput, Decimal]] = []
    for item in holdings:
        if item.price is not None:
            priced_values.append((item, market_value(item.quantity, item.price)))

    total = sum((mv for _, mv in priced_values), ZERO)
    priced_by_id = {item.holding_id: mv for item, mv in priced_values}

    valuations: list[HoldingValuation] = []
    weights: list[Decimal] = []
    for item in holdings:
        mv = priced_by_id.get(item.holding_id)
        priced = mv is not None
        weight: Decimal | None = None
        if priced and total > ZERO:
            weight = mv / total  # type: ignore[operator]
            weights.append(weight)

        pnl: Decimal | None = None
        if priced and item.price is not None and item.average_cost is not None:
            pnl = unrealised_pnl(item.quantity, item.price, item.average_cost)

        valuations.append(
            HoldingValuation(
                holding_id=item.holding_id,
                market_value=mv,
                weight=weight,
                unrealised_pnl=pnl,
                priced=priced,
            )
        )

    largest: Decimal | None = max(weights) if weights else None
    totals = PortfolioSnapshotTotals(
        total_priced_market_value=total,
        largest_weight=largest,
        holding_count=len(holdings),
        priced_holding_count=len(priced_values),
    )
    return PortfolioSnapshot(holdings=tuple(valuations), totals=totals)
