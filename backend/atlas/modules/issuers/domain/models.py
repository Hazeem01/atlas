"""Issuer identity read models.

Canonical issuer identity is the Atlas UUID. Ticker, symbol, CIK, provider ids,
and company name are never primary keys.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True, slots=True)
class IssuerRecord:
    """Atlas-owned issuer identity."""

    id: UUID
    name: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class IssuerIdentifierRecord:
    """External issuer identifier (e.g. SEC CIK). Not Atlas identity."""

    id: UUID
    issuer_id: UUID
    id_system: str
    id_value: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class IssuerInstrumentLinkRecord:
    """Explicit issuer↔instrument relationship with confirmation state."""

    issuer_id: UUID
    instrument_id: UUID
    confirmation_state: str
    created_at: datetime
    updated_at: datetime
