"""Watchlist read models. Membership is keyed by authenticated user_id.

Prices are never owned by the watchlist module — quotes are joined at read
time via MarketDataService (Tech Spec §11).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from atlas.modules.market_data.domain.models import Quote


@dataclass(frozen=True, slots=True)
class WatchlistItemRecord:
    """Persisted watchlist membership row (no prices)."""

    id: UUID
    user_id: UUID
    instrument_id: UUID
    created_at: datetime


@dataclass(frozen=True, slots=True)
class WatchlistEntryView:
    """Enriched watchlist row for API/UI display."""

    id: UUID
    user_id: UUID
    instrument_id: UUID
    symbol: str
    name: str
    instrument_type: str
    created_at: datetime
    quote: Quote | None
