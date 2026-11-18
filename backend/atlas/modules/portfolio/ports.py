"""portfolio repository interfaces.

Implementations live under atlas.infrastructure.portfolio.
Cross-module imports must use published ports only.

Ownership is always scoped by authenticated user_id — never from a
client-supplied user identifier. Valuation joins market data at the
application layer; this port stores the book only.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from atlas.modules.portfolio.domain.models import HoldingRecord, PortfolioRecord


class PortfolioRepository(Protocol):
    """Read/write access to portfolio.portfolios and portfolio.holdings."""

    def get_or_create_for_user(self, user_id: UUID) -> PortfolioRecord:
        """Return the user's single portfolio, creating it if absent."""
        ...

    def get_for_user(self, user_id: UUID) -> PortfolioRecord | None:
        """Return the user's portfolio if it exists."""
        ...

    def list_holdings(self, portfolio_id: UUID) -> list[HoldingRecord]:
        """Return all holdings for a portfolio, stable order."""
        ...

    def get_holding_for_user(
        self,
        user_id: UUID,
        holding_id: UUID,
    ) -> HoldingRecord | None:
        """Return a holding only when it belongs to the user's portfolio."""
        ...

    def add_holding(
        self,
        portfolio_id: UUID,
        instrument_id: UUID,
        quantity: Decimal,
        average_cost: Decimal | None,
        acquired_on: date | None,
    ) -> HoldingRecord:
        """Insert a holding. Raises DuplicateHoldingError on unique conflict."""
        ...

    def update_holding(
        self,
        user_id: UUID,
        holding_id: UUID,
        *,
        quantity: Decimal,
        average_cost: Decimal | None,
        acquired_on: date | None,
    ) -> HoldingRecord:
        """Update quantity/cost/date for an owned holding. Raises HoldingNotFoundError."""
        ...

    def delete_holding(self, user_id: UUID, holding_id: UUID) -> bool:
        """Delete an owned holding. True if a row was removed. Does not delete instruments."""
        ...
