"""Holding invariants for the v0.1 long-only book.

Quantity and optional average-cost rules live here. Market-value / weight /
P&L maths live in the calculation kernel (atlas.calculation).
"""

from decimal import Decimal

from atlas.modules.instruments.domain.instrument_type import require_enabled_instrument_type
from atlas.modules.portfolio.domain.errors import InvalidAverageCostError

# Align with persistence Numeric(20, 8) — reject absurd magnitudes early.
_MAX_ABS_FINANCIAL = Decimal("999999999999")
_MAX_DECIMAL_PLACES = 8


class InvalidHoldingQuantityError(ValueError):
    """Raised when a holding quantity is not strictly positive."""


def _require_finite_decimal(value: Decimal, *, field: str) -> Decimal:
    if not value.is_finite():
        msg = f"{field} must be a finite number"
        if field == "average_cost":
            raise InvalidAverageCostError(msg)
        raise InvalidHoldingQuantityError(msg)
    if abs(value) > _MAX_ABS_FINANCIAL:
        msg = f"{field} exceeds the maximum allowed magnitude"
        if field == "average_cost":
            raise InvalidAverageCostError(msg)
        raise InvalidHoldingQuantityError(msg)
    exponent = value.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -_MAX_DECIMAL_PLACES:
        msg = f"{field} has too many decimal places (max {_MAX_DECIMAL_PLACES})"
        if field == "average_cost":
            raise InvalidAverageCostError(msg)
        raise InvalidHoldingQuantityError(msg)
    return value


def require_positive_quantity(quantity: Decimal) -> Decimal:
    """Long-only v0.1: quantity must be > 0. Shorts are not representable."""
    quantity = _require_finite_decimal(quantity, field="quantity")
    if quantity <= 0:
        msg = "holding quantity must be greater than zero (long-only)"
        raise InvalidHoldingQuantityError(msg)
    return quantity


def require_positive_average_cost(average_cost: Decimal) -> Decimal:
    """Optional average cost, when supplied, must be strictly positive (USD)."""
    average_cost = _require_finite_decimal(average_cost, field="average_cost")
    if average_cost <= 0:
        msg = "average cost must be greater than zero when supplied"
        raise InvalidAverageCostError(msg)
    return average_cost


def require_supported_holding_instrument_type(instrument_type: str) -> str:
    """v0.1 holdings may only reference enabled instrument classes."""
    return require_enabled_instrument_type(instrument_type)
