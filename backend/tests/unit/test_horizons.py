"""POD-4 horizon vocabulary."""

import pytest
from atlas.shared import (
    HORIZON_LONG,
    HORIZON_MEDIUM,
    HORIZON_SHORT,
    HORIZONS,
    InvalidHorizonError,
    require_horizon,
)


def test_horizon_vocabulary() -> None:
    assert frozenset({HORIZON_SHORT, HORIZON_MEDIUM, HORIZON_LONG}) == HORIZONS
    assert require_horizon("SHORT") == "SHORT"
    assert require_horizon("MEDIUM") == "MEDIUM"
    assert require_horizon("LONG") == "LONG"


def test_invalid_horizon_rejected() -> None:
    with pytest.raises(InvalidHorizonError):
        require_horizon("INTRADAY")
