"""Watchlist application/domain errors (typed, ownership-aware)."""

from __future__ import annotations

from uuid import UUID


class AlreadyOnWatchlistError(Exception):
    """Instrument is already on the authenticated user's watchlist."""

    def __init__(self, instrument_id: UUID) -> None:
        self.instrument_id = instrument_id
        super().__init__(f"Instrument {instrument_id} is already on the watchlist")


class WatchlistItemNotFoundError(Exception):
    """No watchlist membership for this user + instrument (maps to 404)."""

    def __init__(self, instrument_id: UUID) -> None:
        self.instrument_id = instrument_id
        super().__init__(f"Watchlist item not found for instrument {instrument_id}")
