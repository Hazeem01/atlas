"""Portfolio application/domain errors (typed, ownership-aware)."""

from __future__ import annotations

from uuid import UUID


class DuplicateHoldingError(Exception):
    """Instrument is already held in the authenticated user's portfolio."""

    def __init__(self, instrument_id: UUID) -> None:
        self.instrument_id = instrument_id
        super().__init__(f"Instrument {instrument_id} is already held")


class HoldingNotFoundError(Exception):
    """No holding for this user-owned portfolio (maps to 404)."""

    def __init__(self, holding_id: UUID) -> None:
        self.holding_id = holding_id
        super().__init__(f"Holding {holding_id} not found")


class InvalidAverageCostError(ValueError):
    """Raised when average cost is supplied but is not strictly positive."""


class PortfolioInvariantError(Exception):
    """Raised when a portfolio uniqueness / cardinality invariant would break."""
