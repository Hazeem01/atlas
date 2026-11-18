"""Extensible instrument classification.

`instrument_type` is an open string set in persistence (POD-6, NFR-15).
v0.1 enables EQUITY and ETF only. OPTION, CRYPTO, and other future classes
must not require replacing instrument identity; they are rejected here until
a later PRD enables them.
"""

from typing import Final

INSTRUMENT_TYPE_EQUITY: Final = "EQUITY"
INSTRUMENT_TYPE_ETF: Final = "ETF"

V0_1_ENABLED_INSTRUMENT_TYPES: Final[frozenset[str]] = frozenset(
    {
        INSTRUMENT_TYPE_EQUITY,
        INSTRUMENT_TYPE_ETF,
    }
)

# Names reserved for later product stages. Not enabled in v0.1.
RESERVED_FUTURE_INSTRUMENT_TYPES: Final[frozenset[str]] = frozenset(
    {
        "OPTION",
        "CRYPTO",
    }
)


class UnsupportedInstrumentTypeError(ValueError):
    """Raised when an instrument type is not enabled for v0.1."""


def is_enabled_instrument_type(value: str) -> bool:
    """Return True if the type may be offered in v0.1."""
    return value in V0_1_ENABLED_INSTRUMENT_TYPES


def require_enabled_instrument_type(value: str) -> str:
    """Accept EQUITY/ETF; reject all other types including future classes."""
    if not is_enabled_instrument_type(value):
        enabled = ", ".join(sorted(V0_1_ENABLED_INSTRUMENT_TYPES))
        msg = f"instrument_type {value!r} is not enabled in v0.1 (allowed: {enabled})"
        raise UnsupportedInstrumentTypeError(msg)
    return value
