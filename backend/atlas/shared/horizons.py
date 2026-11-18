"""Shared horizon vocabulary (POD-4).

These codes are analysis lenses in v0.1, not prediction windows.
Future Prediction and Decision objects must reuse this vocabulary.
"""

from typing import Final

HORIZON_SHORT: Final = "SHORT"
HORIZON_MEDIUM: Final = "MEDIUM"
HORIZON_LONG: Final = "LONG"

HORIZONS: Final[frozenset[str]] = frozenset(
    {
        HORIZON_SHORT,
        HORIZON_MEDIUM,
        HORIZON_LONG,
    }
)


class InvalidHorizonError(ValueError):
    """Raised when a horizon code is outside the POD-4 vocabulary."""


def is_horizon(value: str) -> bool:
    """Return True if value is SHORT, MEDIUM, or LONG."""
    return value in HORIZONS


def require_horizon(value: str) -> str:
    """Return value if it is a valid horizon; otherwise raise."""
    if not is_horizon(value):
        allowed = ", ".join(sorted(HORIZONS))
        msg = f"horizon must be one of {allowed}, got {value!r}"
        raise InvalidHorizonError(msg)
    return value
