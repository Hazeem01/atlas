"""watchlist repository interfaces.

Implementations live under atlas.infrastructure.watchlist.
Cross-module imports must use published ports only.

Ownership is always scoped by authenticated user_id — never from a
client-supplied user identifier.
"""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from atlas.modules.watchlist.domain.models import WatchlistItemRecord


class WatchlistRepository(Protocol):
    """Read/write access to watchlist.watchlist_items for one user at a time."""

    def list_for_user(self, user_id: UUID) -> list[WatchlistItemRecord]:
        """Return all watchlist items owned by user_id, newest first."""
        ...

    def get_for_user(
        self,
        user_id: UUID,
        instrument_id: UUID,
    ) -> WatchlistItemRecord | None:
        """Return membership for (user_id, instrument_id), or None."""
        ...

    def add(self, user_id: UUID, instrument_id: UUID) -> WatchlistItemRecord:
        """Insert membership. Raises AlreadyOnWatchlistError on duplicate."""
        ...

    def remove(self, user_id: UUID, instrument_id: UUID) -> bool:
        """Delete membership for (user_id, instrument_id). True if a row was removed."""
        ...
