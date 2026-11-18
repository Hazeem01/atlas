"""Long-only holding quantity rules (application/domain layer)."""

from decimal import Decimal

import pytest
from atlas.modules.instruments.domain import UnsupportedInstrumentTypeError
from atlas.modules.portfolio.domain import (
    InvalidAverageCostError,
    InvalidHoldingQuantityError,
    require_positive_average_cost,
    require_positive_quantity,
    require_supported_holding_instrument_type,
)


def test_positive_quantity_accepted() -> None:
    assert require_positive_quantity(Decimal("0.00000001")) == Decimal("0.00000001")
    assert require_positive_quantity(Decimal("10")) == Decimal("10")


@pytest.mark.parametrize("quantity", [Decimal("0"), Decimal("-1"), Decimal("-0.01")])
def test_non_positive_quantity_rejected(quantity: Decimal) -> None:
    with pytest.raises(InvalidHoldingQuantityError):
        require_positive_quantity(quantity)


def test_positive_average_cost_accepted() -> None:
    assert require_positive_average_cost(Decimal("1")) == Decimal("1")


@pytest.mark.parametrize("cost", [Decimal("0"), Decimal("-0.01")])
def test_non_positive_average_cost_rejected(cost: Decimal) -> None:
    with pytest.raises(InvalidAverageCostError):
        require_positive_average_cost(cost)


def test_holdings_reject_future_instrument_types() -> None:
    with pytest.raises(UnsupportedInstrumentTypeError):
        require_supported_holding_instrument_type("OPTION")
    with pytest.raises(UnsupportedInstrumentTypeError):
        require_supported_holding_instrument_type("CRYPTO")
