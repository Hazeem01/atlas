"""Instrument read models. Identity uses Stage 2 surrogate UUID + symbol.

D18 (canonical multi-asset identifier strategy) remains open. v0.1 uses unique
uppercase ticker as a temporary database convention — keep identity concerns
here so the strategy can evolve without rewriting callers.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID


@dataclass(frozen=True, slots=True)
class InstrumentRecord:
    """Canonical instrument identity + thin profile fields."""

    id: UUID
    symbol: str
    name: str
    instrument_type: str
    exchange: str | None
    currency: str
    is_active: bool
    profile: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class InstrumentIngestionRecord:
    """Reference data arriving from seeding or a future ingestion feed.

    Deliberately *not* an ``InstrumentRecord``: an ingestion payload does not get
    to assert canonical identity. ``canonical_id`` is the only reliable mapping to
    an existing Atlas instrument, and it is the only thing that authorises a
    ticker rename. Without it, a payload whose symbol is unknown is ambiguous —
    it may be a genuinely new listing or a rename of an existing one — and the
    ingestion contract fails closed rather than guessing.
    """

    symbol: str
    name: str
    instrument_type: str
    exchange: str | None
    currency: str
    is_active: bool = True
    profile: dict[str, Any] | None = None
    canonical_id: UUID | None = None
