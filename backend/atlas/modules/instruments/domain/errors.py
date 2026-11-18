"""Instrument application/domain errors (typed, no fabricated profiles)."""

from __future__ import annotations


class InstrumentNotFoundError(Exception):
    """Unknown ticker or instrument id (maps to NOT_IN_UNIVERSE)."""

    def __init__(self, key: str) -> None:
        self.key = key
        super().__init__(f"Instrument not found: {key}")


class InstrumentIdentityConflictError(Exception):
    """An ingestion record would change or duplicate canonical identity.

    Raised instead of silently creating a second Atlas instrument. The canonical
    UUID stays authoritative (D18): a symbol is a lookup key, never identity, and
    a provider identifier never becomes Atlas identity.
    """

    def __init__(self, symbol: str, reason: str) -> None:
        self.symbol = symbol
        self.reason = reason
        super().__init__(f"Instrument identity conflict for {symbol!r}: {reason}")


class InstrumentIdentityUnresolvedError(Exception):
    """Ingestion could not be mapped to a canonical instrument.

    The record is rejected/quarantined rather than creating a new instrument that
    would split holdings, watchlist entries, notes, quotes, history, research and
    Evidence across two UUIDs.
    """

    def __init__(self, symbol: str, reason: str) -> None:
        self.symbol = symbol
        self.reason = reason
        super().__init__(f"Instrument identity unresolved for {symbol!r}: {reason}")


class UnsupportedInstrumentError(Exception):
    """Instrument exists but its class is not enabled for v0.1."""

    def __init__(self, key: str, instrument_type: str) -> None:
        self.key = key
        self.instrument_type = instrument_type
        super().__init__(f"Instrument {key!r} has unsupported type {instrument_type!r} in v0.1")
