"""v0.1 instrument-type allow-list (application/domain layer)."""

import pytest
from atlas.modules.instruments.domain import (
    INSTRUMENT_TYPE_EQUITY,
    INSTRUMENT_TYPE_ETF,
    RESERVED_FUTURE_INSTRUMENT_TYPES,
    V0_1_ENABLED_INSTRUMENT_TYPES,
    UnsupportedInstrumentTypeError,
    is_enabled_instrument_type,
    require_enabled_instrument_type,
)


def test_v0_1_enables_equity_and_etf_only() -> None:
    assert frozenset({INSTRUMENT_TYPE_EQUITY, INSTRUMENT_TYPE_ETF}) == V0_1_ENABLED_INSTRUMENT_TYPES


def test_enabled_types_accepted() -> None:
    assert require_enabled_instrument_type("EQUITY") == "EQUITY"
    assert require_enabled_instrument_type("ETF") == "ETF"
    assert is_enabled_instrument_type("EQUITY")
    assert is_enabled_instrument_type("ETF")


@pytest.mark.parametrize("future_type", sorted(RESERVED_FUTURE_INSTRUMENT_TYPES))
def test_future_types_rejected_by_domain(future_type: str) -> None:
    assert future_type not in V0_1_ENABLED_INSTRUMENT_TYPES
    assert not is_enabled_instrument_type(future_type)
    with pytest.raises(UnsupportedInstrumentTypeError):
        require_enabled_instrument_type(future_type)


def test_unknown_type_rejected() -> None:
    with pytest.raises(UnsupportedInstrumentTypeError):
        require_enabled_instrument_type("WARRANT")
